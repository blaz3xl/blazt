"""Instalar, quitar y comprobar. Todo va a %LOCALAPPDATA%\\blazt, sin permisos de administrador. No se toca la configuración de ningún agente: el
guardián mira desde fuera. Lo único que sale de ahí es el acceso directo y la orden «blazt»."""
import os, re, shutil, subprocess, sys
from . import windows as w
from .base import CASA, ESTADO, IDIOMA, L, LIB, RELEVO, RUN, SITIO, escribe, guardian, lee, pide, releva_guardian, tmux_version

DEST, BIN = f"{SITIO}/lib", f"{CASA}/.local/bin"
CONF, VENTANA = f"{CASA}/.config/blazt/blazt.conf", f"{SITIO}/ventana.conf"
MSYS = f"{w.posix(w.entorno().get('LOCALAPPDATA') or CASA + '/AppData/Local')}/blazt/msys64/usr/bin"
MARCA = "blazt (Windows)"                                              # por esto se sabe que un archivo es nuestro
LANZA = {"blazt.cmd": f'@rem {MARCA}\r\n@"{w.nativa(MSYS)}\\python3.exe" "{DEST}/blazt" %*\r\n',          # para cmd y PowerShell
         "blazt": f'#!/bin/sh\n# {MARCA}\nexec env MSYS2_ARG_CONV_EXCL="*" "{MSYS}/python3.exe" "{DEST}/blazt" "$@"\n'}     # para Git Bash, que es donde escriben los agentes


def _ps(orden):
    r = subprocess.run(["/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ErrorActionPreference='Stop'; " + orden], capture_output=True, env={**os.environ, **{k: v for k, v in w.entorno().items() if k.upper() != "PATH"}})
    return r.returncode, (r.stdout or r.stderr).decode("utf-8", "replace").strip()


def _q(s): return "'" + s.replace("'", "''") + "'"
def _enlace(): return "$d=" + (_q(w.nativa(x)) if (x := os.environ.get("BLAZT_ESCRITORIO")) else "[Environment]::GetFolderPath('Desktop')") + "; $f=Join-Path $d 'blazt.lnk'; $w=New-Object -ComObject WScript.Shell; "


def argumentos(): return f'-c "{w.nativa(VENTANA)}" -i "{w.nativa(DEST)}\\integra\\blazt.ico" -t blazt -h error -e /usr/bin/python3 "{DEST}/blazt"'


def acceso():
    """El acceso directo del escritorio. Devuelve (si ha ido bien, dónde está o qué ha pasado)."""
    c, t = _ps(_enlace() + f"$s=$w.CreateShortcut($f); $s.TargetPath={_q(w.nativa(MSYS) + chr(92) + 'mintty.exe')}; $s.Arguments={_q(argumentos())}; $s.IconLocation={_q(w.nativa(DEST) + chr(92) + 'integra' + chr(92) + 'blazt.ico')}; "
                           f"$s.WorkingDirectory={_q(w.nativa(CASA))}; $s.Description={_q(L('Todos tus chats de Claude Code en una ventana', 'All your Claude Code chats in one window'))}; $s.Save(); $f")
    return c == 0, t


def igual(a, b):
    try:
        with open(a, "rb") as x, open(b, "rb") as y: return x.read() == y.read()
    except OSError: return False


def instalar():
    r = subprocess.run([sys.executable, "-B", "-c", "from blaztlib import cli, panel, terminal, guardian"], cwd=LIB, capture_output=True, text=True)
    if r.returncode: print(L("No instalo nada: lo nuevo no arranca, y así lo que tienes en marcha sigue igual.\n", "Installing nothing: the new version does not start, and this way what you have running stays as it is.\n") + r.stderr.strip()[-700:]); return 1
    if tmux_version() < (3, 6): print(L(f"Falta tmux, o es muy antiguo, en {w.nativa(MSYS)}", f"tmux is missing or too old in {w.nativa(MSYS)}")); return 1
    nuevo = not all(igual(f"{LIB}/blaztlib/{n}.py", f"{DEST}/blaztlib/{n}.py") for n in ("guardian", "clasifica", "windows", "base"))
    if os.path.realpath(LIB) != os.path.realpath(DEST):
        os.makedirs(DEST, exist_ok=True); shutil.copy2(f"{LIB}/blazt", f"{DEST}/blazt.n"); os.replace(f"{DEST}/blazt.n", f"{DEST}/blazt")          # de uno en uno y de golpe: puede haber algo usándolos
        for n in ("blaztlib", "integra"):
            for x in (".n", ".v"): shutil.rmtree(f"{DEST}/{n}{x}", ignore_errors=True)
            shutil.copytree(f"{LIB}/{n}", f"{DEST}/{n}.n", ignore=shutil.ignore_patterns("__pycache__"))
            if os.path.exists(f"{DEST}/{n}"): os.rename(f"{DEST}/{n}", f"{DEST}/{n}.v")
            os.rename(f"{DEST}/{n}.n", f"{DEST}/{n}"); shutil.rmtree(f"{DEST}/{n}.v", ignore_errors=True)
    if not os.path.exists(CONF): escribe(CONF, lee(f"{DEST}/integra/{L('blazt.conf', 'blazt.en.conf')}"), 0o644)
    if not os.path.exists(VENTANA): escribe(VENTANA, lee(f"{DEST}/integra/ventana.conf"), 0o644)
    if not os.path.exists(IDIOMA): escribe(IDIOMA, L("es", "en") + "\n")
    print(L("Programas en", "Programs in"), w.nativa(DEST))
    for n, t in LANZA.items():
        if os.path.exists(f"{BIN}/{n}") and MARCA not in lee(f"{BIN}/{n}"): print(L(f"Ya tienes otro programa en {w.nativa(BIN)}\\{n}: no lo toco.", f"You already have another program in {w.nativa(BIN)}\\{n}: I leave it alone.")); continue
        os.makedirs(BIN, exist_ok=True)
        with open(f"{BIN}/{n}", "w", encoding="utf-8", newline="") as f: f.write(t)
    ok, t = acceso(); print(L("Acceso directo:", "Shortcut:") if ok else L("No he podido poner el acceso directo:", "I could not create the shortcut:"), t)
    g = guardian()
    if g and nuevo:                                                        # al cambiarlo se suelta de golpe todo lo que espera: si hay algo, ya lo hará el panel
        if any(t["est"] in ("cola", "pausa") for t in g["trabajos"]): escribe(RELEVO, ""); print(L("El guardián nuevo entrará solo en cuanto no haya nada en cola ni en pausa.", "The new guardian will step in by itself as soon as nothing is queued or paused."))
        else: releva_guardian(f"{DEST}/blazt")                              # el instalado: la carpeta desde la que se instala puede desaparecer
    subprocess.run([f"{DEST}/blazt", "_recarga"])
    if not g: print(L("El guardián se pone en marcha al abrir blazt.", "The guardian starts when you open blazt."))
    return 0 if ok else 1


def desinstalar():
    c, t = _ps(_enlace() + f"if ((Test-Path $f) -and $w.CreateShortcut($f).Arguments -like {_q('*' + DEST + '/blazt*')}) {{ Remove-Item $f }}")
    if c: print(L("No he podido quitar el acceso directo:", "I could not remove the shortcut:"), t)
    for n in LANZA:
        if MARCA in lee(f"{BIN}/{n}"): os.remove(f"{BIN}/{n}")
    pide("SAL")
    if os.path.exists(f"{ESTADO}/telegram"): os.remove(f"{ESTADO}/telegram")            # sin el botón, que nadie siga haciéndole caso
    shutil.rmtree(DEST, ignore_errors=True)
    print(L(f"Quitado. Se conservan tu lista de chats en {w.nativa(ESTADO)} y los ajustes en {w.nativa(CONF)}.", f"Removed. Your chat list stays in {w.nativa(ESTADO)} and the settings in {w.nativa(CONF)}."))
    print(L(f"Los chats que tengas abiertos siguen en marcha. Cuando los cierres, puedes borrar {w.nativa(SITIO)}: ahí quedan las herramientas (unos 400 MB).", f"The chats you have open keep running. Once you close them you can delete {w.nativa(SITIO)}: the tools stay there (about 400 MB).")); return 0


def comprobar():
    from . import chats as ch
    mal = 0
    def di(ok, que, si_no=""):
        nonlocal mal; mal += not ok; print((L("  bien  ", "  ok    ") if ok else L("  MAL   ", "  BAD   ")) + que + ("" if ok or not si_no else f": {si_no}"))
    di(tmux_version() >= (3, 6), L("la terminal (tmux) funciona", "the terminal (tmux) works"), w.nativa(MSYS))
    di(bool(ch.programa("claude")), L("encuentro Claude Code", "Claude Code found"), L("instálalo o añádelo al PATH", "install it or add it to the PATH"))
    di(bool(guardian()), L("el guardián está en marcha", "the guardian is running"), L("se pone en marcha al abrir blazt; si falla, el motivo queda en ", "it starts when you open blazt; if it fails, the reason is in ") + w.nativa(f"{ESTADO}/guardian.log"))
    di(all(MARCA in lee(f"{BIN}/{n}") for n in LANZA), L("la orden «blazt» está puesta", "the “blazt” command is in place"), L("blazt instalar", "blazt install"))
    di(_ps(_enlace() + "if (!(Test-Path $f)) { exit 1 }")[0] == 0, L("el acceso directo está en el escritorio", "the shortcut is on the desktop"), L("blazt instalar", "blazt install"))
    return 1 if mal else 0
