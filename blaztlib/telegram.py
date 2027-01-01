"""Telegram: avisarte de que vuelvas al ordenador o llevar por allí las conversaciones, cada chat en su hilo. Lo decides con el botón del panel.

La clave del bot la pone un guion (~/.config/blazt/telegram), que puede ser el que trae blazt o uno tuyo. Y nunca reenvía por su cuenta lo que dice un chat, que
podría llevar datos privados: lo que te llega lo escribe el propio agente."""
import fcntl, json, os, re, select, shlex, signal, subprocess, sys, tempfile, time
from . import chats as ch, continua as co, cuota as cu
from .base import BLAZT, CASA, ESTADO, L, LIB, RUN, escribe, lee, lee_json
from . import terminal as tm
from .terminal import tmux

GUION, CLAVE, MODO, MEMO = f"{CASA}/.config/blazt/telegram", f"{CASA}/.config/blazt/telegram.clave", f"{ESTADO}/telegram", f"{ESTADO}/telegram.json"
MODOS = {"no": (L("No", "Off"), L("Todo aquí, nada por Telegram.", "All here, nothing on Telegram.")),
         "avisa": (L("Solo avisar", "Alerts only"), L("Te llega «Revisa el ordenador»\ncuando un chat termina o te\npregunta algo.", "You get “Check the computer”\nwhen a chat finishes or asks\nyou something.")),
         "todo": (L("Conversación entera", "Full conversation"), L("Todo por Telegram y nada aquí.\nCada chat tiene su hilo: le\nescribes allí y te contesta.", "All on Telegram, nothing here.\nEach chat has its own thread:\nwrite there and it answers."))}


def modo():
    """«no», «avisa» o «todo»; nada si no hay guion con el que hablar con Telegram."""
    if not os.access(GUION, os.X_OK): return ""
    m = lee(MODO).strip(); return m if m in MODOS else "no"


_ESCAPA = str.maketrans({"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t", "\0": ""})
def _campos(**c):
    """Cada campo como lo lee «curl -K -». Van por la entrada porque los argumentos de un programa los puede ver cualquiera que use el ordenador."""
    return "".join(f'data-urlencode = "{k}={(v if isinstance(v, str) else json.dumps(v)).translate(_ESCAPA)}"\n' for k, v in c.items()).encode(errors="replace")


def api(metodo, ventana=None, **campos):
    """Lo que contesta Telegram. Si no quiere o no hay red, OSError con el motivo. Con la ventana de conectarlo abierta, la atiende mientras espera."""
    for _ in range(4):
        o, c = [GUION, metodo], _campos(**campos); r = ventana.espera(o, c) if ventana else subprocess.run(o, input=c, capture_output=True).stdout
        try: d = json.loads(r.decode(errors="replace").partition("\n")[2])
        except ValueError: raise OSError(L("Telegram no contesta", "Telegram does not answer")) from None
        if d.get("ok"): return d["result"]
        if d.get("error_code") != 429: break
        time.sleep(min(20, (d.get("parameters") or {}).get("retry_after", 2)))      # demasiado seguido: él mismo dice cuánto esperar
    raise OSError(L(f"Telegram dice «{d.get('description')}»", f"Telegram says “{d.get('description')}”"))


class Memo:
    """telegram.json con cerrojo, que lo tocan a la vez el panel y los chats. «hilos»: {chat: [hilo, nombre]}; «dicho»: cuándo te escribió
    por última vez cada uno; «visto»: el último mensaje tuyo atendido."""
    def __enter__(self):
        self.f = open(f"{MEMO}.cerrojo", "w"); fcntl.flock(self.f, fcntl.LOCK_EX); self.d = {"hilos": {}, "dicho": {}, "visto": 0, **(lee_json(MEMO) or {})}; return self.d

    def __exit__(self, t, *_):
        if t is None: escribe(MEMO, json.dumps(self.d, ensure_ascii=False))
        self.f.close()


# ---------- de los chats a ti ----------
def nombre(c):
    """Como en el panel: «tienda: Fotos de la web». Si aún no tiene título y lo que se enseña es lo que escribiste, solo la carpeta: eso no sale de aquí."""
    p, t = os.path.basename(c["cwd"]) or c["cwd"], "" if c.get("frase") else " ".join((c.get("titulo") or "").split()); return (f"{p}: {t}" if t and t != p else p)[:100]


def hilo(c):
    """El hilo de ese chat. Se crea la primera vez y es siempre el mismo, aunque el chat se duerma y se retome."""
    with Memo() as m:
        h, n = m["hilos"].get(c["clave"]), nombre(c)
        if not h: h = m["hilos"][c["clave"]] = [api("createForumTopic", name=n)["message_thread_id"], n]
        elif h[1] != n and c.get("titulo") and not c.get("frase"):
            h[1] = n
            try: api("editForumTopic", message_thread_id=h[0], name=n)
            except OSError: pass                                                      # con el nombre viejo sirve igual
        return h[0]


def hilos():
    """Un hilo para cada chat abierto que aún no lo tenga, para que también puedas empezar tú."""
    for c in ch.todos():
        if c["cli"] == "claude" and c["estado"] == "abierto": hilo(c)
    return 0


def trozos(t, n=3500):
    """Telegram admite 4096 caracteres: lo largo se parte por líneas o, si no, por palabras."""
    while len(t) > n:
        i = max(t.rfind("\n", n // 2, n), 0) or max(t.rfind(" ", n // 2, n), 0) or n
        yield t[:i].rstrip(); t = t[i:].lstrip()
    if t: yield t


def manda(c, texto):
    for t in trozos(texto):
        try: api("sendMessage", message_thread_id=hilo(c), text=t)
        except OSError as e:
            if not re.search("thread|topic", str(e), re.I): raise
            with Memo() as m: m["hilos"].pop(c["clave"], None)                        # has borrado el hilo: se hace otro
            api("sendMessage", message_thread_id=hilo(c), text=t)


def _quien():
    """El chat desde el que se llama. Claude dice cuál es; de los demás se sabe por su hueco."""
    i = os.environ.get("CLAUDE_CODE_SESSION_ID"); k = ch.clave("claude", i) if i else tmux("show-options", "-pqv", "-t", os.environ.get("TMUX_PANE", "%0"), "@clave", ok=False).strip()
    return next((c for c in ch.todos() if c["clave"] == k), None) or dict(clave=k or "suelto", cwd=os.getcwd(), titulo="")


def dice(a):
    """Lo llama un agente para escribirte. Manda el botón: solo sale por Telegram en conversación entera."""
    t = (" ".join(a) or sys.stdin.read()).strip()
    if modo() != "todo": print(L("No enviado: el botón de Telegram del panel de blazt no está en «conversación entera». Díselo aquí, en el chat.", "Not sent: the Telegram button in the blazt panel is not on “full conversation”. Tell them here, in the chat.")); return 1
    c = _quien()
    try: manda(c, t)
    except OSError as e: print(L(f"No enviado: {e}. Díselo aquí, en el chat.", f"Not sent: {e}. Tell them here, in the chat.")); return 1
    with Memo() as m: m["dicho"][c["clave"]] = time.time()
    print(L("200\nEnviado al hilo de este chat en su Telegram. Lo que conteste llegará aquí como un mensaje suyo: no la esperes con otra orden ni repitas el texto aquí y, si necesitas su respuesta, termina el turno.", "200\nSent to this chat's thread on their Telegram. Their answer will arrive here as a message of theirs: do not wait for it with another command or repeat the text here and, if you need their answer, end your turn.")); return 0


def avisa(ps):
    """Lo lanza el panel cuando se paran chats, con «chat:cómo» de cada uno; sin chat, lo que se ha acabado es la cuota."""
    cs = {c["clave"]: c for c in ch.todos()}; todo = modo() == "todo"; l = []
    que = dict(libre=(L("ha terminado", "has finished"), L("ha terminado, pero no te ha escrito aquí. Pregúntale lo que quieras.", "has finished, but did not write to you here. Ask it anything.")), pregunta=(L("te pregunta algo", "asks you something"), L("te ha hecho una pregunta en el ordenador. Contéstale aquí o pídele que te la repita.", "asked you a question on the computer. Answer it here or ask it to repeat it.")),
               permiso=(L("te pide un permiso", "asks you for a permission"), L("te pide un permiso, y eso se contesta en el ordenador.", "asks you for a permission, and that is answered on the computer.")))
    for k, x in (p.split(":") for p in ps):
        if not k: l.append(L("se ha acabado la cuota", "the quota has run out") + (L(f" hasta {cu.hasta(int(x))}", f" until {cu.hasta(int(x))}") if int(x) else ""))
        elif k not in cs or x not in que: continue
        elif todo: manda(cs[k], L(f"blazt: este chat {que[x][1]}", f"blazt: this chat {que[x][1]}"))
        else: l.append(L(f"«{nombre(cs[k])}» {que[x][0]}", f"“{nombre(cs[k])}” {que[x][0]}"))
    if l: api("sendMessage", text=L("Revisa el ordenador:", "Check the computer:") + (f" {l[0]}." if len(l) == 1 else "".join(f"\n· {x}" for x in l)))
    return 0


# ---------- de ti a los chats ----------
def _entrega(k, t):
    """Se lo teclea a su chat. Devuelve "" o por qué no le llega."""
    if t[0] in "/!": return L("lo que empieza por / o ! solo se puede escribir en el ordenador", "what starts with / or ! can only be typed on the computer")
    ps = ch.procesos(()); v = next((v for v in ch.vivos(ps) if v["clave"] == k), None)
    if not v: return L("ese chat ya no está abierto en el ordenador", "that chat is no longer open on the computer")
    if v["cli"] != "claude": return L("solo sé escribir a los chats de Claude", "I can only write to Claude chats")
    r = co.escribele(v, tm.huecos(), ps, t + L(" (por Telegram)", " (via Telegram)"), tuyo=True)
    if r or v["est"] != "cuota": return r
    c = cu.mira(); return "" if cu.libre(c["cuentas"].get(c["actual"], {})) else "sin cuota"


def llega():
    """Lo que has escrito en Telegram, tal como lo da getUpdates. Solo cuenta lo que viene de tu chat y después de encender el botón."""
    tuyo, _, r = sys.stdin.read().partition("\n"); desde = os.path.getmtime(MODO) - 5
    with open(f"{RUN}/telegram.cerrojo", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)                                                 # de uno en uno: dos a la vez se mezclarían al teclear
        for u in json.loads(r)["result"]:
            m = u.get("message") or {}; c = m.get("chat") or {}; h = m.get("message_thread_id"); t = "".join(x for x in m.get("text") or "" if x.isprintable() or x == "\n").strip()
            with Memo() as d: nuevo = u["update_id"] > d["visto"]; d["visto"] = max(d["visto"], u["update_id"]); k = next((k for k, x in d["hilos"].items() if x[0] == h), "")
            if not nuevo or str(c.get("id")) != tuyo or c.get("type") != "private" or m.get("date", 0) < desde or modo() != "todo": continue
            if not t and not any(x in m for x in ("photo", "voice", "audio", "video", "video_note", "document", "sticker")): continue      # un aviso del propio Telegram
            try: mal = L("de momento solo le puedo pasar texto", "for now I can only pass it text") if not t else _entrega(k, t) if k else L("escribe dentro del hilo del chat con el que quieras hablar", "write inside the thread of the chat you want to talk to")
            except Exception as e: mal = L(f"ha fallado algo ({e})", f"something failed ({e})")
            try:
                if mal: api("sendMessage", text=L("Le ha llegado, pero los chats no tienen cuota ahora mismo.", "It arrived, but the chats have no quota right now.") if mal == "sin cuota" else L(f"No le ha llegado: {mal}.", f"It did not arrive: {mal}."), reply_parameters={"message_id": m["message_id"]}, **({"message_thread_id": h} if h else {}))
                else: api("setMessageReaction", message_id=m["message_id"], reaction=[{"type": "emoji", "emoji": "👍"}])
            except OSError: pass
    return 0


# ---------- conectarlo ----------
ENCARGO = L("Ayúdame a conectar blazt con mi Telegram. Lee primero lo que dice «blazt telegram guia» y llévame paso a paso. La clave del bot no me la pidas ni la leas: la escribo yo en la ventana que abre «blazt telegram conecta».",
            "Help me connect blazt to my Telegram. First read what “blazt telegram guide” says and take me through it step by step. Do not ask me for the bot's key and do not read it: I type it myself in the window that “blazt telegram connect” opens.")
GUIA = L("""Son tres pasos. Tú los explicas y lanzas la orden; la clave del bot solo la ve el usuario.

1. El usuario abre @BotFather en Telegram, le envía /newbot y elige un nombre y un usuario que acabe en «bot». BotFather le da una clave.
2. Lanza tú «blazt telegram conecta», con 15 minutos de margen. Al usuario se le abre una ventana encima del chat: pega ahí la clave, que no
   se ve al pegarla, y envía a su bot el número que le sale. La orden espera a que acabe y te dice cómo ha ido.
3. En el panel, en «Telegram», elige «Solo avisar» o «Conversación entera».

Para la conversación entera, los agentes tienen que saber que deben escribir allí. Si el usuario está de acuerdo, añade a ~/.claude/CLAUDE.md:
   Si «blazt telegram» dice «conversación entera», contesta con: blazt telegram envia "texto". Su respuesta llega al chat como un mensaje
   normal. Por Telegram no mandes nunca claves ni datos privados.

No leas ~/.config/blazt/telegram.clave ni pidas la clave en el chat. Si la ventana dice que no vale, se ha copiado a medias: BotFather la repite
con /mybots, «API Token». Si dice que al bot lo lee otro programa, hay que crear uno que sea solo para blazt.""", """There are three steps. You explain them and run the command; only the user sees the bot's key.

1. The user opens @BotFather on Telegram, sends it /newbot and picks a name and a username ending in “bot”. BotFather gives them a key.
2. You run “blazt telegram connect”, allowing 15 minutes. A window opens for the user on top of the chat: they paste the key there, which is
   not shown, and send their bot the number they see. The command waits until they finish and tells you how it went.
3. In the panel, under “Telegram”, they pick “Alerts only” or “Full conversation”.

For the full conversation, the agents have to know they must write there. If the user agrees, add this to ~/.claude/CLAUDE.md:
   If “blazt telegram” says “full conversation”, answer with: blazt telegram send "text". Their reply reaches the chat as a normal message.
   Never send keys or private data through Telegram.

Do not read ~/.config/blazt/telegram.clave or ask for the key in the chat. If the window says it is not valid, it was not copied whole: BotFather
shows it again with /mybots, “API Token”. If it says another program reads the bot, a bot just for blazt has to be created.""")


def guia(): print(GUIA); return 0


def conecta():
    """La clave la escribes tú, en una ventana. Si lo lanza el panel o un agente, se abre encima del chat y a ellos solo les dice cómo ha ido."""
    if os.path.exists(GUION) and lee(GUION) != lee(f"{LIB}/integra/telegram.sh"): print(L(f"Ya tienes un guion propio en {GUION}: no lo toco.", f"You already have your own script in {GUION}: I leave it alone.")); return 1
    if sys.stdin.isatty():
        try:
            with _Ventana() as v: return _pasos(v)
        except (EOFError, KeyboardInterrupt): return 1
        finally: os.path.exists(CLAVE + ".nueva") and os.remove(CLAVE + ".nueva")
    c = tmux("list-clients", "-t", "=blazt", "-F", "#{client_activity} #{client_name}", ok=False).split()
    if not c: print(L("No hay ninguna ventana de blazt abierta. Ábrela y vuelve a lanzarlo.", "No blazt window is open. Open one and run this again.")); return 1
    r = subprocess.run([*tm.tmux_base(), "display-popup", "-c", max(zip(c[::2], c[1::2]))[1], "-E", "-w", "78", "-h", "22", "-T", " Telegram ", shlex.join([BLAZT, "telegram", "conecta"])], capture_output=True).returncode
    print(L("Conectado: el botón de Telegram ya está en el panel.", "Connected: the Telegram button is in the panel now.") if not r else L("No se ha conectado: el usuario ha cerrado la ventana o algo ha fallado. Pregúntale qué le ha salido.", "Not connected: the user closed the window or something failed. Ask them what they saw.")); return r


class _Ventana:
    """Donde se conecta. Se puede cerrar en cualquier momento, también mientras espera: con Esc, con Ctrl+C o pulsando «✕ Cerrar», y las tres
    cosas salen como KeyboardInterrupt."""
    def __enter__(self):
        import termios, tty
        self.antes = termios.tcgetattr(0); tty.setcbreak(0); b = L("✕ Cerrar (Esc)", "✕ Close (Esc)"); self.x = max(1, os.get_terminal_size(0).columns - len(b) - 1)
        print(f"\x1b[?1049h\x1b[2J\x1b[?1000h\x1b[?1006h\x1b[1;{self.x}H\x1b[7m {b} \x1b[0m\x1b[3r\x1b[3;1H", end="", flush=True); return self      # lo demás se desplaza por debajo del botón

    def __exit__(self, *_):
        import termios
        print("\x1b[r\x1b[?1006l\x1b[?1000l\x1b[?1049l", end="", flush=True); termios.tcsetattr(0, termios.TCSAFLUSH, self.antes)

    def teclas(self):
        """Lo que se acaba de teclear o pegar, sin las teclas que aquí no hacen nada."""
        def quita(m):
            if m[1] == b"0" and int(m[3]) < 3 and m[4] == b"M" and int(m[2]) >= self.x: raise KeyboardInterrupt
            return b""
        if not (b := os.read(0, 4096)): raise EOFError
        while re.search(rb"\x1b(\[[\d;<?]*)?$", b) and select.select([0], [], [], .05)[0]: b += os.read(0, 4096)      # una flecha o un clic pueden llegar en dos trozos; Esc llega solo
        b = re.sub(rb"\x1b\[<(\d+);(\d+);(\d+)([Mm])|\x1b\[[\d;?]*[@-~]|\x1bO.", quita, b)
        if b"\x1b" in b: raise KeyboardInterrupt
        return b.decode(errors="ignore")

    def linea(self):
        """Lo que se escribe hasta Intro, sin enseñarlo."""
        t = ""
        while True:
            for c in self.teclas():
                if c in "\r\n": return t.strip()
                if c == "\x04": raise EOFError
                t = "" if c == "\x15" else t[:-1] if c in "\x7f\b" else t + c

    def espera(self, orden, entrada):
        """Lo que contesta esa orden. Si se cierra la ventana a media espera, se la lleva por delante: nadie se queda escuchando al bot."""
        p = subprocess.Popen(orden, start_new_session=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL); r = b""
        try:
            try: p.stdin.write(entrada); p.stdin.close()
            except OSError: pass
            while True:
                if p.stdout in select.select([0, p.stdout], [], [])[0]:
                    if not (b := os.read(p.stdout.fileno(), 65536)): return r
                    r += b
                else: self.teclas()
        except BaseException: os.killpg(p.pid, signal.SIGTERM); raise
        finally: p.stdout.close(); p.wait()


def _pasos(v):
    import secrets
    global GUION
    suyo, GUION = GUION, f"{LIB}/integra/telegram.sh"; os.environ["BLAZT_CLAVE"] = CLAVE + ".nueva"; p = lambda *t: print(*("  " + x for x in t), sep="\n", flush=True)
    p("", L("1. En Telegram, abre @BotFather, envíale /newbot y responde a lo que pida.", "1. On Telegram, open @BotFather, send it /newbot and answer what it asks."), L("   Te dará una clave. Pégala aquí y pulsa Intro. No se ve al pegarla.", "   It will give you a key. Paste it here and press Enter. It is not shown."), "")
    while True:
        print("     " + L("Clave: ", "Key: "), end="", flush=True); clave = v.linea(); print()
        if not clave: return 1
        escribe(CLAVE + ".nueva", clave + "\n\n")
        try: bot = api("getMe", v)["username"] if re.fullmatch(r"\d+:[\w-]{20,}", clave) else ""
        except OSError as e: bot = "" if re.search("Unauthorized|Not Found", str(e)) else p(f"   {e}.", "")
        if bot: break
        if bot == "": p(L("   Esa clave no vale. Cópiala entera, con los números y los dos puntos.", "   That key is not valid. Copy it whole, with the numbers and the colon."), "")
    n, sig, chat = str(secrets.randbelow(9 * 10**7) + 10**7), 0, None; fin = time.time() + 900
    p(L(f"   Tu bot es @{bot}.", f"   Your bot is @{bot}."), "", L(f"2. Abre t.me/{bot}, pulsa «Iniciar» y envíale este número: \x1b[1m{n}\x1b[0m", f"2. Open t.me/{bot}, press “Start” and send it this number: \x1b[1m{n}\x1b[0m"), L("   Así sabe cuál es tu chat y no hace caso de nadie más. Esperando…", "   That is how it learns which chat is yours and ignores anyone else. Waiting…"))
    while chat is None and time.time() < fin:
        try: us = api("getUpdates", v, offset=sig, timeout=25, allowed_updates=["message"])
        except OSError as e: p("", L("   Ese bot ya lo lee otro programa. Crea uno que sea solo para blazt.", "   Another program already reads that bot. Create one just for blazt.") if "Conflict" in str(e) else f"   {e}."); break
        for u in us:
            m = u.get("message") or {}; c = m.get("chat") or {}; sig = u["update_id"] + 1
            if c.get("type") == "private" and (m.get("text") or "").strip() == n: chat = c["id"]
    if chat is None: p("", L("   No se ha conectado. Pulsa Intro para cerrar.", "   Not connected. Press Enter to close.")); v.linea(); return 1
    escribe(CLAVE, f"{clave}\n{chat}\n"); escribe(suyo, lee(GUION), 0o700); del os.environ["BLAZT_CLAVE"]; GUION = suyo
    try: api("getUpdates", offset=sig, timeout=0); api("sendMessage", text=L("blazt ya está conectado. En su panel eliges qué te llega aquí.", "blazt is connected. In its panel you choose what reaches you here."))
    except OSError: pass
    p("", L("3. Conectado. En el panel, pulsa «Telegram» para elegir qué te llega.", "3. Connected. In the panel, click “Telegram” to choose what you get."), L("   Pulsa Intro para cerrar.", "   Press Enter to close."))
    try: v.linea()
    except (EOFError, KeyboardInterrupt): pass                                        # ya está conectado, se cierre como se cierre
    return 0


# ---------- el botón ----------
def pon(r):
    """blazt telegram [no | avisa | todo]"""
    m = modo(); r = [{"off": "no", "alerts": "avisa", "all": "todo"}.get(x, x) for x in r[:1]]
    if not m: print(L("Telegram no está conectado. Para conectarlo: blazt telegram conecta", "Telegram is not connected. To connect it: blazt telegram connect")); return 1
    if not r: print(f"Telegram: {MODOS[m][0].lower()}"); return 0
    if r[0] not in MODOS: print(L("Puede ser: no, avisa o todo", "It can be: off, alerts or all")); return 2
    if r[0] == "todo":
        if not api("getMe").get("has_topics_enabled"): api("setMySettings", has_topics_enabled=True)
        hilos()
    escribe(MODO, r[0] + "\n"); return 0


class Cartero:
    """Lo que lleva el panel: ver quién deja de trabajar y, en conversación entera, escuchar. Escuchar es un curl dormido; lo demás se lanza
    aparte y solo cuando pasa algo."""
    def __init__(self):
        self.modo, self.mal, self.desde, self.para, self.corte, self.t_h = modo(), "", {}, {}, -999, 0; self.oye, self.buf, self.sig, self.luego, self.fallos = None, b"", 0, 0, 0
        if self.modo and not os.path.exists(MODO): escribe(MODO, "no\n")

    def mira(self, ents, ya, aparte):
        """Un chat ha parado si trabajaba y lleva 15 s sin hacerlo: así no cuenta el hueco entre dos pasos."""
        if not self.modo: return
        es = {e["clave"]: e for e in ents if e.get("est") not in (None, "abre")}; self.desde = {k: t for k, t in self.desde.items() if k in es}
        for k, e in es.items():
            if e["est"] == "trabaja": self.desde.setdefault(k, ya); self.para.pop(k, None)
            elif k in self.desde: self.para[k] = (ya, self.desde.pop(k))
        self.para = {k: p for k, p in self.para.items() if k in es}
        if any(ya - t > 15 for t, _ in self.para.values()):
            dicho, v = (lee_json(MEMO) or {}).get("dicho", {}), []
            for k, (_, ini) in self.para.items():
                e = es[k]; est = e["est"] if e.get("espera", "") in ("", "input needed") else "permiso"
                if est == "cuota":                                                    # se acaba para todos a la vez: con un aviso basta
                    if abs(e["corte"][1] - self.corte) > 120: self.corte = e["corte"][1]; v.append(f":{self.corte}")
                elif self.modo == "avisa" or est != "libre" or dicho.get(k, 0) < ini: v.append(f"{k}:{est}")
            self.para = {}
            if v and self.modo != "no": aparte("_avisa", *v)
        if self.modo == "todo" and ya - self.t_h > 60:
            self.t_h = ya; hay = (lee_json(MEMO) or {}).get("hilos", {})
            if any(e["cli"] == "claude" and k not in hay for k, e in es.items()): aparte("_hilos")

    def escucha(self, ya):
        self.modo = modo()
        if self.modo != "todo":
            if self.oye:
                try: os.killpg(self.oye.pid, signal.SIGTERM)
                except ProcessLookupError: pass
                self.oye.stdout.close(); self.oye.wait(); self.oye = None
            self.mal, self.fallos = "", 0
        elif not self.oye and ya >= self.luego:
            self.buf = b""; self.oye = subprocess.Popen([GUION, "getUpdates"], start_new_session=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            try: self.oye.stdin.write(_campos(offset=self.sig, timeout=50, allowed_updates=["message"])); self.oye.stdin.close()
            except OSError: pass                                                      # ha muerto nada más empezar: se verá al leer lo que dice

    def oreja(self): return [self.oye.stdout] if self.oye else []

    def oido(self, aparte):
        """Ha llegado algo de Telegram, o se ha cansado de esperar y hay que volver a preguntar."""
        if b := os.read(self.oye.stdout.fileno(), 65536): self.buf += b; return
        self.oye.stdout.close(); self.oye.wait(); self.oye = None
        try: d = json.loads(self.buf.partition(b"\n")[2])
        except ValueError: d = {}
        if not d.get("ok"): self.fallos += 1; self.luego = time.time() + min(60, 3 * self.fallos); self.mal = "" if self.fallos < 3 else L("lo lee otro programa", "read by another program") if d.get("error_code") == 409 else L("no contesta", "not answering"); return
        self.mal, self.fallos = "", 0
        if d["result"]:
            self.sig = d["result"][-1]["update_id"] + 1
            with tempfile.TemporaryFile() as f: f.write(self.buf); f.seek(0); aparte("_llega", entra=f)
