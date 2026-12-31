#!/usr/bin/env python3
"""Pruebas de la terminal con un «claude» de mentira y un tmux aparte: ni tus chats ni tu configuración intervienen."""
import fcntl, json, os, pty, re, select, shutil, signal, struct, subprocess, sys, tempfile, termios, threading, time, unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = f"{RAIZ}/build/blazt"
sys.path.insert(0, f"{RAIZ}/build")
from blaztlib.base import tmux_base
TMUX = tmux_base()[:-2]                               # el que va con blazt o, si no lo lleva, el del sistema
FALSO = '''#!/usr/bin/python3
import json, os, signal, subprocess, sys, time
CASA = os.environ["BLAZT_CASA"]; a = sys.argv[1:]
i = next((a[n + 1] for n, x in enumerate(a[:-1]) if x in ("--resume", "--session-id")), "x")
f = f"{CASA}/.claude/sessions/{os.getpid()}.json"
def dice(**k):
    with open(f"{CASA}/.claude/projects/x/{i}.jsonl", "a") as t: t.write(json.dumps(dict(cwd=os.getcwd(), type="assistant", timestamp=time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()), **k), separators=(",", ":")) + "\\n")
def limite(t):                                    # la cuenta en uso se queda sin cuota hasta entonces
    open(CASA + "/gastada-" + json.load(open(CASA + "/.claude.json"))["oauthAccount"]["emailAddress"], "w").write(str(t)); dice(isApiErrorMessage=True, apiError="usage_limit_reached", quotaLimits=dict(resetsAt=t, rateLimitType="five_hour")); pon("idle")
ini = open("/proc/self/stat").read().rsplit(")", 1)[1].split()[19]
nom = a[a.index("--name") + 1] if "--name" in a else "Chat " + i[:4]
def pon(s): open(f, "w").write(json.dumps(dict(pid=os.getpid(), sessionId=i, cwd=os.getcwd(), procStart=ini, kind="interactive", name=nom, status=s, statusUpdatedAt=time.time() * 1000)))
def fin(*_): os.path.exists(f) and os.remove(f); sys.exit(0)
signal.signal(signal.SIGTERM, fin); signal.signal(signal.SIGHUP, fin); n = [0]
def gira(*_): n[0] += 1; print("tamaño cambiado", n[0], flush=True)
signal.signal(signal.SIGWINCH, gira)
pon("idle"); print("soy claude", *a, flush=True)
while True:
    print("❯\\xa0", end="", flush=True)
    try: l = sys.stdin.readline()
    except InterruptedError: continue
    l = l.strip()
    if l and l[0] != "/":                            # como el de verdad: lo que le escribes queda en la conversación
        with open(f"{CASA}/.claude/projects/x/{i}.jsonl", "a") as t: t.write(json.dumps(dict(type="user", cwd=os.getcwd(), message=dict(role="user", content=l)), separators=(",", ":"), ensure_ascii=False) + "\\n")
    if l == "/exit" or not l and sys.stdin.closed: fin()
    elif l == "trabaja": pon("busy")
    elif l == "acaba": pon("idle")
    elif l == "fondo": pon("shell")                  # ha acabado, pero deja algo en marcha
    elif l == "corta": limite(int(time.time()) + 9000)
    elif l == "Continue":
        if os.path.exists(CASA + "/seca") and int(open(CASA + "/seca").read()) > time.time():           # la cuenta en uso tampoco tiene
            pon("busy"); time.sleep(1); limite(int(open(CASA + "/seca").read())); print("tampoco hay", flush=True)
        else: dice(); pon("busy"); print("sigo con lo mío", flush=True)
    elif l == "/usage":                             # como el de verdad: deja en los ajustes lo que ha contestado Anthropic
        d = json.load(open(CASA + "/.claude.json")); q = d["oauthAccount"]["emailAddress"]; v = lambda p, t: dict(utilization=p, resets_at=time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t)))
        g = int(open(CASA + "/gastada-" + q).read()) if os.path.exists(CASA + "/gastada-" + q) else 0; u = dict(five_hour=v(100, g) if g > time.time() else v(3, time.time() + 12000), seven_day=v(9, time.time() + 500000))
        d["cachedUsageUtilization"] = dict(fetchedAtMs=time.time() * 1000, accountUuid=q[0], utilization=u); open(CASA + "/.claude.json", "w").write(json.dumps(d))
    elif l == "peta": print("Error: se ha roto algo", flush=True); os._exit(3)
    elif l: print("eco", l, flush=True)
'''
V1, V2 = "aaaa1111-0000-4000-8000-000000000001", "bbbb2222-0000-4000-8000-000000000002"


class Banco(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.d = tempfile.mkdtemp(prefix="blazt-term-", dir=f"/run/user/{os.getuid()}"); cls.nombre = f"blazt-prueba-{os.getpid()}"
        for x in ("bin", "run", "estado", ".claude/sessions", "tienda", "juegos"): os.makedirs(f"{d}/{x}")
        with open(f"{d}/bin/claude", "w") as f: f.write(FALSO)
        os.chmod(f"{d}/bin/claude", 0o755)
        if TMUX == ["tmux"] and (t := shutil.which("tmux")): os.symlink(t, f"{d}/bin/tmux")      # esté donde esté
        os.makedirs(f"{d}/.config/blazt"); shutil.copy(f"{RAIZ}/tests/telegram_falso.py", f"{d}/.config/blazt/telegram"); os.chmod(f"{d}/.config/blazt/telegram", 0o755)
        open(f"{d}/.claude/.credentials.json", "w").close()
        with open(f"{d}/.claude.json", "w") as f: json.dump(dict(oauthAccount=dict(emailAddress="uno@ejemplo.com"), knownAccounts=dict(u=dict(emailAddress="uno@ejemplo.com"), d=dict(emailAddress="dos@ejemplo.com"))), f)
        with open(f"{d}/estado/uso.json", "w") as f: json.dump({"uno@ejemplo.com": dict(a=time.time(), uso=dict(cinco=[42, int(time.time()) + 9000], semana=[16, int(time.time()) + 300000]))}, f)
        for x in (".bashrc",):
            with open(f"{d}/{x}", "w") as f: f.write("PS1='> '\n")
        cls.env = {**{k: v for k, v in os.environ.items() if not k.startswith(("BLAZT", "CLAUDE", "CODEX", "TMUX", "LC_"))}, "LANG": "es_ES.UTF-8", "BLAZT_CASA": d, "HOME": d, "BLAZT_RUN": f"{d}/run", "BLAZT_STATE": f"{d}/estado", "BLAZT_TMUX": cls.nombre, "BLAZT_PPD": f"{d}/nada", "BLAZT_DEPURA": "1", "DISPLAY": ":99",
                   "PATH": f"{d}/bin:/usr/bin:/bin", "TERM": "xterm-256color", "SHELL": "/bin/bash"}
        c = lambda k, i, n: dict(clave=k, cli="claude", id=i, cwd=f"{d}/{n}", titulo=f"Trabajo de {n}", perfil="", ops=["--model", "opus"], estado="abierto", arranque="otro-arranque", pid=1, visto=time.time(), desde=1)
        from hashlib import sha1
        cls.k1, cls.k2 = (sha1(f"claude:{v}".encode()).hexdigest()[:10] for v in (V1, V2))
        with open(f"{d}/estado/chats.json", "w") as f: json.dump(dict(v=1, chats=[c(cls.k1, V1, "tienda"), c(cls.k2, V2, "juegos")]), f)
        os.makedirs(f"{d}/.claude/projects/x")
        for v, n in ((V1, "tienda"), (V2, "juegos")):
            with open(f"{d}/.claude/projects/x/{v}.jsonl", "w") as f: f.write(json.dumps(dict(cwd=f"{d}/{n}")) + "\n")
        cls.vivo = True; threading.Thread(target=cls.guardian_falso, daemon=True).start(); time.sleep(.1)
        cls.prepara(d); cls.conecta(140, 40)

    cola = True                                                           # si el guardián de mentira tiene una prueba esperando
    @classmethod
    def prepara(cls, d): pass

    @classmethod
    def guardian_falso(cls):
        while cls.vivo:
            e = dict(v=1, hora=int(time.time()), total=16000, disp=6200, swap_t=4095, swap_l=4095, tmp=12, nivel=0, psi=0, max_pesados=2, nivel_txt="tranquilo", contenedores=[], trabajos=[
                dict(id="t1", cli="claude", ses=V1, proy="tienda", clase="vitest", orden="npx vitest run", est="corre", tipo=2, mem=1900, pico=1900, cpu=99, seg=130, suele=200, pid_cli=1),
                dict(id="t3", cli="claude", ses=V2, proy="juegos", clase="servidor", orden="npx vite", est="corre", tipo=1, mem=40, pico=40, cpu=0, seg=900, suele=0, pid_cli=1),
                *[dict(id="t2", cli="codex", ses="", proy="juegos", clase="playwright", orden="npx playwright test", est="cola", tipo=2, mem=0, pico=0, cpu=0, seg=72, suele=0, pid_cli=1)] * cls.cola])
            with open(f"{cls.d}/run/e.n", "w") as f: json.dump(e, f)
            os.replace(f"{cls.d}/run/e.n", f"{cls.d}/run/estado.json"); time.sleep(1)

    @classmethod
    def conecta(cls, w, h):
        pid, cls.fd = pty.fork()
        if pid == 0:
            time.sleep(.1); os.execve(B, [B], cls.env)
        cls.pid = pid; cls.tam(w, h)
        cls.sale = bytearray(); sale, fd = cls.sale, cls.fd
        def traga():
            while True:
                try:
                    if not (b := os.read(fd, 65536)): return
                    sale.extend(b)
                except OSError: return
        threading.Thread(target=traga, daemon=True).start()

    @classmethod
    def tam(cls, w, h): fcntl.ioctl(cls.fd, termios.TIOCSWINSZ, struct.pack("HHHH", h, w, 0, 0)); os.kill(cls.pid, signal.SIGWINCH) if cls.pid else None

    def sesiones(self):
        """Los chats en marcha. La sesión en la que blazt mira la cuota no es uno: no se ve y se cierra sola."""
        r = []
        for f in sorted(os.listdir(f"{self.d}/.claude/sessions")):
            try: t = open(f"{self.d}/.claude/sessions/{f}").read()
            except OSError: continue                                                   # justo se acaba de cerrar
            if t and "blazt-uso" not in t: r.append(f)
        return r

    @classmethod
    def tearDownClass(cls):
        cls.vivo = False; cls.t("kill-server"); time.sleep(.3); shutil.rmtree(cls.d, ignore_errors=True)
        z = f"{os.environ.get('TMUX_TMPDIR') or '/tmp'}/tmux-{os.getuid()}/{cls.nombre}"; os.path.exists(z) and os.remove(z)

    @classmethod
    def t(cls, *a):
        return subprocess.run([*TMUX, "-L", cls.nombre, *a], capture_output=True, text=True).stdout

    def escribe(self, s): os.write(self.fd, s.encode())
    def panel(self): return self.t("capture-pane", "-p", "-t", "%0")
    def hueco(self): return next((l.split()[0] for l in self.t("list-panes", "-t", "=blazt:0", "-F", "#{pane_id}").splitlines() if l != "%0"), "")
    def chat(self): return self.t("capture-pane", "-p", "-t", self.hueco())
    def lista(self): return {c["clave"]: c for c in json.load(open(f"{self.d}/estado/chats.json"))["chats"]}
    def clic(self, x, y, b=0): self.escribe(f"\x1b[<{b};{x};{y}M\x1b[<{b};{x};{y}m")
    def pulsa(self, texto, b=0):
        time.sleep(.4)                                # menos sería un doble clic
        y, l = next((i, l) for i, l in enumerate(self.panel().splitlines(), 1) if texto in l); self.clic(l.index(texto) + 2, y, b)

    def en_lista(self): return "uevo" in self.panel() and "Volver" not in self.panel()
    def menu(self, texto):
        """El menú del botón secundario no está en ningún panel: solo se ve en lo que tmux manda a la ventana."""
        return texto in re.sub(r"\x1b[\[(][\d;?]*[a-zA-Z]", "", self.sale.decode(errors="replace"))

    def espera(self, cond, seg=25, que=""):
        fin = time.time() + seg
        while time.time() < fin:
            if r := cond(): return r
            time.sleep(.05)
        os.kill(int(self.t("display-message", "-p", "-t", "%0", "#{pane_pid}")), signal.SIGUSR1); time.sleep(.3); print(open(f"{self.d}/estado/pila.log").read() if os.path.exists(f"{self.d}/estado/pila.log") else "sin pila")
        self.fail(f"no pasó: {que}\n--- panel ---\n{self.panel()}\n--- chat ---\n{self.chat()}\n--- registro ---\n{open(self.d + '/estado/panel.log').read() if os.path.exists(self.d + '/estado/panel.log') else ''}")


class Terminal(Banco):
    def test_recorrido(self):
        e = self.espera
        e(lambda: "tienda" in self.panel() and "juegos" in self.panel() and self.panel().count("dormido") == 2, que="lista los chats de antes del reinicio, dormidos")
        p = self.panel(); print("\n" + p)
        self.assertIn("6,1 GB libres", p); self.assertRegex(p, r"vitest tienda +1,9 GB 2 min"); self.assertRegex(p, r"playwright juegos +en cola 1 min"); self.assertRegex(p, r"uno +5 h 42 % \(↻ 2h [23]\dm\)"); self.assertRegex(p, r"Semana +16 % \(↻ 3d 11h [12]\dm\)")
        e(lambda: re.search(r"CPU [▁▂▃▄▅▆▇█]{1,12} \d+ %", self.panel()), que="enseña los núcleos")
        self.assertFalse(self.sesiones(), "no debe abrir nada por su cuenta")
        self.assertIn("Tus chats están a la izquierda", self.chat())

        self.pulsa("tienda"); e(lambda: f"soy claude --model opus --resume {V1}" in self.chat().replace("\n", ""), que="el ratón retoma el chat con sus opciones")
        e(lambda: "en espera" in self.panel() and "Chat aaaa" in self.panel(), que="lo ve vivo y toma su título")
        self.escribe("hola\r"); e(lambda: "eco hola" in self.chat(), que="el teclado va al chat")
        self.escribe("trabaja\r"); e(lambda: "trabajando" in self.panel(), que="se ve trabajando")

        self.escribe("\x1b[24~"); time.sleep(.3); self.escribe("2"); e(lambda: V2 in self.chat().replace("\n", ""), que="F12 y 2 abre el segundo")
        h2 = self.hueco(); self.escribe("solo dos\r"); e(lambda: "eco solo dos" in self.chat())
        e(lambda: self.lista()[self.k2]["estado"] == "abierto" and self.lista()[self.k2].get("en_blazt"), que="queda apuntado como abierto")
        self.escribe("\x1b[24~"); time.sleep(.3); self.escribe("1"); e(lambda: self.hueco() != h2 and "eco hola" in self.chat(), que="vuelve al primero")
        self.assertNotIn("tamaño cambiado 2", self.chat()); self.escribe("sigo\r"); e(lambda: "eco sigo" in self.chat())

        self.escribe("\x1b2"); e(lambda: self.hueco() == h2, que="Alt+2 cambia directamente")
        self.escribe("\x1a"); time.sleep(.3); self.escribe("vivo\r"); e(lambda: "eco vivo" in self.chat(), que="Ctrl+Z no lo congela")

        self.escribe("\x1b[24~"); time.sleep(.3); self.escribe("d"); e(lambda: self.lista()[self.k2]["estado"] == "dormido" and len(self.sesiones()) == 1, que="d duerme el segundo")
        e(lambda: "dormido" in self.panel() and "Tus chats" in self.chat() or "> " in self.chat(), que="el hueco vuelve a la terminal de inicio")

        self.pulsa("tienda"); e(lambda: "eco sigo" in self.chat()); self.escribe("\x1b[24~"); time.sleep(.3); self.escribe("d")
        e(lambda: "Está a medias de un trabajo" in self.panel(), que="avisa si está trabajando"); self.escribe("\x1b"); e(self.en_lista); self.escribe("\x1b[24~"); time.sleep(.3)
        self.escribe("peta\r"); e(lambda: self.lista()[self.k1]["estado"] == "dormido" and "se ha roto algo" in self.panel(), que="si se rompe, sigue en la lista y dice por qué")

        self.pulsa("tienda"); e(lambda: "soy claude" in self.chat()); e(lambda: "en espera" in self.panel()); self.escribe("/exit\r")
        e(lambda: self.lista()[self.k1]["estado"] == "cerrado" and "tienda" not in self.panel().split("Pruebas")[0], que="si lo cierras tú, sale de la lista")

    def test_y_nuevo_y_estrecho(self):
        e = self.espera; e(self.en_lista)
        if self.t("display-message", "-p", "-t", "%0", "#{pane_active}").strip() != "1": self.escribe("\x1b[24~"); time.sleep(.3)
        self.escribe("n"); e(lambda: "¿En qué carpeta?" in self.panel()); self.pulsa("scribir la ruta"); e(lambda: "Escribe la carpeta" in self.panel()); self.escribe("tie\t"); time.sleep(.2); self.escribe("\r")
        e(lambda: "Abrir en tienda" in self.panel(), que="escribir y completar una carpeta"); self.pulsa("Claude"); e(lambda: "soy claude --session-id" in self.chat(), que="abre un chat nuevo")
        e(lambda: "tienda" in self.panel().split("Pruebas")[0]); id_ = re.search(r"--session-id ([0-9a-f-]+)", self.chat().replace("\n", ""))[1]

        self.escribe("\x1b[24~"); time.sleep(.3); self.escribe("1"); time.sleep(.5); self.escribe("\x1b[24~"); time.sleep(.2); self.escribe("d"); time.sleep(1.5)
        self.assertEqual(self.t("list-panes", "-t", "=blazt:0", "-F", "x").split(), ["x", "x"], "dormir un chat que se está abriendo no rompe el reparto")
        self.t("kill-pane", "-t", self.hueco()); e(lambda: self.t("list-panes", "-t", "=blazt:0", "-F", "x").split() == ["x", "x"], que="si desaparece la parte derecha, se rehace")
        time.sleep(1); self.pulsa("Chat " + id_[:4]); e(lambda: "soy claude --session-id" in self.chat(), que="y el chat nuevo sigue ahí")

        self.tam(80, 30); e(lambda: self.t("display-message", "-p", "-t", self.hueco(), "#{window_zoomed_flag} #{pane_width}").strip() == "1 80", que="en estrecho, el chat ocupa toda la pantalla")
        self.escribe("\x1b[24~"); e(lambda: self.t("display-message", "-p", "-t", "%0", "#{pane_active} #{pane_width}").strip() == "1 80", que="F12 enseña la lista a pantalla completa")
        self.tam(150, 42); e(lambda: self.t("display-message", "-p", "-t", "%0", "#{window_zoomed_flag} #{pane_width}").strip() == "0 36", que="al ensanchar vuelven los dos")

        pid = int(self.t("display-message", "-p", "-t", "%0", "#{pane_pid}")); os.kill(pid, signal.SIGKILL)
        e(lambda: self.t("display-message", "-p", "-t", "%0", "#{pane_pid}").strip() not in ("", str(pid)) and self.en_lista(), que="si el panel muere, vuelve solo")
        self.assertIn("soy claude", self.chat())

        self.escribe("\x1b[24~") if self.t("display-message", "-p", "-t", "%0", "#{pane_active}").strip() != "1" else None; time.sleep(.3)
        self.escribe("q"); time.sleep(.6); self.assertEqual(os.waitpid(self.pid, os.WNOHANG)[0], self.pid, "q sale"); type(self).pid = 0
        abiertos = [json.load(open(f"{self.d}/.claude/sessions/{x}")) for x in self.sesiones()]
        self.assertEqual([x["sessionId"] for x in abiertos if os.path.exists(f"/proc/{x['pid']}")], [id_], f"pero el chat sigue vivo, y solo ese: {abiertos}")
        self.conecta(150, 42); time.sleep(.8); e(lambda: "soy claude" in self.chat(), que="al volver está todo")

        self.t("kill-server"); time.sleep(.5); subprocess.run([B, "registrar"], env=self.env)
        k = next(c for c in self.lista().values() if c["id"] == id_); self.assertEqual(k["estado"], "dormido", "si tmux cae, el chat queda para retomarlo")
        self.conecta(150, 42); e(lambda: "dormido" in self.panel()); self.pulsa("Chat " + id_[:4]); e(lambda: f"soy claude --session-id {id_}" in self.chat().replace("\n", ""), que="sin nada escrito no hay qué retomar: se abre con el mismo identificador")


class Telegram(Banco):
    def test_el_boton(self):
        e = self.espera; e(lambda: self.panel().count("dormido") == 2); h = {}; f = f"{self.d}/.config/blazt"; manda = lambda v, t: self.t("send-keys", "-t", h[v], t, "Enter")
        def pedido(*que): return [x for x in map(json.loads, open(f"{f}/pedido")) if x[0] in que] if os.path.exists(f"{f}/pedido") else []
        def boton(antes, pon): self.pulsa(" Telegram"); e(lambda: antes + " (ahora)" in self.panel(), que="el menú dice cómo está"); self.pulsa(pon); e(lambda: re.search(rf"(?m)^ +Telegram +{pon.lower()} *$", self.panel()), que=f"queda en «{pon}»")
        for t, v in (("tienda", V1), ("juegos", V2)): self.pulsa(t); e(lambda: v in self.chat().replace("\n", "")); h[v] = self.hueco()
        e(lambda: self.panel().count("en espera") == 2); self.assertRegex(self.panel(), r"(?m)^ +Telegram +no *$"); self.assertEqual(open(f"{self.d}/estado/telegram").read(), "no\n", "empieza apagado, y así lo ven también los agentes")

        boton("No", "Solo avisar"); print("\n" + self.panel()); [manda(v, "trabaja") for v in h]; e(lambda: self.panel().count("trabajando") == 2); [manda(v, "fondo") for v in h]
        e(lambda: self.panel().count("trabajando") == 1, que="si solo deja un servidor en marcha, ha acabado; si es una prueba, espera a que termine"); e(lambda: pedido("sendMessage"), 40, "avisa"); self.assertEqual([x[1]["text"] for x in pedido("sendMessage")], ["Revisa el ordenador: «juegos: Chat bbbb» ha terminado."])

        open(f"{f}/sin_red", "w").close(); self.pulsa(" Telegram"); e(lambda: "Solo avisar (ahora)" in self.panel()); self.pulsa("Conversación entera"); e(lambda: "No ha funcionado: Telegram no" in self.panel(), que="si no se puede encender, el panel dice por qué"); self.assertRegex(self.panel(), r"(?m)^ +Telegram +solo avisar *$", "y se queda como estaba"); print("\n" + self.panel()); os.remove(f"{f}/sin_red")
        boton("Solo avisar", "Conversación entera"); print("\n" + self.panel()); self.assertNotIn("No ha funcionado", self.panel(), "el fallo de antes ya no cuenta"); self.assertEqual([x[1]["name"] for x in pedido("createForumTopic")], ["tienda: Chat aaaa", "juegos: Chat bbbb"]); hilos = {n.split(":")[0]: i for i, n in json.load(open(f"{self.d}/estado/telegram.json"))["hilos"].values()}
        manda(V1, "acaba"); e(lambda: pedido("getUpdates"), que="escucha")
        with open(f"{f}/entra.n", "w") as x: json.dump([dict(update_id=5, message=dict(message_id=77, date=int(time.time()), chat=dict(id=4242, type="private"), message_thread_id=hilos["tienda"], text="hola desde el móvil; ¿sigues?"))], x)
        os.rename(f"{f}/entra.n", f"{f}/entra.json"); e(lambda: "eco hola desde el móvil; ¿sigues? (por Telegram)" in self.t("capture-pane", "-p", "-t", h[V1]), que="lo que escribes en su hilo llega al chat"); self.assertNotIn("hola desde", self.t("capture-pane", "-p", "-t", h[V2]))
        e(lambda: pedido("setMessageReaction"), que="y lo confirma"); self.assertEqual(pedido("setMessageReaction")[0][1]["message_id"], "77"); manda(V1, "trabaja"); e(lambda: "trabajando" in self.panel())
        r = subprocess.run([B, "_dice", "ya está"], env={**self.env, "CLAUDE_CODE_SESSION_ID": V1}, capture_output=True, text=True); self.assertTrue(r.stdout.startswith("200\n"), r); self.assertEqual(pedido("sendMessage")[-1][1], dict(message_thread_id=str(hilos["tienda"]), text="ya está"))
        n = len(pedido("sendMessage")); manda(V1, "acaba"); manda(V2, "trabaja"); time.sleep(2.5); manda(V2, "acaba"); e(lambda: len(pedido("sendMessage")) > n, 40); time.sleep(3); x = pedido("sendMessage")[n:]; self.assertEqual([y[1]["message_thread_id"] for y in x], [str(hilos["juegos"])], "solo dice que ha acabado de quien no te ha escrito")

        boton("Conversación entera", "No"); r = subprocess.run(["pgrep", "-f", f"{f}/telegram getUpdates"], capture_output=True, text=True).stdout; self.assertEqual(r, "", "apagado no escucha"); log = f"{self.d}/estado/panel.log"; self.assertFalse(os.path.exists(log) and open(log).read())


class Energia(Banco):
    @classmethod
    def prepara(cls, d):
        """Un ordenador de mentira con perfiles de energía, y un sistema que no deja cambiarlos hasta que se da permiso con sudo."""
        p = f"{d}/sys/devices/system/cpu/cpufreq/policy0"; os.makedirs(p); cls.env = {**cls.env, "BLAZT_SYS": f"{d}/sys", "BLAZT_PPD": f"{d}/sys"}
        for f, t in ((f"{p}/energy_performance_preference", "balance_performance\n"), (f"{d}/sin_permiso", ""), (f"{d}/bin/sudo", f'#!/bin/sh\nprintf "%s\\n" "$@" > {d}/sudo\nrm {d}/sin_permiso\n'),
                     (f"{d}/bin/busctl", f"""#!/bin/sh
echo "$*" >> {d}/busctl
case "$*" in
  *" Profiles") echo '{{"type":"aa{{sv}}","data":[{{"Profile":{{"type":"s","data":"power-saver"}}}},{{"Profile":{{"type":"s","data":"balanced"}}}},{{"Profile":{{"type":"s","data":"performance"}}}}]}}' ;;
  *set-property*) [ -e {d}/sin_permiso ] && {{ echo "Failed to set property ActiveProfile: Access denied" >&2; exit 1; }}
    case "$*" in *performance) v=performance ;; *power-saver) v=power ;; *) v=balance_performance ;; esac; echo $v > {p}/energy_performance_preference ;;
esac
""")):
            with open(f, "w") as x: x.write(t)
        for x in ("sudo", "busctl"): os.chmod(f"{d}/bin/{x}", 0o755)

    def test_el_boton(self):
        e = self.espera; e(lambda: self.panel().count("dormido") == 2); self.pulsa("tienda"); e(lambda: V1 in self.chat().replace("\n", "")); h = self.hueco(); hay = lambda t: re.search(rf"(?m)^ +Energía +{t} *$", self.panel()); self.assertTrue(hay("equilibrado"), self.panel())
        self.pulsa("Energía"); e(lambda: "Equilibrado (ahora)" in self.panel()); print("\n" + self.panel()); self.pulsa("Rendimiento"); e(lambda: "Falta un permiso" in self.panel(), que="el sistema no deja, y lo dice"); print("\n" + self.panel()); self.assertFalse(os.path.exists(f"{self.d}/sudo"), "nada de contraseñas sin pulsar")
        self.pulsa("Darlo ahora"); e(lambda: "Permiso dado. Energía: rendimiento" in self.chat(), 20, que="se da y se cambia"); e(lambda: hay("rendimiento")); from pwd import getpwuid; yo = getpwuid(os.getuid()).pw_name; s = open(f"{self.d}/sudo").read(); self.assertIn("/etc/polkit-1/rules.d/50-blazt-energia.rules", s)
        self.assertIn(f'if (action.id == "org.freedesktop.UPower.PowerProfiles.switch-profile" && subject.user == "{yo}") return polkit.Result.YES;', s, "solo para ese usuario y solo para eso"); self.assertEqual(s.count("return"), 1)
        self.escribe("\r"); e(lambda: self.hueco() == h, que="al cerrarlo vuelve el chat que había"); os.remove(f"{self.d}/sudo"); self.pulsa("Energía"); e(lambda: "Rendimiento (ahora)" in self.panel()); self.pulsa("Ahorro"); e(lambda: hay("ahorro"), que="ya no pide nada"); self.assertFalse(os.path.exists(f"{self.d}/sudo"))
        r = subprocess.run([B, "energia", "equilibrado"], env=self.env, capture_output=True, text=True); self.assertEqual(r.stdout, "Energía: equilibrado\n"); e(lambda: hay("equilibrado"), que="si se cambia fuera, también se ve"); log = f"{self.d}/estado/panel.log"; self.assertFalse(os.path.exists(log) and open(log).read())


class Relevo(Banco):
    @classmethod
    def prepara(cls, d):
        with open(f"{d}/bin/systemctl", "w") as f: f.write(f'#!/bin/sh\necho "$*" >> {d}/systemctl\n')
        os.chmod(f"{d}/bin/systemctl", 0o755); open(f"{d}/estado/relevo", "w").close()

    def test_espera_a_que_no_haya_cola(self):
        """Un guardián nuevo no entra mientras haya algo esperando: al reiniciarse lo soltaría todo de golpe."""
        e = self.espera; e(lambda: "en cola" in self.panel()); time.sleep(3); f = f"{self.d}/systemctl"; self.assertFalse(os.path.exists(f)); type(self).cola = False
        e(lambda: os.path.exists(f), que="entra en cuanto no espera nadie"); time.sleep(2.5); self.assertEqual(open(f).read(), "--user restart blaztd.service\n", "y una sola vez"); self.assertFalse(os.path.exists(f"{self.d}/estado/relevo"))


class Idioma(Banco):
    prepara = classmethod(Energia.prepara.__func__)

    def test_de_uno_a_otro(self):
        e = self.espera; e(lambda: self.panel().count("dormido") == 2); self.pulsa("tienda"); e(lambda: V1 in self.chat().replace("\n", "")); e(lambda: "en espera" in self.panel()); h = self.hueco(); pid = lambda: self.t("display-message", "-p", "-t", h, "#{pane_pid}"); antes = pid()
        ES = re.compile(r"[áéíóúñ¿¡«»]|\b(de|en|el|la|que|libres|semana|cola|pausa|nuevo|anteriores|ayuda|pruebas?|dormido|espera|trabajando|ahora|volver|elige)\b", re.I)
        def ingles(que): p = self.panel(); self.assertIsNone(ES.search(re.sub(r"[Ee]spañol|Trabajo de \w+", "", p)), f"{que}\n{p}"); print("\n" + p)
        ahora = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(f"{self.d}/run/eventos", "w") as f: f.write(f"{ahora}\tpara\t“npx vitest” in tienda (claude)\tonly 816 MB were free.\n")
        self.pulsa("  ?"); e(lambda: "cambia de lista a chat" in self.panel()); self.pulsa("English"); e(lambda: re.search(r"(?m)^ +New +Earlier +\? *$", self.panel()), 20, que="el panel pasa a inglés")
        e(lambda: "idle" in self.panel() and "asleep" in self.panel()); p = self.panel(); self.assertRegex(p, r"6\.1 GB free"); self.assertRegex(p, r"uno +5 h 42% \(↻ 2h \d+m\)"); self.assertRegex(p, r"Week +16% \(↻ 3d 11h \d+m\)"); self.assertRegex(p, r"(?m)^ +Telegram +off *$"); self.assertRegex(p, r"playwright juegos +queued 1 min"); self.assertIn("I stopped a test in tienda", p); ingles("la lista")
        self.assertEqual((pid(), h in self.t("list-panes", "-s", "-t", "=blazt", "-F", "#{pane_id}")), (antes, True), "el chat ni se entera"); self.assertEqual(open(f"{self.d}/estado/idioma").read(), "en\n")
        for boton, dentro in ((" Telegram", "Full conversation"), (" Power", "As fast as it gets"), ("New", "Which folder?"), ("Earlier", "Earlier conversations"), ("  ?", "switch between list and chat")):
            self.pulsa(boton); e(lambda: dentro in self.panel(), que=boton); ingles(boton); self.t("send-keys", "-t", "%0", "Escape"); e(lambda: dentro not in self.panel() or boton == "Earlier", que="Esc vuelve")
        k = self.t("list-keys"); self.assertIn("New chat…", k); self.assertIn("Sleep and free its memory", k); self.assertNotIn("Pegar", k); r = lambda *a: subprocess.run([B, *a], env=self.env, capture_output=True, text=True).stdout
        self.assertRegex(r("status"), r"(?m)^Memory: 6\.1 GB free of 15\.6 GB"); self.assertRegex(r("chats"), r"idle +tienda"); self.assertIn("I can't find a chat like that", r("open", "zzz"))
        self.t("send-keys", "-t", "%0", "C-b", "i"); e(lambda: "English (now)" in self.panel(), que="la tecla no lo cambia de golpe: pregunta"); self.pulsa("Español"); e(lambda: re.search(r"(?m)^ +Nuevo +Anteriores +\? *$", self.panel()), 20, que="y vuelve al español"); e(lambda: "en espera" in self.panel()); self.assertEqual(pid(), antes); self.assertIn("paré una prueba de tienda", self.panel(), "lo que ya estaba apuntado se entiende igual")
        log = f"{self.d}/estado/panel.log"; self.assertFalse(os.path.exists(log) and open(log).read())


class Botones(Banco):
    def fondos(self):
        """El color de fondo de cada letra del panel, por líneas. tmux solo lo repite cuando cambia."""
        r, f = [], ""
        for l in self.t("capture-pane", "-e", "-p", "-N", "-t", "%0").split("\n"):
            r.append([])
            for cod, txt in re.findall(r"\x1b\[([\d;:]*)m|([^\x1b]+)", l):
                if txt: r[-1] += [f] * len(txt)
                elif m := re.search(r"48[;:]2[;:]+([\d;:]+?)(?:[;:](?:38|1|0)\b.*)?$", cod): f = m[1]
                elif cod in ("", "0") or re.search(r"\b49\b", cod): f = ""
        return r

    def test_lo_que_se_pulsa_parece_un_boton(self):
        """Toda línea con algo que hacer lleva su fondo, con un margen a cada lado; las demás, el del panel."""
        self.espera(lambda: self.panel().count("dormido") == 2 and "Semana" in self.panel()); time.sleep(.5); f = {l.split()[0]: x for l, x in zip(self.panel().splitlines(), self.fondos()) if l.strip()}; liso = f["blazt"][0]
        for k in ("blazt", "CPU", "RAM"): self.assertEqual(set(f[k]), {liso}, f"«{k}» solo se mira")
        for k in ("uno", "Semana", "Telegram"): self.assertEqual((f[k][0], f[k][-1], len(set(f[k][1:-1]))), (liso, liso, 1), k); self.assertNotEqual(f[k][1], liso, f"«{k}» se puede pulsar")
        self.assertEqual(f["uno"][1], f["Semana"][1], "hacen lo mismo"); self.assertNotEqual(f["Semana"][1], f["Telegram"][1], "y dos seguidos que hacen cosas distintas no se confunden")

    def test_se_ven_apretar(self):
        e = self.espera; e(lambda: self.panel().count("dormido") == 2); time.sleep(.5); y = next(i for i, l in enumerate(self.panel().splitlines(), 1) if "juegos" in l)
        fondo = lambda k: self.fondos()[k - 1][5]; normal = fondo(y); self.assertTrue(normal)
        self.escribe(f"\x1b[<0;6;{y}M"); e(lambda: fondo(y) != normal, que="se hunde al apretar"); self.assertEqual(fondo(y), fondo(y + 1), "las dos líneas del chat son un solo botón"); self.assertEqual(fondo(y + 3), normal); time.sleep(.5); self.assertEqual((fondo(y) != normal, self.sesiones()), (True, []), "y espera a que lo sueltes")
        self.escribe(f"\x1b[<0;6;{y + 8}m"); e(lambda: fondo(y) == normal, que="soltar fuera es arrepentirse"); time.sleep(.6); self.assertEqual(self.sesiones(), [])
        self.escribe(f"\x1b[<0;6;{y}M\x1b[<32;8;{y}M\x1b[<0;8;{y}m"); e(lambda: V2 in self.chat().replace("\n", ""), que="y si se mueve un poco, vale"); e(lambda: "en espera" in self.panel()); time.sleep(.5); abajo = next(f for f, l in zip(self.fondos(), self.panel().splitlines()) if "Anteriores" in l)
        self.assertEqual(len(set(abajo)), 2, "los botones de abajo tienen su propio fondo"); print("\n" + self.panel())

    def test_y_elegir_carpeta(self):
        """La ventana del escritorio la hace aquí un «zenity» de mentira, que contesta lo que haya en «elige»."""
        with open(f"{self.d}/bin/zenity", "w") as f: f.write(f'#!/bin/sh\necho "$DISPLAY $*" >> {self.d}/ventana\nwhile [ ! -e {self.d}/elige ]; do sleep .1; done\ncat {self.d}/elige; rm {self.d}/elige\n')
        os.chmod(f"{self.d}/bin/zenity", 0o755); e = self.espera; e(self.en_lista); self.pulsa("Nuevo"); e(lambda: "¿En qué carpeta?" in self.panel()); print("\n" + self.panel()); self.pulsa("xaminar…"); e(lambda: "Elige la carpeta" in self.panel())
        e(lambda: os.path.exists(f"{self.d}/ventana")); self.assertRegex(open(f"{self.d}/ventana").read(), r"^:99 --file-selection --directory --title ¿En qué carpeta\? ")
        open(f"{self.d}/e", "w").write(f"{self.d}/tienda\n"); os.rename(f"{self.d}/e", f"{self.d}/elige"); e(lambda: "Abrir en tienda" in self.panel(), que="abre en la elegida"); self.pulsa("Volver"); e(self.en_lista)
        self.pulsa("Nuevo"); e(lambda: "¿En qué carpeta?" in self.panel()); self.pulsa("xaminar…"); e(lambda: "Elige la carpeta" in self.panel()); self.pulsa("Cancelar"); e(lambda: "¿En qué carpeta?" in self.panel(), que="cancelar vuelve a la lista de carpetas")
        self.assertEqual(subprocess.run(["pgrep", "-f", f"{self.d}/bin/zenity"], capture_output=True, text=True).stdout, ""); self.escribe("\x1b"); e(self.en_lista)


CURL = '''#!/usr/bin/python3
"""Hace de curl y de Telegram. La dirección, que lleva la clave, tiene que llegar por la entrada."""
import json, os, re, sys, time
D = os.environ["HOME"]; ent = sys.stdin.read(); clave, m = re.search(r"/bot([^/]*)/(\\w+)", ent).groups(); c = dict(json.loads(l.partition(" = ")[2]).split("=", 1) for l in ent.splitlines() if l.startswith("data-urlencode")); di = lambda **k: print(json.dumps(k))
with open(D + "/pedido", "a") as f: f.write(json.dumps([m, c, sys.argv[1:]]) + "\\n")
if clave != "12345:" + "a" * 35: di(ok=False, error_code=401, description="Unauthorized")
elif m == "getMe": di(ok=True, result=dict(username="prueba_bot"))
elif m == "getUpdates":
    for _ in range(int(c.get("timeout") or 0) * 10):
        if os.path.exists(D + "/entra.json"): r = json.load(open(D + "/entra.json")); os.remove(D + "/entra.json"); di(ok=True, result=r); break
        time.sleep(.1)
    else: di(ok=True, result=[])
else: di(ok=True, result=dict(message_id=1))
'''


class SinTelegram(Banco):
    @classmethod
    def prepara(cls, d):
        os.remove(f"{d}/.config/blazt/telegram")
        with open(f"{d}/bin/curl", "w") as f: f.write(CURL)
        os.chmod(f"{d}/bin/curl", 0o755)

    def test_conectarlo(self):
        e, f, clave = self.espera, f"{self.d}/.config/blazt/telegram", "12345:" + "a" * 35; e(lambda: re.search(r"Telegram +configurar", self.panel())); limpio = lambda: re.sub(r"\x1b[\[(][\d;?]*[a-zA-Z]", "", self.sale.decode(errors="replace"))
        self.pulsa("Telegram"); e(lambda: "gasta tokens" in self.panel(), que="avisa de que un chat gasta"); print("\n" + self.panel()); self.pulsa("Que me ayude un chat"); e(lambda: re.search(r"soy claude --session-id [\w-]+ --model sonnet Ayúdame a conectar blazt con mi Telegram\.", self.chat().replace("\n", "")), que="abre un chat con el encargo")

        # a mano: una ventana encima del chat, donde la clave no se ve
        def abre(): time.sleep(.5); del self.sale[:]; self.pulsa("Telegram"); e(lambda: "Hacerlo yo" in self.panel()); self.pulsa("Hacerlo yo"); e(lambda: self.menu("@BotFather") and self.menu("Clave:") and self.menu("✕ Cerrar (Esc)"), que="abre la ventana")
        def cerrada(que): e(lambda: not subprocess.run(["pgrep", "-f", f"{B} telegram conecta|{RAIZ}/build/telegram.sh"], capture_output=True).stdout, 6, que); self.assertEqual([x for x in os.listdir(os.path.dirname(f)) if x.startswith("telegram")], [], "y no deja nada a medias"); self.assertRegex(self.panel(), r"Telegram +configurar")
        abre(); self.escribe("\x1b[A"); self.clic(60, 20); time.sleep(.4); self.escribe("\x1b"); cerrada("Esc la cierra; una flecha o un clic en otro sitio, no")
        abre(); self.clic(97, 10); cerrada("y el botón también")
        abre(); self.escribe(clave + "\r"); e(lambda: re.search(r"este número: \d{8}\b", limpio())); time.sleep(.5); self.escribe("\x1b"); cerrada("también mientras espera el número, y nadie se queda escuchando al bot")
        abre(); self.escribe("mala\r"); e(lambda: self.menu("Esa clave no vale"))
        self.escribe(clave + "\r"); e(lambda: re.search(r"este número: \d{8}\b", limpio()) and self.menu("@prueba_bot"), que="la comprueba y da un número"); n = re.search(r"este número: (\d{8})", limpio())[1]; self.assertNotIn(clave[:12], limpio()); self.assertFalse(os.path.exists(f))
        u = lambda i, t, quien, tipo="private": dict(update_id=i, message=dict(message_id=i, date=int(time.time()), text=t, chat=dict(id=quien, type=tipo)))
        with open(f"{self.d}/e.json", "w") as x: json.dump([u(1, n, 666, "group"), u(2, "hola", 777), u(3, n, 4242)], x)
        os.rename(f"{self.d}/e.json", f"{self.d}/entra.json"); e(lambda: self.menu("3. Conectado"), que="solo vale quien le envía ese número"); self.escribe("\r"); e(lambda: re.search(r"Telegram +no\b", self.panel()), que="y el botón aparece en el panel"); print("\n" + self.panel())
        self.assertEqual((open(f + ".clave").read(), os.stat(f + ".clave").st_mode & 0o777, os.path.exists(f + ".clave.nueva")), (f"{clave}\n4242\n", 0o600, False)); ps = [json.loads(l) for l in open(f"{self.d}/pedido")]
        self.assertEqual({tuple(x[2]) for x in ps}, {("-s", "-m", "65", "-K", "-")}, "ni la clave ni lo que se dice salen en la lista de procesos"); self.assertEqual((ps[-1][0], ps[-1][1]["chat_id"]), ("sendMessage", "4242"))

        with open(f, "w") as x: x.write("#!/bin/sh\n")
        r = subprocess.run([B, "telegram", "conecta"], env=self.env, capture_output=True, text=True, stdin=subprocess.DEVNULL); self.assertIn("Ya tienes un guion propio", r.stdout); self.assertEqual((r.returncode, open(f).read()), (1, "#!/bin/sh\n")); log = f"{self.d}/estado/panel.log"; self.assertFalse(os.path.exists(log) and open(log).read())


class SinCuota(Banco):
    """A quién se le dice «Continue», y cuándo: solo si dices que sí, solo si hay cuota y una vez a cada uno."""
    @classmethod
    def prepara(cls, d): cls.env["BLAZT_MINUTO"] = "3"

    def dichos(self): return [sum((json.loads(l).get("message") or {}).get("content") == "Continue" for l in open(f"{self.d}/.claude/projects/x/{v}.jsonl")) for v in (V1, V2)]
    def seguido(self): return " ".join(self.panel().replace("▎", "").split())
    def manda(self, hs, que): [self.t("send-keys", "-t", h, que, "Enter") for h in hs]
    def cuenta(self, q):
        """Como si hubieras vuelto a iniciar sesión en Claude Code, con otro correo."""
        f = f"{self.d}/.claude.json"; d = json.load(open(f)); d["oauthAccount"]["emailAddress"] = f"{q}@ejemplo.com"; open(f + ".n", "w").write(json.dumps(d)); os.rename(f + ".n", f); os.utime(f"{self.d}/.claude/.credentials.json")

    def test_continue(self):
        e = self.espera; e(lambda: self.panel().count("dormido") == 2); hs = []
        for t, v in (("tienda", V1), ("juegos", V2)): self.pulsa(t); e(lambda: v in self.chat().replace("\n", "")); hs.append(self.hueco())
        e(lambda: self.panel().count("en espera") == 2); self.manda(hs, "corta"); e(lambda: re.search(r"2 chats sin cuota Siguen solos a las? \d", self.seguido()), que="con la misma cuenta, siguen solos a su hora")

        # al cambiar de cuenta pregunta y, mientras no digas que sí, no escribe a nadie
        self.cuenta("dos"); e(lambda: "2 chats parados. ¿Que sigan?" in self.panel(), que="lo pregunta"); print("\n" + self.panel()); time.sleep(5); self.assertEqual(self.dichos(), [0, 0])
        self.pulsa("  No"); e(lambda: "Continue all" in self.panel() and "¿Que sigan" not in self.panel(), que="si dices que no, queda un botón"); print("\n" + self.panel()); time.sleep(4); self.assertEqual(self.dichos(), [0, 0])

        # esa cuenta tampoco tiene, y no se sabía: lo prueba con uno, y a los demás no les escribe hasta que haya
        fin = int(time.time()) + 15; open(f"{self.d}/seca", "w").write(str(fin)); self.pulsa("Continue all"); e(lambda: re.search(r"No hay cuota hasta las? [\d:]+\. A esa hora siguen los 2 chats\.", self.seguido()), que="lo dice"); self.assertEqual(sum(self.dichos()), 1)
        e(lambda: len(re.findall(r"Continue \d+:\d\d", self.panel())) == 2 and re.search(r"Continue a las? [\d:]+: 2 chats", self.panel()), que="cada chat enseña a qué hora"); print("\n" + self.panel())
        i = self.dichos().index(1); self.manda([hs[i]], "trabaja"); e(lambda: re.search(r"Continue a las? [\d:]+: 1 chat\b", self.panel()), que="el que activas tú sale de la lista"); self.assertLess(time.time(), fin)
        e(lambda: self.dichos() == [1, 1], 40, "a su hora se lo dice solo al que sigue parado"); self.assertGreaterEqual(time.time(), fin + 3, "y pasado el minuto"); self.assertIn("sigo con lo mío", self.t("capture-pane", "-p", "-t", hs[1 - i])); e(lambda: "Sigue 1 chat." in self.panel())

        # dos órdenes a la vez escriben una sola vez
        self.manda(hs, "corta"); e(lambda: "2 chats sin cuota" in self.panel()); ps = [subprocess.Popen([B, "continua"], env=self.env, stdout=subprocess.PIPE, text=True) for _ in "ab"]; s = sorted(p.communicate(timeout=60)[0] for p in ps); self.assertEqual((self.dichos(), s), ([2, 2], ["No había ningún chat parado.\n", "Siguen 2 chats.\n"]))

        # de la otra se sabe que no tiene hasta dentro de dos horas: el sí vale para entonces
        self.manda(hs, "corta"); time.sleep(1); self.cuenta("uno"); e(lambda: re.search(r"2 chats parados\. ¿Que sigan cuando vuelva la cuota, a las? [\d:]+\?", self.seguido()), que="sin cuota, pregunta para cuando vuelva"); self.pulsa("Sí"); e(lambda: re.search(r"Continue a las? [\d:]+: 2 chats", self.panel()))
        p = json.load(open(f"{self.d}/run/continua.json"))["a"]; self.assertEqual({x[1] for x in p.values()}, {True}); self.assertGreater(min(x[0] for x in p.values()), time.time() + 7000); self.assertEqual(self.dichos(), [2, 2])
        self.pulsa("Continue a la"); e(lambda: "Decir «Continue» a 2 chats" in self.panel() and "Cuando vuelva la cuota" in self.panel()); print("\n" + self.panel()); self.pulsa("Quitar el que hay"); e(lambda: "2 chats sin cuota" in self.panel() and "¿Que sigan" not in self.panel(), que="quitarlo es decir que no")
        self.assertEqual(json.load(open(f"{self.d}/run/continua.json"))["a"], {}); log = f"{self.d}/estado/panel.log"; self.assertFalse(os.path.exists(log) and open(log).read())


class AUnaHora(SinCuota):
    test_continue = None

    def test_a_una_hora(self):
        e = self.espera; e(lambda: self.panel().count("dormido") == 2); hs = []
        for t, v in (("tienda", V1), ("juegos", V2)): self.pulsa(t); e(lambda: v in self.chat().replace("\n", "")); hs.append(self.hueco())
        e(lambda: self.panel().count("en espera") == 2); plan = lambda: json.load(open(f"{self.d}/run/continua.json"))["a"] if os.path.exists(f"{self.d}/run/continua.json") else {}
        def ya(k): d = json.load(open(f"{self.d}/run/continua.json")); d["a"][k][0] = time.time(); open(f"{self.d}/run/continua.json", "w").write(json.dumps(d))

        # a uno, desde el botón secundario; vale también para uno que no cortó el límite
        self.pulsa("juegos", 2); e(lambda: self.menu("a una hora…")); time.sleep(.5); self.escribe("r"); e(lambda: "Decir «Continue» a juegos" in self.panel()); print("\n" + self.panel()); self.pulsa("En 15 minutos"); e(lambda: re.search(r"juegos +Continue \d+:\d\d", self.panel()))
        self.assertAlmostEqual(plan()[self.k2][0], time.time() + 900, delta=20); self.assertEqual(self.dichos(), [0, 0]); ya(self.k2); e(lambda: self.dichos() == [0, 1], que="a su hora se lo dice"); e(lambda: "trabajando" in self.panel()); self.assertEqual(plan(), {})

        # a varios, escribiendo la hora; si a esa hora ya está trabajando, no hace falta
        time.sleep(.5); self.escribe("\x1b[24~"); time.sleep(.3); self.escribe("r"); e(lambda: "Decir «Continue» a" in self.panel()); self.pulsa("legir más chats"); e(lambda: "¿A qué chats?" in self.panel()); self.pulsa("odos"); e(lambda: self.panel().count("✓") == 2); print("\n" + self.panel())
        self.pulsa("legir la hora"); e(lambda: "Decir «Continue» a 2 chats" in self.panel()); self.pulsa("Otra hora"); e(lambda: "¿A qué hora?" in self.panel()); self.escribe("mañana\r"); e(lambda: "No entiendo «mañana»" in self.seguido()); self.assertEqual(plan(), {})
        r = lambda *a: subprocess.run([B, *a], env=self.env, capture_output=True, text=True, timeout=60); s = r("continua", "45m", "tienda", "2"); self.assertRegex(s.stdout, r"«Continue» a 2 chats a las? \d+:\d\d\. Si entonces no hay cuota, cuando vuelva\."); self.assertEqual(set(plan()), {self.k1, self.k2})
        ya(self.k1); ya(self.k2); e(lambda: self.dichos() == [1, 1] and not plan(), que="solo al que no está trabajando"); self.assertEqual([r("continua", *x).returncode for x in (("nadie",), ("13:10",))], [1, 1], "y si no hay a quién, lo dice")


class Extra(Banco):
    """Lo que añades tú en ~/.config/blazt/extra.py."""
    @classmethod
    def prepara(cls, d):
        with open(f"{d}/.config/blazt/extra.py", "w") as f: f.write('''import sys
from blaztlib import cli, terminal
cli.ORDENES["saluda"] = lambda r: print("hola", *r)
terminal.MENU.append(("Saludar", "z"))
if sys.argv[1:2] == ["_panel"]:
    from blaztlib import panel
    class Mio(panel.Panel):
        def cuota(self): return super().cuota() + [self.fila((panel.C.gris, "Mi línea"), zona=("tecla", "z"))]
        def tecla(self, k): self.di("Hola desde lo mío") if k == "z" and not self.menu else super().tecla(k)
    panel.Panel = Mio
''')

    def test_lo_tuyo(self):
        e = self.espera; r = lambda *a: subprocess.run([B, *a], env=self.env, capture_output=True, text=True); e(lambda: re.search(r"(?m)^ +Mi línea *$", self.panel())); self.pulsa("Mi línea"); e(lambda: "Hola desde lo mío" in self.panel()); self.assertEqual(r("saluda", "tú").stdout, "hola tú\n")
        for x, y in ((8, next(i for i, l in enumerate(self.panel().splitlines(), 1) if "tienda" in l)), (100, 5)): time.sleep(.5); del self.sale[:]; self.clic(x, y, 2); e(lambda: self.menu("Saludar"), que="en los dos menús del botón secundario"); time.sleep(.4); self.escribe("\x1b"); time.sleep(.3)

        # si se rompe, lo dice y blazt sigue sin él
        with open(f"{self.d}/.config/blazt/extra.py", "w") as f: f.write("1 / 0\n")
        self.t("respawn-pane", "-k", "-t", "%0"); e(lambda: "Tu extra.py falla y sigo sin él: ZeroDivisionError" in " ".join(self.panel().replace("▎", "").split()) and "tienda" in self.panel()); self.assertNotIn("Mi línea", self.panel()); s = r("chats"); self.assertEqual(s.returncode, 0); self.assertIn("tienda", s.stdout); self.assertIn("Tu extra.py falla", s.stderr)


if __name__ == "__main__": unittest.main(verbosity=2, warnings="ignore")
