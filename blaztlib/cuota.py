"""Cuota de Claude: con qué cuenta trabajan los chats, cuánto llevan gastado de las 5 horas y de la semana, y cuándo se recarga.

blazt no lee credenciales ni le pregunta nada a Anthropic: usa lo que enseña la pantalla de uso de Claude Code y lo que dice un chat cuando
lo corta el límite."""
import datetime, json, os, re, shlex, time
from . import chats as ch, windows as w
from .base import BLAZT, CASA, EN, ESTADO, L, escribe, lee_json
from .terminal import escrito, tmux

SESION, AJUSTES = f"{CASA}/.claude/.credentials.json", f"{CASA}/.claude.json"       # de la primera solo se mira la fecha
MEMO, MEDIDA = f"{ESTADO}/cuota.json", f"{ESTADO}/uso.json"
CADA = 1800                                                                         # con chats trabajando, se vuelve a mirar cada media hora


def _fecha(f):
    try: return os.stat(f).st_mtime
    except OSError: return 0


def corto(c): return c.split("@")[0]


def cuando(t):
    """La hora de un momento cercano, con el día si hace falta: «18:40», «jue 0:00», «3 ene»."""
    x = time.localtime(t)
    if t - time.time() > 518400: return f"{x.tm_mday} {L(('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'), ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'))[x.tm_mon - 1]}"
    lejos = t - time.time() > 43200 and x[:3] != time.localtime()[:3]
    return (L(("lun", "mar", "mié", "jue", "vie", "sáb", "dom"), ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))[x.tm_wday] + " " if lejos else "") + f"{x.tm_hour}:{x.tm_min:02d}"


def hasta(t):
    c = cuando(t)
    if EN: return c.replace(" ", " at ") if ":" in c else c
    return ("la " if c.startswith("1:") else "las ") + c if " " not in c else "el " + (c.replace(" ", " a la " if " 1:" in c else " a las ") if ":" in c else c)


def alas(t):
    """«a las 18:40», «el jue a las 0:00», «el 3 ene»."""
    h = hasta(t); return ("at " if h[0].isdigit() and ":" in h else "on ") + h if EN else "a " * (h[:2] == "la") + h


def falta(t):
    """Lo que queda: «47m», «3h 20m», «2d 22h 3m»."""
    m = max(0, -int(-(t - time.time()) // 60)); d, h = m // 1440, m // 60 % 24; return f"{d}d " * (d > 0) + f"{h}h " * (d + h > 0) + f"{m % 60}m"


def momento(s, suelto=False):
    """Cuándo es «13:10», «45m» o «2h»; con «suelto» vale también «45», que son minutos. 0 si no se entiende."""
    s, x = s.lower().replace(" ", ""), time.localtime()
    if (m := re.fullmatch(r"(\d{1,2})[:.](\d\d)(am|pm)?", s)) and int(m[1]) < 24 and int(m[2]) < 60:
        h = int(m[1]) % 12 + 12 * (m[3] == "pm") if m[3] else int(m[1]); f = lambda d: time.mktime((*x[:2], x.tm_mday + d, h, int(m[2]), 0, 0, 0, -1))
        return f(0) if f(0) > time.time() else f(1)
    m = re.fullmatch(r"(\d{1,4})(m|min|h)" + "?" * suelto, s); return time.time() + int(m[1]) * (3600 if m[2] == "h" else 60) if m and int(m[1]) else 0


# ---------- qué cuenta y cuánta cuota ----------
_act = (-1, "")
def actual():
    """Correo de la cuenta en uso. Los ajustes de Claude pesan: solo se releen cuando cambia la sesión."""
    global _act
    m = _fecha(SESION)
    if m != _act[0] or time.time() - m < 20: _act = (m, ((lee_json(AJUSTES) or {}).get("oauthAccount") or {}).get("emailAddress", ""))
    return _act[1]


def _medida():
    """(cuándo, ventanas) de la última vez que se miró la pantalla de uso con esta cuenta."""
    x = (lee_json(MEDIDA) or {}).get(actual()) or {}; return x.get("a", 0), x.get("uso") or {}


FUENTES = [_medida]                                                                 # de dónde sale la cuota: vale la lectura más nueva


def _apunta(m, t, r):
    if not r or t <= m["desde"] or not m["actual"]: return
    # Una respuesta que ya iba en camino al iniciar sesión de nuevo trae aún la cuota de antes: se nota en que se renueva a la misma hora.
    otra = t - m["desde"] < 120 and next((c for c, x in m["cuentas"].items() if c != m["actual"] and any(x.get(k, [0, 0])[1] == v[1] for k, v in r.items())), "")
    c = m["cuentas"].setdefault(otra or m["actual"], {})
    if any(k in c and c[k][1] > t and v[0] < c[k][0] - 15 for k, v in r.items()): m.update(baja=t, desde=t)      # si baja antes de su hora, los cortes de antes ya no cuentan
    c.update(r)


_memo, _guardado = None, ("", 0)
def mira(cortes=()):
    """{"actual": correo, "cuentas": {correo: {"cinco": [%, hasta], "semana": [%, hasta]}}}. Recuerda la última cuota de cada correo;
    un chat cortado por el límite dice más que la última lectura."""
    global _memo, _guardado
    m = _memo = _memo or lee_json(MEMO) or dict(actual="", desde=0, visto=0, cuentas={}); a, (t, r) = actual(), max((f() for f in FUENTES), key=lambda x: x[0])
    if a and a != m["actual"]: m.update(actual=a, desde=_fecha(SESION) if m["actual"] else 0); _guardado = ("", 0)
    if t > m["visto"]: _apunta(m, t, r); m["visto"] = t
    for t, hasta, cual in cortes:
        if hasta > time.time(): _apunta(m, t, {"semana" if cual == "seven_day" or hasta - t > 18000 else "cinco": [100, hasta]})
    s = json.dumps(m)
    if s != _guardado[0] and time.time() - _guardado[1] > 60: escribe(MEMO, s); _guardado = (s, time.time())
    return m


def usada(v): return 0 if not v or v[1] < time.time() else v[0]                    # pasada su hora, la ventana empieza de cero


def libre(c): return usada(c.get("cinco")) < 100 and usada(c.get("semana")) < 100
def vuelve(c): return max((v[1] for v in c.values() if usada(v) >= 100), default=0)        # cuándo vuelve a haber cuota; 0 si la hay
def porciento(v): return L(f"{usada(v)} %", f"{usada(v)}%"), f" (↻ {falta(v[1])})" * (v[1] > time.time())      # lo gastado y lo que falta para que se recargue


def resumen(c, sep=", "):
    if not c.get("cinco"): return L("sin datos de su cuota", "no data on its quota")
    if t := vuelve(c): s, f = L("sin cuota hasta ", "no quota until ") + (hasta(t) if sep == ", " else cuando(t)), f"(↻ {falta(t)})"; return s + (" " if sep == ", " or len(s + f) < 32 else "\n") + f
    p = lambda k: "".join(porciento(c[k])); return L("5 h al ", "5 h at ") + p("cinco") + (sep + L("semana al ", "week at ") + p("semana") if c.get("semana") else "")


def dice(m, c): return f"{c}, {resumen(m['cuentas'].get(c, {}))}"


# ---------- la pantalla de uso ----------
def toca_mirar(m): return bool(m["actual"]) and m["visto"] < max(time.time() - CADA, m["desde"])


def ventanas(v):
    """De lo que enseña la pantalla de uso, {"cinco": [%, hasta], "semana": [%, hasta]}."""
    return {k: [round(x.get("utilization") or 0), int(datetime.datetime.fromisoformat(x["resets_at"]).timestamp())] for k, n in (("cinco", "five_hour"), ("semana", "seven_day")) if (x := v.get(n) or {}).get("resets_at")}


def carpeta_de_fiar():
    """Dónde abrir Claude Code sin que pregunte «¿Te fías de esta carpeta?», que no le toca contestar a blazt: una que ya hayas aceptado, mejor
    la de un chat abierto. La personal no vale: ahí lo pregunta cada vez. Si no hay ninguna, la de un chat o la personal."""
    si = [d for d, x in ((w.posix(k), x) for k, x in ((lee_json(AJUSTES) or {}).get("projects") or {}).items()) if x.get("hasTrustDialogAccepted") and d != CASA and os.path.isdir(d)]
    v = [v["cwd"] for v in ch.vivos() if v["cli"] == "claude" and os.path.isdir(v["cwd"])]; return next((d for d in v if d in si), (si or v or [CASA])[0])


def pantalla_de_uso(basta=bool):
    """(correo, datos) de la pantalla «/usage» de Claude Code: la abre donde no se ve, espera la respuesta y la cierra. No gasta cuota. Los
    datos pueden llegar en dos veces: «basta» dice si ya está lo que se busca y, si no, se le dan 8 segundos."""
    t0, pulsado, z = time.time(), 0, f"={ch.USO}:"
    tmux("new-session", "-d", "-s", ch.USO, "-x", 110, "-y", 50, "-c", carpeta_de_fiar(), "exec " + shlex.join([BLAZT, "_chat", "-", ch.programa("claude") or "claude", "--name", ch.USO, "--setting-sources", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']))
    try:
        while time.time() < (pulsado + 15 if pulsado else t0 + 45):
            time.sleep(.5)
            if not pulsado:
                if escrito(tmux("capture-pane", "-e", "-p", "-t", z, ok=False)) != "": continue               # aún arranca, o pregunta algo que no le toca contestar a blazt
                tmux("send-keys", "-t", z, "-l", "/usage"); time.sleep(.4); pulsado = time.time(); tmux("send-keys", "-t", z, "Enter"); continue
            d = lee_json(AJUSTES) or {}; u = d.get("cachedUsageUtilization") or {}; v = u.get("utilization") or {}
            if u.get("fetchedAtMs", 0) / 1000 < pulsado or not basta(v) and time.time() < pulsado + 8: continue
            return ((d.get("knownAccounts") or {}).get(u.get("accountUuid")) or {}).get("emailAddress") or actual(), v
        return None
    finally:                                                                      # que se despida: si se la corta, Claude Code cree que se ha roto y la próxima vez arranca con la pantalla antigua
        tmux("send-keys", "-t", z, "Escape", ok=False); time.sleep(.4); tmux("send-keys", "-t", z, "-l", "/exit", ok=False); time.sleep(.4); tmux("send-keys", "-t", z, "Enter", ok=False)
        for _ in range(12):
            time.sleep(.5)
            if tmux("list-panes", "-t", z, "-F", "#{pane_dead}", ok=False).strip() != "0": break
        tmux("kill-session", "-t", f"={ch.USO}", ok=False)


def apunta_uso(c, v): escribe(MEDIDA, json.dumps({**(lee_json(MEDIDA) or {}), c: dict(a=time.time(), uso=ventanas(v))}))


def mira_uso():
    r = pantalla_de_uso()
    if r: apunta_uso(*r)
    return 0 if r else 1
