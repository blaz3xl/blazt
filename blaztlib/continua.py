"""Que sigan los chats parados. A los que cortó el límite los retoma Claude Code cuando vuelve la cuota, pero no si mientras tanto has
vuelto a iniciar sesión o si falta más de un día: a esos hay que decirles «Continue», y eso solo se hace si tú quieres, solo si hay cuota y una vez."""
import fcntl, json, os, re, signal, time
from . import chats as ch
from .base import CASA, L, RUN, escribe, lee_json
from .cuota import hasta, mira
from .terminal import escrito, huecos, tmux

PASO, PLAN = f"{RUN}/paso.json", f"{RUN}/continua.json"
MINUTO = int(os.environ.get("BLAZT_MINUTO") or 60)                                 # lo que se le da a Claude Code para retomar solo los chats al volver la cuota
MENSAJE = "Continue"                                                               # al chat le basta con eso, y es lo que menos gasta


# ---------- lo que se está haciendo ----------
def di(texto, fin=False, mal=False, **mas):
    """Cuenta por dónde va: aquí y en el panel."""
    escribe(PASO, json.dumps(dict(pid=os.getpid(), texto=texto, fin=fin, mal=mal, hora=time.time(), **mas))); print(texto, flush=True)


def en_marcha():
    """Lo que hay a medias o acaba de terminar; None si no hay nada."""
    d = lee_json(PASO)
    if not d or time.time() - d["hora"] > (25 if d["fin"] else 1000): return None
    return d if d["fin"] or d.get("tecla") or os.path.exists(f"/proc/{d['pid']}/winpid") else None


def cancela():
    d = en_marcha()
    if not d or d["fin"] or d["pid"] == os.getpid(): return
    for f in () if d.get("tecla") else (os.killpg, os.kill):      # el grupo entero, con lo que haya lanzado
        try: f(d["pid"], signal.SIGTERM); break
        except (ProcessLookupError, PermissionError): pass
    os.remove(PASO)


def aparte(f, *a):
    """Lo lanza el panel sin nadie delante: si falla, que se vea."""
    try: return f(*a)
    except Exception as e: di(L(f"No ha funcionado: {e}", f"It did not work: {e}"), True, True); raise


# ---------- escribir en un chat ----------
def escribele(v, donde, ps, texto=MENSAJE, tuyo=False):
    """Le escribe como harías tú. Con «tuyo» son palabras tuyas que llegan de Telegram: si te estaba preguntando algo, cierra la pregunta y
    va como respuesta; si tenías algo a medio escribir, se aparta y vuelve luego. Devuelve "" si le llega o, si no, el motivo."""
    pane, subido = next((donde[p] for p in ch.ascendientes(v["pid"], ps) if p in donde), ("", False)); f = f"{CASA}/.claude/sessions/{v['pid']}.json"
    if not pane: return L("está en otra ventana", "it is in another window")
    if tuyo and v.get("espera", "") not in ("", "input needed"): return L("pide un permiso, y eso se contesta en el ordenador", "it asks for a permission, and that is answered on the computer")
    if subido: tmux("send-keys", "-t", pane, "-X", "cancel")
    for _ in range(3):
        s = tmux("capture-pane", "-e", "-p", "-t", pane); t = escrito(s)
        if t == "": break
        if t is None: return L("no enseña dónde escribir", "it shows nowhere to type")
        menu = v["est"] != "trabaja" and re.match(r"\d\. ", t)
        if not menu and not tuyo: return L("tiene algo a medio escribir", "it has something half typed")
        if menu and not tuyo and "for limit to reset" not in s: break               # un permiso o una pregunta: eso lo contestas tú
        tmux("send-keys", "-t", pane, "Escape" if menu else "C-s"); time.sleep(.6)  # Esc quita el menú sin elegir; Ctrl+S aparta el borrador
    if t: return L("tiene un menú abierto", "it has a menu open")
    pide = lambda: (lee_json(f) or {}).get("waitingFor"); pregunta = L("le ha salido una pregunta mientras le escribía", "it asked a question while I was typing")      # y ahí cada tecla podría elegir algo
    for _ in range(20):
        if not pide(): break
        time.sleep(.2)
    else: return pregunta
    c = ch.conversacion(v["id"]); desde = os.path.getsize(c) if c else 0
    for n, l in enumerate(texto.split("\n")):
        if n: tmux("send-keys", "-t", pane, "C-j")
        for i in range(0, len(l), 200):
            if pide(): return pregunta
            tmux("send-keys", "-t", pane, "-l", "--", re.sub(";$", r"\;", l[i:i + 200])); time.sleep(.03)     # de una vez, Claude lo tomaría por algo pegado
    time.sleep(.4)
    for n in range(24):
        if n in (0, 8, 16):                                                         # si a la primera no ha entrado, otra vez; pero nunca sobre un permiso que acabe de salir
            if pide(): return pregunta
            if not n or texto.startswith((escrito(tmux("capture-pane", "-e", "-p", "-t", pane)) or "\0")[:20]): tmux("send-keys", "-t", pane, "Enter")
        time.sleep(.5)
        if _recogido(v["id"], desde, texto) if tuyo else (lee_json(f) or {}).get("status") in ch.OCUPADO: return ""
    return L("no ha contestado", "it did not answer")


def _recogido(id_, desde, texto):
    """Si la conversación ya tiene ese texto: con el chat parado entra como mensaje y, si está trabajando, en su cola."""
    if not (c := ch.conversacion(id_)): return False
    with open(c, "rb") as f: f.seek(desde); return ('"content":' + json.dumps(texto[:60], ensure_ascii=False)[:-1]).encode() in f.read()


# ---------- «Continue» ----------
class Plan:
    """continua.json con cerrojo, que lo tocan el panel y las órdenes. «a»: {chat: [cuándo decirle «Continue», si es porque lo cortó el límite]};
    «no»: {chat: el corte tras el que has dicho que no siga}."""
    def __enter__(self): self.f = open(f"{PLAN}.cerrojo", "w"); fcntl.flock(self.f, fcntl.LOCK_EX); self.d = plan(); return self.d

    def __exit__(self, t, *_):
        if t is None: escribe(PLAN, json.dumps(self.d))
        self.f.close()


def plan(): return {"a": {}, "no": {}, **(lee_json(PLAN) or {})}


def planea(chats, t):
    """Apunta un «Continue» a esa hora para esos chats; con 0, se lo quita."""
    with Plan() as p:
        for c in chats:
            if t: p["a"][c["clave"]] = [t, c.get("est") == "cuota"]
            elif p["a"].pop(c["clave"], None) and c.get("corte"): p["no"][c["clave"]] = c["corte"][0]      # quitarlo es decir que no: que no lo vuelva a preguntar


def _otro_corte(id_, t0, cortado, seg):
    """El corte nuevo, si el límite vuelve a parar a un chat al que se acaba de escribir; None si contesta."""
    while True:
        c = ch.corte(id_)
        if c and c[0] > t0: return c
        if cortado and not c or time.time() > t0 + seg: return None
        time.sleep(.3)


def continua(quien=()):
    """Dice «Continue» a los chats que cortó el límite o, si se dice cuáles, a esos mientras no estén trabajando. El primero sirve de prueba:
    si el límite lo vuelve a parar, a los demás no se les escribe y todos quedan apuntados para cuando vuelva la cuota."""
    n, mal = 0, []; toca = lambda v: v["clave"] in quien and v["est"] != "trabaja" if quien else v["est"] == "cuota"
    with open(f"{RUN}/continua.cerrojo", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)                                                # de uno en uno: dos a la vez escribirían dos veces
        ks = {v["clave"]: v["est"] == "cuota" for v in ch.vivos() if toca(v)}
        for k, cortado in ks.items():
            ps = ch.procesos(()); v = next((v for v in ch.vivos(ps) if v["clave"] == k and toca(v)), None)
            if not v: continue                                                       # ha vuelto al trabajo mientras tanto
            t0 = time.time(); r = escribele(v, huecos(), ps); c = None if n else _otro_corte(v["id"], t0, cortado, 0 if r else 20)
            if c:
                h = c[1] if c[1] > time.time() else 0; mira([c])
                with Plan() as p: p["a"].update({x: [h + MINUTO, y] for x, y in ks.items()}) if h else p["no"].update({k: c[0]})
                di(L(f"No hay cuota hasta {hasta(h)}. ", f"No quota until {hasta(h)}. ") + (L(f"A esa hora siguen los {len(ks)} chats.", f"The {len(ks)} chats go on then.") if len(ks) > 1 else L("A esa hora sigue el chat.", "The chat goes on then.")) if h else L("Sigue sin haber cuota.", "There is still no quota."), True, not h); return 1
            if r: q = v["titulo"] or os.path.basename(v["cwd"]); mal.append(L(f"«{q}» {r}", f"“{q}” {r}"))
            else: n += 1
    t = [L(f"Sigue{'n' * (n > 1)} {n} chat{'s' * (n > 1)}.", f"{n} chat{'s' * (n > 1)} carrying on.")] * (n > 0) + [L(f"Sin avisar: {'; '.join(mal)}.", f"Not told: {'; '.join(mal)}.")] * bool(mal)
    di(" ".join(t), True, bool(mal)) if t else print(L("No había ningún chat parado.", "No chat was stopped.")); return 1 if mal else 0
