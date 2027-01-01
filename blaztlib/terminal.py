"""Arranca tmux con el panel a la izquierda y un hueco a la derecha donde se ve el chat elegido."""
import os, re, shlex, shutil, subprocess, sys
from . import directo, windows as w
from .base import BLAZT, CASA, ESTADO, L, RUN, TMUX, arranca_guardian, escribe, guardian, lee, tmux_base, tmux_version

ANCHO = 36              # columnas del panel
ESTRECHO = 92           # con menos columnas, lista y chat se turnan a pantalla completa
MENU = []               # más opciones para el botón secundario: (texto, tecla del panel)


def tmux(*a, ok=True, entra=b""):
    try: cod, sale, mal = directo.tmux(TMUX, a, entra)
    except OSError: r = subprocess.run([*tmux_base(), *map(str, a)], input=entra, capture_output=True); cod, sale, mal = r.returncode, r.stdout.decode(errors="replace"), r.stderr.decode(errors="replace")
    if os.environ.get("BLAZT_DEPURA"):
        with open(f"{ESTADO}/tmux.log", "a") as f: print(*a[:12], "→", cod, mal.strip() or sale.strip()[:300].replace("\n", " / "), file=f)
    if ok and cod: raise RuntimeError(mal.strip() or f"tmux {a[0]}: {cod}")
    return sale


def menu_chat():
    """Botón secundario sobre un chat. Lo que toca a los chats se lo pide al panel (C-b y una letra; «v» es «el que está a la vista»)."""
    b, panel = shlex.quote(BLAZT), lambda k: "send-keys -t %0 C-b v C-b " + k
    ops = [(L("Pegar", "Paste"), "p", f"run-shell -b \"{b} _pega '#{{pane_id}}'\""), (L("#{?#{m/r:^https?://,#{@enlace}},Abrir enlace,}", "#{?#{m/r:^https?://,#{@enlace}},Open link,}"), "e", f'run-shell -b "{b} _enlace"'), None,
           (L("#{?#{==:#{@chat},cortado},Que siga,}", "#{?#{==:#{@chat},cortado},Carry on,}"), "c", panel("c")), (L("#{?#{@chat},«Continue» a una hora…,}", "#{?#{@chat},“Continue” at a set time…,}"), "r", panel("r")), (L("#{?#{@chat},Dormir y liberar su memoria,}", "#{?#{@chat},Sleep and free its memory,}"), "d", panel("d")), (L("#{?#{@inicio},#{?#{@chat},Cerrar,},Cerrar}", "#{?#{@inicio},#{?#{@chat},Close,},Close}"), "x", panel("x")), None,
           *[(t, k, panel(k)) for t, k in MENU], (L("Chat nuevo…", "New chat…"), "n", panel("n")), (L("Conversaciones anteriores…", "Earlier conversations…"), "h", panel("h"))]
    items = " ".join("''" if not o else " ".join(shlex.quote(x) for x in o) for o in ops)
    # Al lado del puntero, nunca debajo: tmux toma por elegida la opción sobre la que se suelta el botón.
    x = "'#{?#{e|>:#{e|+:#{popup_mouse_x},#{popup_width}},#{e|-:#{client_width},2}},#{e|-:#{popup_mouse_x},#{popup_width}},#{e|+:#{popup_mouse_x},1}}'"
    return "".join(f"bind {t} MouseDown3Pane if -F -t = '#{{==:#{{pane_id}},%0}}' {{ send-keys -M }} {{ select-pane -t = ; set -gF @enlace '#{{mouse_hyperlink}}' ; display-menu -O -t = -x {x} -y M {items} }}\n" for t in ("-n", "-T copy-mode"))


def raton():
    """El panel no se queda con el teclado al pulsarlo: si no, lo que se teclea después para el chat serían órdenes."""
    r = "bind -n MouseDown1Pane if -F -t = '#{==:#{pane_id},%0}' { send-keys -M } { select-pane -t = ; send-keys -M }\n"
    for t, que in (("Double", "word"), ("Triple", "line")):
        r += f"bind -n {t}Click1Pane if -F -t = '#{{!=:#{{pane_id}},%0}}' {{ select-pane -t = ; if -F '#{{||:#{{pane_in_mode}},#{{mouse_any_flag}}}}' {{ send-keys -M }} {{ copy-mode -H ; send-keys -X select-{que} ; run-shell -d 0.3 ; send-keys -X copy-pipe-and-cancel }} }}\n"
    return r


def conf():
    copia = shlex.quote(shlex.quote(BLAZT) + " _copia")
    return f"""# Lo genera blazt en cada arranque y al actualizarse: tiene que poder cargarse dos veces.
set -g prefix None
set -g prefix2 None
unbind -aq
set -g status off
set -g mouse on
set -g default-terminal tmux-256color
set -g default-shell /usr/bin/bash
set -as terminal-features ',xterm*:RGB:clipboard:extkeys:focus:hyperlinks:sync:usstyle'
set -s escape-time 10
set -s extended-keys on
set -s set-clipboard on
set -s copy-command {copia}
set -g focus-events on
set -g allow-passthrough on
set -g history-limit 8000
set -g remain-on-exit on
set -g remain-on-exit-format ''
set -g window-size latest
set -g set-titles on
set -g set-titles-string blazt
set -g menu-border-lines padded
set -g mode-keys emacs
unbind -nq M-MouseDown3Pane
bind -n F12 select-pane -Z -t :.+
bind -n C-z if -F '#{{@clave}}' 'display-message "{L('Ctrl+Z no se usa aquí: dejaría el chat parado. Para dejarlo aparte, elige otro en la lista.', 'Ctrl+Z is off here: it would freeze the chat. To leave it aside, pick another one in the list.')}"' 'send-keys C-z'
# Con el historial subido, escribir vuelve al final y la tecla llega al chat.
unbind -aq -T copy-mode
bind -T copy-mode Any send-keys -X cancel \\; send-keys
bind -T copy-mode Escape send-keys -X cancel
bind -T copy-mode Up send-keys -X scroll-up
bind -T copy-mode Down send-keys -X scroll-down-and-cancel
bind -T copy-mode PPage send-keys -X page-up
bind -T copy-mode NPage send-keys -X page-down-and-cancel
bind -T copy-mode WheelUpPane select-pane \\; send-keys -X -N 4 scroll-up
bind -T copy-mode WheelDownPane select-pane \\; send-keys -X -N 4 scroll-down-and-cancel
bind -T copy-mode MouseDown1Pane select-pane
bind -T copy-mode MouseDrag1Pane select-pane \\; send-keys -X begin-selection
bind -T copy-mode MouseDragEnd1Pane send-keys -X copy-pipe-and-cancel
bind -T copy-mode DoubleClick1Pane select-pane \\; send-keys -X select-word \\; run-shell -d 0.3 \\; send-keys -X copy-pipe-and-cancel
bind -T copy-mode TripleClick1Pane select-pane \\; send-keys -X select-line \\; run-shell -d 0.3 \\; send-keys -X copy-pipe-and-cancel
set-hook -g pane-died 'if -F "#{{==:#{{hook_pane}},%0}}" "respawn-pane -t %0" "send-keys -t %0 C-a"'
set-hook -g client-attached 'send-keys -t %0 C-a'
""" + "".join(f"set-hook -g client-{x}-theme 'send-keys -t %0 C-a'\n" for x in ("dark", "light") if tmux_version() >= (3, 6)) + menu_chat() + raton() + "".join(f"bind -n M-{i} send-keys -t %0 C-b {i}\n" for i in range(1, 10))


def viva():
    try: return directo.tmux(TMUX, ["has-session", "-t", "=blazt"])[0] == 0
    except (OSError, directo.Dado): return False


def arranca(cols=0, filas=0):
    """Pone en marcha tmux, desde un proceso suelto: ver windows.aparte."""
    t = shutil.get_terminal_size((140, 40)); err = f"{RUN}/tmux.err"; escribe(err, "")
    if w.aparte([BLAZT, "_arranca", cols or t.columns, filas or t.lines], True) and not viva(): sys.exit(L("blazt: no he podido abrir la terminal: ", "blazt: I could not open the terminal: ") + lee(err).strip())


def servidor(cols, filas):
    cols, filas = int(cols), int(filas); sys.stderr = open(f"{RUN}/tmux.err", "w", buffering=1)          # aquí no hay pantalla: lo que falle, que lo cuente quien espera
    ruta = f"{RUN}/tmux.conf"; escribe(ruta, conf())
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "TMUX", "TMUX_PANE", "BLAZT_JOB", "BASH_ENV") and not k.startswith(("CLAUDE_CODE_", "CODEX_"))}
    cmd = [*tmux_base(), "-f", ruta, "new-session", "-d", "-s", "blazt", "-n", "main", "-x", str(cols), "-y", str(filas), "-c", CASA, shlex.join([BLAZT, "_panel"]),
           ";", "split-window", "-h", "-l", str(max(20, cols - ANCHO - 1)), "-c", CASA, shlex.join([BLAZT, "_inicio"]), ";", "set-option", "-p", "@inicio", "1"]
    # Su salida va a un archivo: con una tubería, el servidor la dejaría abierta y esto no acabaría nunca.
    return subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=sys.stderr, start_new_session=True).returncode


def recarga():
    """Aplica la versión recién instalada a la terminal que ya está abierta. Solo se reinicia el panel: los chats ni se enteran."""
    if BLAZT not in tmux("display-message", "-p", "-t", "%0", "#{pane_start_command}", ok=False): return 0          # no hay ninguna, o es de otra instalación
    ruta = f"{RUN}/tmux.conf"; escribe(ruta, conf()); tmux("source-file", ruta); tmux("respawn-pane", "-k", "-t", "%0")
    print(L("La terminal abierta ya usa la versión nueva.", "The open terminal already uses the new version.")); return 0


def abre():
    if os.environ.get("TMUX", "").split(",")[0].endswith("/" + TMUX): print(L("Ya estás dentro de blazt. F12 cambia entre la lista y el chat.", "You are already inside blazt. F12 switches between the list and the chat.")); return 0
    if not sys.stdout.isatty(): print(L("blazt se abre desde una terminal. Para ver el estado aquí: blazt estado", "blazt opens from a terminal. To see the state here: blazt status")); return 2
    if tmux_version() < (1, 0): print(L("Falta tmux en %LOCALAPPDATA%\\blazt\\msys64.", "tmux is missing in %LOCALAPPDATA%\\blazt\\msys64.")); return 1
    if not guardian() and not os.environ.get("BLAZT_CASA"): arranca_guardian()
    if not viva(): arranca()
    b = tmux_base(); os.execvp(b[0], [*b, "attach-session", "-t", "=blazt"])


def inicio():
    print(L("\x1b[2J\x1b[H\n  \x1b[1mblazt\x1b[0m\n\n  Tus chats están a la izquierda: púlsalos con el ratón, o F12 y su número.\n"
          "  Con el botón secundario salen las opciones de cada uno.\n"
          "  \x1b[1mn\x1b[0m abre uno nuevo, \x1b[1mh\x1b[0m busca conversaciones anteriores y \x1b[1m?\x1b[0m enseña la ayuda.\n"
          "  Si cierras esta ventana no se para nada: escribe «blazt» y sigue todo donde estaba.\n\n  \x1b[2mEsto de aquí es una terminal normal.\x1b[0m\n", "\x1b[2J\x1b[H\n  \x1b[1mblazt\x1b[0m\n\n  Your chats are on the left: click them, or press F12 and their number.\n  Right-click shows the options for each one.\n  \x1b[1mn\x1b[0m opens a new one, \x1b[1mh\x1b[0m finds earlier conversations and \x1b[1m?\x1b[0m shows the help.\n  Closing this window stops nothing: type “blazt” and everything goes on where it was.\n\n  \x1b[2mThis here is a normal terminal.\x1b[0m\n"), flush=True)
    if os.environ.get("BLAZT_CASA"): os.execvp("bash", ["bash"])
    w.ejecuta([w.powershell(), "-NoLogo"])


PORTAPAPELES = os.environ.get("BLAZT_PORTAPAPELES") or "/dev/clipboard"             # el de Windows, visto desde MSYS2
def copia():
    """Lleva al portapapeles lo que se selecciona con el ratón."""
    if txt := sys.stdin.buffer.read():
        with open(PORTAPAPELES, "wb") as f: f.write(txt.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    return 0


def pega(pane):
    """Escribe en un chat lo que hay en el portapapeles. Si es una imagen, le deja al agente que la coja él: en Windows, con Alt+V."""
    try:
        with open(PORTAPAPELES, "rb") as f: txt = f.read().replace(b"\r\n", b"\n").rstrip(b"\0")
    except OSError: txt = b""
    if txt: tmux("load-buffer", "-b", "blazt", "-", entra=txt); tmux("paste-buffer", "-p", "-d", "-b", "blazt", "-t", pane)
    elif w.hay_imagen(): tmux("send-keys", "-t", pane, "M-v")
    return 0


def escrito(pantalla):
    """Lo tecleado en el chat y sin enviar, o None si no se ve dónde escribir. No cuenta la sugerencia que Claude pinta atenuada."""
    l = next((l for l in reversed(pantalla.splitlines()) if re.match(r"(\x1b\[[\d;:]*m|\s){0,6}❯", l)), None)
    if l is None: return None
    r, tenue = "", False
    for cod, txt in re.findall(r"\x1b\[([\d;:]*)m|([^\x1b])", l.partition("❯")[2]):
        if txt: r += "" if tenue else txt
        else: v = re.sub(r"[345]8[;:](5[;:]\d+|2[;:]\d+[;:]\d+[;:]\d+)", "", cod).split(";"); tenue = bool({"2", "7"} & set(v)) or tenue and not {"", "0", "22", "27"} & set(v)
    return r.strip()


def huecos():
    """{proceso: (hueco de la terminal, si tiene el historial subido)}"""
    return {w.de_msys(p): (i, m == "1") for i, p, m in (l.split() for l in tmux("list-panes", "-s", "-t", "=blazt", "-F", "#{pane_id} #{pane_pid} #{pane_in_mode}", ok=False).splitlines())}


def ventana_de_carpetas():
    """La orden que enseña la ventana de Windows de elegir carpeta."""
    if p := os.environ.get("BLAZT_CARPETA"): return [p]                            # en las pruebas, una de mentira
    t = L("¿En qué carpeta?", "Which folder?")
    g = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms; $f=New-Object Windows.Forms.Form -Property @{TopMost=$true;ShowInTaskbar=$false;Opacity=0}; $f.Show(); $f.Activate(); "
         f"$d=New-Object Windows.Forms.FolderBrowserDialog -Property @{{Description='{t}';SelectedPath=$env:USERPROFILE}}; if($d.ShowDialog($f) -eq 'OK'){{[Console]::Out.Write($d.SelectedPath)}}")
    return ["/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-STA", "-WindowStyle", "Hidden", "-Command", g]


def examina(): v = ventana_de_carpetas(); os.execv(v[0], v)


def enlace():
    """Abre la dirección que se ha pulsado. La escribe un agente: solo se admiten páginas web, y nunca pasa por una shell."""
    u = tmux("show-options", "-gqv", "@enlace").strip()
    if re.match(r"https?://", u): w.abre(u)
    return 0
