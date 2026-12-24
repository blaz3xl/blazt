"""Instalar, quitar y comprobar. Cada archivo ajeno que se toca se copia antes a ~/.local/state/blazt/copias."""
import json, os, re, shutil, subprocess, sys, time, tomllib
from .base import CASA, ESTADO, IDIOMA, L, LIB, RELEVO, RUN, escribe, guardian, lee, tmux_version

DEST, BIN, UNID = f"{CASA}/.local/lib/blazt", f"{CASA}/.local/bin/blazt", f"{CASA}/.config/systemd/user"
CONF = f"{CASA}/.config/blazt/blazt.conf"
CLAUDE, CODEX, OPENCODE = f"{CASA}/.claude/settings.json", f"{CASA}/.codex/config.toml", f"{CASA}/.config/opencode"
PREF, BENV = f"{DEST}/blazt-sh", f"{DEST}/bashenv.sh"
INI, FIN = "# >>> blazt: cola y límites de memoria (se quita con «blazt desinstalar»)", "# <<< blazt"


def sc(*a): return subprocess.run(["systemctl", "--user", *a], capture_output=True, text=True)


def guarda_copia(ruta):
    if os.path.exists(ruta):
        d = f"{ESTADO}/copias/{time.strftime('%Y%m%d-%H%M%S')}"; os.makedirs(d, mode=0o700, exist_ok=True); shutil.copy2(ruta, f"{d}/{ruta.replace(CASA + '/', '').lstrip('.').replace('/', '_')}")


def igual(a, b):
    try:
        with open(a, "rb") as x, open(b, "rb") as y: return x.read() == y.read()
    except OSError: return False


# ---------- integración con cada CLI: cada función dice qué ha hecho ----------
def _json(ruta, cambia):
    t = lee(ruta); d = json.loads(t or "{}"); antes = json.dumps(d); cambia(d)
    if json.dumps(d) == antes: return False
    guarda_copia(ruta); escribe(ruta, json.dumps(d, ensure_ascii=False, indent=2) + ("\n" if t.endswith("\n") or not t else ""), os.stat(ruta).st_mode & 0o777 if t else 0o600); return True


def claude(pon):
    if not os.path.isdir(os.path.dirname(CLAUDE)): return L("no está instalado", "not installed")
    otro = []
    def f(d):
        e = d.get("env", {}); v = e.get("CLAUDE_CODE_SHELL_PREFIX")
        if v and v != PREF: otro.append(v)
        elif pon: d.setdefault("env", {})["CLAUDE_CODE_SHELL_PREFIX"] = PREF
        elif v:
            del e["CLAUDE_CODE_SHELL_PREFIX"]
            if not e: del d["env"]
    c = _json(CLAUDE, f)
    return L(f"ya usaba otro envoltorio ({otro[0]}); no lo toco", f"already uses another wrapper ({otro[0]}); I leave it alone") if otro else (L("listo", "done") if c else L("ya estaba", "already there")) if pon else L("quitado", "removed")


def _codex_sin(t):
    """El archivo sin lo nuestro. Codex apunta sus cosas donde le parece, también entre las marcas: eso se queda."""
    mia = rf'[ \t]*BASH_ENV[ \t]*=[ \t]*"{re.escape(BENV)}"[ \t]*\n'; cab = r"\[shell_environment_policy\.set\][ \t]*\n"; ini, fin = re.escape(INI), re.escape(FIN)
    n = re.sub(rf"\n*{ini}\n{cab}{mia}{fin}\n?", "\n", t)                                # tal como se puso
    suyo = INI in n or FIN in n; n = re.sub(rf"^{mia}", "", n, flags=re.M)               # aunque Codex haya reescrito el archivo sin los comentarios
    return re.sub(rf"^{cab}(?=\s*(?:\[|\Z))", "", re.sub(rf"^(?:{ini}|{fin})\n?", "", n, flags=re.M), flags=re.M) if suyo else n


def _codex_resto(t):
    """Lo que dice, sin contar lo nuestro: para comprobar que lo demás no cambia."""
    d = tomllib.loads(t); p = d.get("shell_environment_policy"); s = p.get("set") if isinstance(p, dict) else None
    if isinstance(s, dict):
        if s.get("BASH_ENV") == BENV: del s["BASH_ENV"]
        if not s: del p["set"]
        if not p: del d["shell_environment_policy"]
    return d


def codex(pon):
    if not os.path.exists(CODEX): return L("no está instalado", "not installed")
    t = lee(CODEX); n = _codex_sin(t)
    try:
        if pon:
            s = tomllib.loads(n).get("shell_environment_policy", {}).get("set", {})
            if s.get("BASH_ENV"): return L("ya usaba otro BASH_ENV; no lo toco", "already uses another BASH_ENV; I leave it alone")
            if m := re.search(r"^\[shell_environment_policy\.set\][ \t]*\n", n, re.M): n = n[:m.end()] + f'BASH_ENV = "{BENV}"\n' + n[m.end():]
            elif re.search(r"^[ \t]*set[ \t]*=", n, re.M) and s: return L("tiene una configuración que no sé ampliar; añade tú BASH_ENV", "has a setting I can't extend; add BASH_ENV yourself")
            else: n = n.rstrip("\n") + f'\n\n{INI}\n[shell_environment_policy.set]\nBASH_ENV = "{BENV}"\n{FIN}\n'
        igual = _codex_resto(n) == _codex_resto(t)
    except ValueError: igual = False
    if not igual: return L(f"no sé cambiar su configuración sin tocar lo demás; la dejo como está ({CODEX})", f"I can't change its settings without touching the rest; I leave them as they are ({CODEX})")
    if n == t: return L("ya estaba", "already there") if pon else L("quitado", "removed")
    guarda_copia(CODEX); escribe(CODEX, n, os.stat(CODEX).st_mode & 0o777); return L("listo", "done") if pon else L("quitado", "removed")


def opencode(pon):
    if not os.path.isdir(OPENCODE): return L("no está instalado", "not installed")
    f = f"{OPENCODE}/plugins/blazt.js"
    if not pon:
        if os.path.exists(f): os.remove(f)
        return L("quitado", "removed")
    t = lee(f"{DEST}/opencode.js")
    if lee(f) == t: return L("ya estaba", "already there")
    os.makedirs(os.path.dirname(f), exist_ok=True); escribe(f, t, 0o644); return L("listo", "done")


# ---------- órdenes ----------
def instalar():
    r = subprocess.run([sys.executable, "-B", "-c", "from blaztlib import cli, panel, terminal"], cwd=LIB, capture_output=True, text=True)
    if r.returncode: print(L("No instalo nada: lo nuevo no arranca, y así lo que tienes en marcha sigue igual.\n", "Installing nothing: the new version does not start, and this way what you have running stays as it is.\n") + r.stderr.strip()[-700:]); return 1
    if tmux_version() < (1, 0): print(L("Falta tmux. Instálalo y repite: sudo apt install tmux (o dnf, pacman…)", "tmux is missing. Install it and try again: sudo apt install tmux (or dnf, pacman…)")); return 1
    if tmux_version() < (3, 6): print(L("Ojo: blazt está probado con tmux 3.6 y el tuyo es anterior; puede que algo no salga bien.", "Note: blazt is tested with tmux 3.6 and yours is older; something may not look right."))
    # Reiniciar el guardián suelta de golpe todo lo que está en cola o en pausa: solo si de verdad ha cambiado y, si hay algo esperando, ya lo hará el panel.
    nuevo = not all(igual(f"{LIB}/{n}", f"{d}/{n}") for n, d in (("blaztd", DEST), ("blazt.service", UNID), ("blaztd.service", UNID))); tmux = "tmux/usr/bin/tmux"
    if os.path.realpath(LIB) != os.path.realpath(DEST):
        for n in ("blaztd", "blazt-sh", "blazt", "bashenv.sh", "opencode.js", "telegram.sh"):          # de uno en uno y de golpe: puede haber órdenes usándolos
            os.makedirs(DEST, exist_ok=True); shutil.copy2(f"{LIB}/{n}", f"{DEST}/{n}.n"); os.replace(f"{DEST}/{n}.n", f"{DEST}/{n}")
        for n in ["blaztlib"] + ["tmux"] * (os.path.exists(f"{LIB}/{tmux}") and not igual(f"{LIB}/{tmux}", f"{DEST}/{tmux}")):
            shutil.rmtree(f"{DEST}/{n}.n", ignore_errors=True); shutil.copytree(f"{LIB}/{n}", f"{DEST}/{n}.n", symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.rmtree(f"{DEST}/{n}.v", ignore_errors=True)
            if os.path.exists(f"{DEST}/{n}"): os.rename(f"{DEST}/{n}", f"{DEST}/{n}.v")
            os.rename(f"{DEST}/{n}.n", f"{DEST}/{n}"); shutil.rmtree(f"{DEST}/{n}.v", ignore_errors=True)
        for n in ("blazt.service", "blaztd.service"): escribe(f"{UNID}/{n}", lee(f"{LIB}/{n}"), 0o644)
        if not os.path.exists(CONF): escribe(CONF, lee(f"{LIB}/{L('blazt.conf', 'blazt.en.conf')}").replace("@LIB@", DEST), 0o644)
    if not os.path.exists(IDIOMA): escribe(IDIOMA, L("es", "en") + "\n")       # que todos lean el mismo, tenga cada uno el entorno que tenga
    os.makedirs(os.path.dirname(BIN), exist_ok=True)
    if not os.path.lexists(BIN) or os.path.islink(BIN):
        if os.path.lexists(BIN): os.remove(BIN)
        os.symlink(f"{DEST}/blazt", BIN)
    print(L("Programas en", "Programs in"), DEST)
    if nuevo and any(t["est"] in ("cola", "pausa") for t in (guardian() or {}).get("trabajos", [])): nuevo = False; escribe(RELEVO, ""); print(L("El guardián nuevo entrará solo en cuanto no haya nada en cola ni en pausa.", "The new guardian will step in by itself as soon as nothing is queued or paused."))
    sc("daemon-reload"); sc("enable", "--now", "blazt.service"); sc("enable", "blaztd.service"); r = sc("restart" if nuevo else "start", "blaztd.service")
    for _ in range(30):
        if guardian(): break
        time.sleep(.1)
    if r.returncode or not guardian(): print(L("El guardián no arranca, así que no conecto las CLI:\n", "The guardian does not start, so I am not connecting the CLIs:\n") + (r.stderr or sc("status", "blaztd.service").stdout)); return 1
    print(L("Guardián en marcha; arrancará solo con el ordenador.", "Guardian running; it will start by itself with the computer."))
    for n, f in (("Claude Code", claude), ("Codex", codex), ("OpenCode", opencode)): print(f"{n}: {f(True)}")
    subprocess.run([f"{DEST}/blazt", "_recarga"])
    print(L("Los chats de Claude Code ya abiertos lo usan desde ahora; los de Codex y OpenCode, cuando los vuelvas a abrir. Para empezar: blazt", "Claude Code chats already open use it from now on; Codex and OpenCode ones, when you open them again. To start: blazt"))
    return 0


def desinstalar():
    for n, f in (("Claude Code", claude), ("Codex", codex), ("OpenCode", opencode)): print(f"{n}: {f(False)}")
    sc("disable", "--now", "blaztd.service"); sc("disable", "--now", "blazt.service")
    for n in ("blazt.service", "blaztd.service"):
        if os.path.exists(f"{UNID}/{n}"): os.remove(f"{UNID}/{n}")
    sc("daemon-reload"); sc("reset-failed", "blazt.service", "blaztd.service")
    if os.path.islink(BIN): os.remove(BIN)
    shutil.rmtree(RUN, ignore_errors=True)
    if os.path.exists(f"{ESTADO}/telegram"): os.remove(f"{ESTADO}/telegram")            # sin el botón, que nadie siga haciéndole caso
    for n in os.listdir(DEST) if os.path.isdir(DEST) else ():            # los chats que sigan abiertos aún llaman a estos dos: sin guardián solo ejecutan la orden
        if n not in ("blazt-sh", "bashenv.sh"): (shutil.rmtree if os.path.isdir(f"{DEST}/{n}") else os.remove)(f"{DEST}/{n}")
    print(L(f"Quitado. Se conservan tu lista de chats y las copias en {ESTADO} y los ajustes en {CONF}.", f"Removed. Your chat list and the backups stay in {ESTADO} and the settings in {CONF}."))
    if os.path.exists(f"{CASA}/.config/blazt/telegram.clave"): print(L("Queda también la clave de tu bot de Telegram. Si no lo vas a usar más: rm ~/.config/blazt/telegram*", "The key of your Telegram bot stays too. If you won't use it again: rm ~/.config/blazt/telegram*"))
    print(L(f"Los chats abiertos aún llaman a {DEST}/blazt-sh, que ya no limita nada. Cuando los cierres puedes borrar esa carpeta.", f"Open chats still call {DEST}/blazt-sh, which no longer limits anything. Once you close them you can delete that folder.")); return 0


def comprobar():
    mal = 0
    def di(ok, que, si_no=""):
        nonlocal mal; mal += not ok; print((L("  bien  ", "  ok    ") if ok else L("  MAL   ", "  BAD   ")) + que + ("" if ok or not si_no else f": {si_no}"))
    for u in ("blazt.service", "blaztd.service"): di(sc("is-active", u).stdout.strip() == "active", L(f"servicio {u}", f"service {u}"), f"systemctl --user status {u}")
    g = guardian(); di(bool(g), L("el guardián publica el estado", "the guardian publishes its state"))
    m = re.search(r"VmLck:\s+(\d+)", lee(f"/proc/{sc('show', '-p', 'MainPID', '--value', 'blaztd.service').stdout.strip()}/status")); di(bool(m and int(m[1]) > 0), L("el guardián está fijado en memoria", "the guardian is locked in memory"))
    e = dict(os.environ, HOME=CASA, BASH_ENV=BENV); [e.pop(k, None) for k in ("BLAZT_JOB", "BLAZT_OFF")]
    r = subprocess.run(["/bin/bash", "-c", "cat /proc/self/cgroup; echo $BLAZT_JOB"], env=e, capture_output=True, text=True).stdout
    di("/trabajos/t-" in r, L("una orden de Codex u OpenCode entra en su grupo", "a Codex or OpenCode command enters its group"))
    r = subprocess.run([PREF, "source /x/shell-snapshots/y 2>/dev/null; cat /proc/self/cgroup"], env={k: v for k, v in e.items() if k != "BASH_ENV"}, capture_output=True, text=True).stdout
    di("/trabajos/t-" in r, L("una orden de Claude Code entra en su grupo", "a Claude Code command enters its group"))
    d = json.loads(lee(CLAUDE) or "{}").get("env", {}).get("CLAUDE_CODE_SHELL_PREFIX"); di(d == PREF, L("Claude Code conectado", "Claude Code connected"), L("blazt instalar", "blazt install"))
    if os.path.exists(CODEX): di(tomllib.loads(lee(CODEX)).get("shell_environment_policy", {}).get("set", {}).get("BASH_ENV") == BENV, L("Codex conectado", "Codex connected"), L("blazt instalar", "blazt install"))
    if os.path.isdir(OPENCODE): di(os.path.exists(f"{OPENCODE}/plugins/blazt.js"), L("OpenCode conectado", "OpenCode connected"), L("blazt instalar", "blazt install"))
    v = tmux_version(); di(v >= (1, 0), L("la terminal (tmux) funciona", "the terminal (tmux) works"), L("instala tmux", "install tmux"))
    if (1, 0) <= v < (3, 6): print(L(f"  ojo   blazt está probado con tmux 3.6 y el tuyo es {v[0]}.{v[1]}", f"  note  blazt is tested with tmux 3.6 and yours is {v[0]}.{v[1]}"))
    if g and g["tmp"] >= 500: print(L(f"  ojo   /tmp está en memoria y ahora ocupa {g['tmp']} MB", f"  note  /tmp is in memory and now takes {g['tmp']} MB"))
    return 1 if mal else 0
