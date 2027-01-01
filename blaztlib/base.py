"""Rutas y utilidades comunes. Todo se puede redirigir por entorno para probarlo aparte."""
import json, os, re, socket, subprocess, sys, time, traceback
from . import windows as w

_ent = w.entorno()                                                      # de Windows mismo: MSYS2 no siempre pasa estas variables
CASA = os.environ.get("BLAZT_CASA") or w.posix(_ent.get("USERPROFILE") or os.path.expanduser("~"))
SITIO = os.environ.get("BLAZT_SITIO") or f"{w.posix(_ent.get('LOCALAPPDATA') or CASA + '/AppData/Local')}/blazt"          # aquí vive todo lo de blazt: MSYS2, los programas y lo que apunta
RUN = os.environ.get("BLAZT_RUN") or f"{SITIO}/run"
ESTADO = os.environ.get("BLAZT_STATE") or f"{SITIO}/estado"
LIB = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))      # carpeta con los programas
BLAZT = f"{LIB}/blazt"
TMUX = os.environ.get("BLAZT_TMUX") or "blazt"                          # nombre del servidor de tmux
os.environ.update(HOME=os.environ.get("BLAZT_CASA") or CASA, SHELL="/usr/bin/bash", MSYS2_ARG_CONV_EXCL="*")                          # a los programas de Windows, los argumentos tal cual
if "/usr/bin" not in os.environ.get("PATH", "").split(":")[:3]: os.environ["PATH"] = "/usr/bin:" + os.environ.get("PATH", "")


def lee(ruta, defecto="", n=-1):
    try:
        with open(ruta, encoding="utf-8", errors="replace") as f: return f.read(n)
    except OSError: return defecto


def lee_json(ruta, defecto=None):
    try: return json.loads(lee(ruta) or "null") or defecto
    except ValueError: return defecto


def escribe(ruta, texto, modo=0o600):
    """Sustituye el archivo de golpe: tras un apagón queda el viejo o el nuevo, nunca medio."""
    ruta = os.path.realpath(ruta)                    # si es un enlace, se cambia el archivo al que apunta
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = f"{ruta}.{os.getpid()}.n"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, modo)
    with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(texto); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, ruta)


# ---------- idioma ----------
RELEVO = f"{ESTADO}/relevo"                                              # hay un guardián nuevo esperando a que no quede nada en cola
IDIOMA = f"{ESTADO}/idioma"                                              # «es» o «en»; lo cambia «blazt idioma» y lo lee también el guardián
EN = not (lee(IDIOMA) or w.idioma()).startswith("es")


def relee_idioma():
    global EN
    EN = not (lee(IDIOMA) or w.idioma()).startswith("es")


def L(es, en):
    """El mismo texto en los dos idiomas, uno al lado del otro: así no se queda ninguno atrás."""
    return en if EN else es


_EN = dict(corre="running", cola="queued", pausa="paused", parando="stopping", resto="leftover", orden="command", guion="script", servidor="server", pruebas="tests", tipos="types", emulador="emulator", navegador="browser",
           contenedor="container", instalar="install", para="stopped", reanuda="resumed", nivel="level", turno="turn", inicio="start", fin="end") | {"sin sitio": "no room"}
def pal(c): return _EN.get(c, c) if EN else c                             # los códigos del guardián ya se leen bien en español


# ---------- cantidades ----------
def tam(mb): return f"{mb:.0f} MB" if mb < 1000 else f"{mb / 1024:.1f} GB".replace(".", L(",", "."))


def dura(s):
    s = max(0, int(s))
    return f"{s} s" if s < 60 else f"{s // 60} min" if s < 3600 else f"{s // 3600} h {s % 3600 // 60} min" if s < 86400 else L(f"{s // 86400} días", f"{s // 86400} days") if s >= 172800 else L("1 día", "1 day")


def guardian():
    """Último estado publicado, o None si el guardián no está en marcha."""
    d = lee_json(f"{RUN}/estado.json")
    return d if d and time.time() - d["hora"] < 20 else None


def pide(txt):
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3); s.connect(f"{RUN}/sock"); s.sendall((txt + "\n").encode())
            b = b""
            while x := s.recv(65536): b += x
            return b.decode(errors="replace").strip()
    except OSError: return L("el guardián no contesta", "the guardian does not answer")


def arranca_guardian(*a, prog=BLAZT):
    """Lo deja en marcha aparte. Si ya hay uno, el nuevo se da cuenta y se va."""
    w.aparte([prog, "_guardian", *a])


def releva_guardian(prog=BLAZT):
    """Cambia el guardián por el recién instalado: el de antes suelta lo que tenga y se va."""
    if os.path.exists(RELEVO): os.remove(RELEVO)
    pide("SAL"); arranca_guardian("espera", prog=prog)


def tmux_base(): return ["tmux", "-u", "-L", TMUX]



def tmux_version():
    """(3, 6) si es «tmux 3.6a»; (0, 0) si no hay tmux."""
    try: v = subprocess.run([*tmux_base()[:-2], "-V"], capture_output=True, text=True)
    except OSError: return 0, 0
    m = re.search(r"(\d+)\.(\d+)", v.stdout); return (int(m[1]), int(m[2])) if m else (99, 0) if not v.returncode else (0, 0)


# ---------- lo tuyo ----------
def extra():
    """Carga ~/.config/blazt/extra.py si existe: Python corriente que puede añadir órdenes (cli.ORDENES), opciones al botón secundario
    (terminal.MENU), otra cuota (cuota.FUENTES) o un panel cambiado (panel.Panel). Si falla, se apunta y blazt sigue sin él."""
    f = f"{CASA}/.config/blazt/extra.py"
    if "blazt_extra" in sys.modules or not os.path.exists(f): return ""
    from importlib import util
    s = util.spec_from_file_location("blazt_extra", f); sys.modules["blazt_extra"] = m = util.module_from_spec(s)
    try: s.loader.exec_module(m); return ""
    except Exception as e:
        os.makedirs(ESTADO, exist_ok=True)
        with open(f"{ESTADO}/panel.log", "a") as g: g.write(time.strftime("%F %T\n") + traceback.format_exc() + "\n")
        return f"{type(e).__name__}: {e}"
