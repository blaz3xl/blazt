"""Lo que en Linux dan /proc, los cgroups y el escritorio, pedido a Windows. Solo llama a bibliotecas del sistema: no hay nada compilado, así que
el Control inteligente de aplicaciones no tiene nada que bloquear. Aquí los procesos son siempre los de Windows, no los de MSYS2."""
import ctypes, os, re, struct, subprocess, time
from ctypes import byref, c_uint16 as u16, c_uint32 as u32, c_uint64 as u64, c_void_p as ptr

_k, _nt, _sh, _us = (ctypes.CDLL(x + ".dll") for x in ("kernel32", "ntdll", "shell32", "user32"))
for _f in ("OpenProcess", "CreateJobObjectW", "CreateIoCompletionPort", "GetCurrentProcess", "LocalFree"): getattr(_k, _f).restype = ptr
_sh.CommandLineToArgvW.restype = ctypes.POINTER(ptr)


def ancho(s): return ctypes.create_string_buffer(s.encode("utf-16-le") + b"\0\0")                       # wchar_t es de 4 bytes en MSYS2: las cadenas van a mano
def estrecho(b): return b.decode("utf-16-le", "replace")
def cierra(h): _k.CloseHandle(ptr(h))


# ---------- rutas ----------
def posix(r):
    """C:\\Users\\ana → /c/Users/ana"""
    r = r.replace("\\\\?\\", "", 1) if r.startswith("\\\\?\\") else r
    if m := re.match(r"([A-Za-z]):(?=[\\/]|$)", r): r = f"/{m[1].lower()}" + r[2:]
    r = r.replace("\\", "/"); return r.rstrip("/") if len(r) > 1 and not re.fullmatch(r"/[a-z]/", r) else r


def nativa(r):
    """/c/Users/ana → C:\\Users\\ana"""
    if m := re.match(r"/([a-zA-Z])(?=/|$)", r): return f"{m[1].upper()}:" + (r[2:] or "/").replace("/", "\\")
    if r.startswith("/") and not r.startswith("//"): return subprocess.run(["/usr/bin/cygpath", "-w", r], capture_output=True, text=True).stdout.strip()
    return r.replace("/", "\\")


# ---------- procesos ----------
_tam = 1 << 20
def procesos():
    """{pid: (padre, nombre sin .exe, cuándo nació, MB que solo se recuperan cerrándolo)}. Una sola llamada al sistema: unos 3 ms."""
    global _tam
    while True:
        b, n = ctypes.create_string_buffer(_tam), u32()
        e = _nt.NtQuerySystemInformation(u32(5), b, u32(_tam), byref(n)) & 0xffffffff
        if e != 0xc0000004: break                                                       # STATUS_INFO_LENGTH_MISMATCH
        _tam = n.value + (1 << 18)
    if e: return {}
    m, base, r, i = memoryview(b), ctypes.addressof(b), {}, 0
    while True:
        sig, = struct.unpack_from("<I", m, i); nace, = struct.unpack_from("<q", m, i + 0x20); largo, = struct.unpack_from("<H", m, i + 0x38)
        nom, = struct.unpack_from("<Q", m, i + 0x40); pid, padre = struct.unpack_from("<QQ", m, i + 0x50); priv, = struct.unpack_from("<Q", m, i + 0xc8)
        s = estrecho(bytes(m[nom - base:nom - base + largo])) if nom else ""
        r[pid] = (padre, s[:-4] if s.lower().endswith(".exe") else s, str(nace), priv >> 20)
        if not sig: break
        i += sig
    for pid, (padre, nom, nace, mb) in r.items():                                       # el padre murió y otro ha heredado su número
        if padre in r and int(r[padre][2]) > int(nace): r[pid] = (0, nom, nace, mb)
    return r


def arbol(raices, ps, corta=()):
    """Los procesos que cuelgan de esas raíces, ellas incluidas. No se entra en los de «corta»."""
    hijos, r, baja = {}, [], list(raices)
    for pid, p in ps.items(): hijos.setdefault(p[0], []).append(pid)
    while baja:
        pid = baja.pop()
        if pid in ps and pid not in r and pid not in corta: r.append(pid); baja += hijos.get(pid, [])
    return r


def _lee(h, d, n):
    b = ctypes.create_string_buffer(n); return b.raw if d and n and _k.ReadProcessMemory(ptr(h), ptr(d), b, ctypes.c_size_t(n), None) else b""


def ficha(pid, entorno=False):
    """Con qué se abrió un proceso: {"linea", "cwd", "err", "env"}. Vacío si no deja mirarlo o ya no existe."""
    h = _k.OpenProcess(u32(0x0410), 0, u32(pid))
    if not h: return {}
    try:
        b, n = ctypes.create_string_buffer(48), u32()
        if _nt.NtQueryInformationProcess(ptr(h), 0, b, u32(48), byref(n)): return {}
        p = _lee(h, struct.unpack_from("<Q", b, 8)[0] + 0x20, 8); p = p and _lee(h, struct.unpack("<Q", p)[0], 0x400)
        if not p: return {}
        def cad(o): n, _, d = struct.unpack_from("<HH4xQ", p, o); return estrecho(_lee(h, d, n))
        r = dict(linea=cad(0x70), cwd=cad(0x38), err=struct.unpack_from("<Q", p, 0x30)[0], env={})
        if entorno:
            d, n = struct.unpack_from("<Q", p, 0x80)[0], struct.unpack_from("<Q", p, 0x3f0)[0]
            r["env"] = dict(x.split("=", 1) for x in estrecho(_lee(h, d, min(n, 1 << 20))).split("\0") if "=" in x[1:])
        return r
    finally: cierra(h)


def parte(linea):
    """La línea de órdenes, en palabras, como la entiende Windows."""
    if not linea.strip(): return []
    n = ctypes.c_int32(); v = _sh.CommandLineToArgvW(ancho(linea), byref(n)); r = []
    for i in range(n.value if v else 0):
        d, s = v[i], b""
        while (x := ctypes.string_at(d + len(s), 2)) != b"\0\0": s += x
        r.append(estrecho(s))
    if v: _k.LocalFree(ctypes.cast(v, ptr))
    return r


def vive(pid): return pid in procesos()


def mata(pid, cod=1):
    h = _k.OpenProcess(u32(1), 0, u32(pid))
    if h: _k.TerminateProcess(ptr(h), u32(cod)); cierra(h)
    return bool(h)


def de_msys(pid):
    """El número de Windows de un proceso de MSYS2 (los que da tmux)."""
    try:
        with open(f"/proc/{pid}/winpid") as f: return int(f.read())
    except (OSError, ValueError): return 0


# ---------- grupos (Job Objects): lo que en Linux son los cgroups ----------
class Grupo:
    """Una orden con todo lo que lance, para medirla, congelarla o pararla entera. Lo hace cumplir Windows."""
    def __init__(self):
        self.h, self.tope, self.puerto = _k.CreateJobObjectW(None, None), 0, _k.CreateIoCompletionPort(ptr(-1), None, None, u32(1))
        b = struct.pack("<QQ", 1, self.puerto or 0); _k.SetInformationJobObject(ptr(self.h), 7, b, u32(16))           # avisa cuando se topa con el límite

    def mete(self, pid):
        h = _k.OpenProcess(u32(0x0101), 0, u32(pid))
        if not h: return False
        ok = _k.AssignProcessToJobObject(ptr(self.h), ptr(h)); cierra(h); return bool(ok)

    def pids(self):
        b = ctypes.create_string_buffer(8 + 8 * 2048)
        if not _k.QueryInformationJobObject(ptr(self.h), 3, b, u32(len(b)), None): return []
        return list(struct.unpack_from(f"<{struct.unpack_from('<I', b, 4)[0]}Q", b, 8))

    def cpu(self):
        """Segundos de procesador que lleva gastados."""
        b = ctypes.create_string_buffer(48); return sum(struct.unpack_from("<qq", b, 0)) / 1e7 if _k.QueryInformationJobObject(ptr(self.h), 1, b, u32(48), None) else 0

    def limita(self, mb):
        """Entre todos no podrán pedir más memoria que esa; con 0, sin límite."""
        b = bytearray(144); struct.pack_into("<I", b, 16, 0x200 if mb else 0); struct.pack_into("<Q", b, 120, mb << 20)
        if _k.SetInformationJobObject(ptr(self.h), 9, bytes(b), u32(144)): self.tope = mb

    def topado(self):
        """Si alguno ha pedido más de lo que le tocaba desde la última vez que se miró."""
        r, n, c, o = False, u32(), u64(), ptr()
        while self.puerto and _k.GetQueuedCompletionStatus(ptr(self.puerto), byref(n), byref(c), byref(o), u32(0)): r |= n.value in (9, 10)
        return r

    def mata(self, cod=137): return bool(_k.TerminateJobObject(ptr(self.h), u32(cod)))

    def suelta(self):
        for h in (self.h, self.puerto):
            if h: cierra(h)
        self.h = self.puerto = None


def congela(pids, si=True):
    """Para en seco (o suelta) esos procesos. Devuelve los que lo han hecho."""
    r = []
    for pid in pids:
        h = _k.OpenProcess(u32(0x0800), 0, u32(pid))
        if not h: continue
        if not (_nt.NtSuspendProcess if si else _nt.NtResumeProcess)(ptr(h)): r.append(pid)
        cierra(h)
    return r


class Voz:
    """Escribe donde esa orden escribe sus errores: así el agente lee el aviso junto a lo que ha salido de la orden."""
    def __init__(self, pid, err):
        self.h = None; p = _k.OpenProcess(u32(0x40), 0, u32(pid)); h = ptr()
        if p and err and _k.DuplicateHandle(ptr(p), ptr(err), ptr(-1), byref(h), u32(0), 0, u32(2)): self.h = h.value
        if p: cierra(p)
        if self.h and _k.GetFileType(ptr(self.h)) not in (1, 3): self.calla()                                          # ni archivo ni tubería: no hay nadie leyendo

    def di(self, txt):
        if not self.h: return False
        b, n = txt.encode(), u32(); return bool(_k.WriteFile(ptr(self.h), b, u32(len(b)), byref(n), None))

    def calla(self):
        if self.h: cierra(self.h); self.h = None


# ---------- la máquina ----------
def memoria():
    """(total, libre, intercambio total, intercambio libre) en MB. Si Windows está a punto de no poder prometer más memoria, eso es lo que manda."""
    b = ctypes.create_string_buffer(64); struct.pack_into("<I", b, 0, 64); _k.GlobalMemoryStatusEx(b); t, l, ct, cl = (x >> 20 for x in struct.unpack_from("<4Q", b, 8))
    return t, min(l, cl) if cl < 1600 else l, max(0, ct - t), max(0, min(ct - t, cl))


def nucleos():
    """Los hilos del procesador, cada uno con el núcleo al que pertenece."""
    n = u32(); _k.GetLogicalProcessorInformationEx(0, None, byref(n)); b = ctypes.create_string_buffer(n.value or 8); r, i, k = {}, 0, 0
    if not _k.GetLogicalProcessorInformationEx(0, b, byref(n)): return r
    while i < n.value:
        tam, = struct.unpack_from("<I", b, i + 4); mascara, grupo = struct.unpack_from("<QH", b, i + 32); r |= {grupo * 64 + x: k for x in range(64) if mascara >> x & 1}; i += tam; k += 1
    return r


def encendido():
    """Cuándo arrancó el ordenador, en segundos desde 1970."""
    _k.GetTickCount64.restype = u64; return time.time() - _k.GetTickCount64() / 1000


def sesion():
    """(identificador, cuándo empezó) de esta sesión de Windows. Vale más que el arranque: con el inicio rápido, apagar no reinicia el sistema."""
    n = u32(); _k.ProcessIdToSessionId(u32(_k.GetCurrentProcessId()), byref(n)); b = ctypes.create_string_buffer(_tam * 2); i = 0
    if not _nt.NtQuerySystemInformation(u32(5), b, u32(len(b)), byref(u32())):
        while True:
            sig, = struct.unpack_from("<I", b, i); largo, = struct.unpack_from("<H", b, i + 0x38); nom, = struct.unpack_from("<Q", b, i + 0x40)
            if struct.unpack_from("<I", b, i + 0x64)[0] == n.value and nom and estrecho(ctypes.string_at(nom, largo)).lower() == "winlogon.exe": t, = struct.unpack_from("<q", b, i + 0x20); return str(t), nacido(t)
            if not sig: break
            i += sig
    return str(int(encendido()) // 60), encendido()


def nacido(t): return int(t) / 1e7 - 11644473600                                          # de la hora de Windows a la de siempre


# ---------- entorno y escritorio ----------
def entorno():
    """Las variables con las que nace cualquier programa abierto desde el escritorio, sin nada de MSYS2: un chat no tiene que notar dónde corre."""
    ue, ad, t, d = ctypes.CDLL("userenv.dll"), ctypes.CDLL("advapi32.dll"), ptr(), ptr(); _r = {}
    if not ad.OpenProcessToken(ptr(-1), u32(0x000a), byref(t)): return _r
    if ue.CreateEnvironmentBlock(byref(d), t, 0):
        i = d.value
        while True:
            s = b""
            while (x := ctypes.string_at(i + len(s), 2)) != b"\0\0": s += x
            if not s: break
            k, ig, v = estrecho(s).partition("="); i += len(s) + 2
            if k: _r[k] = v
        ue.DestroyEnvironmentBlock(d)
    cierra(t.value); return _r


def ejecuta(args, **mas):
    """Se convierte en ese programa, con el entorno limpio y los argumentos tal cual. Que MSYS2 no los toque se le dice a este proceso, no al programa:
    si lo heredara, cambiaría cómo se comporta el Bash de los agentes."""
    os.environ.update(MSYS2_ARG_CONV_EXCL="*", MSYS2_ENV_CONV_EXCL="*")
    if os.environ.get("BLAZT_CASA"): e = {k: v for k, v in os.environ.items() if k[:6] != "MSYS2_"}
    else: e = entorno(); e["PATH"] = ":".join(posix(x) for x in (e.pop("Path", "") or e.pop("PATH", "")).split(";") if x)       # la única que MSYS2 sí devuelve siempre a su forma
    e.update(TERM="xterm-256color", COLORTERM="truecolor", MSYSTEM="MINGW64", **mas)        # MSYSTEM: con otro valor, el bash de Git no encontraría git
    os.execvpe(args[0], args, e)


def aparte(args, espera=False):
    """Lanza otro Python con esos argumentos sin que herede nada de este. Con Popen, si a blazt lo llama Git Bash (o un agente), quien lo llamó no
    recupera el control hasta que acabe también lo que se deja en marcha. Con «espera», devuelve su código de salida."""
    b = ctypes.create_string_buffer(4096); _k.GetModuleFileNameW(None, b, u32(2048)); exe = estrecho(b.raw).split("\0")[0]; aqui = exe.rpartition("\\")[0]
    v = {k.upper(): (k, x) for k, x in entorno().items()} | {k.upper(): (k, x) for k, x in os.environ.items() if k.upper() not in ("PATH", "HOME", "TMP", "TEMP")}
    ruta = [aqui if x in ("/usr/bin", "/bin") else nativa(x) for x in os.environ.get("PATH", "").split(":") if re.match(r"/([a-zA-Z](/|$)|(usr/)?bin$)", x)]
    v["PATH"] = "PATH", ";".join(dict.fromkeys(ruta if aqui in ruta else [aqui, *ruta]))                    # en su orden: manda el que esté antes
    bloque = b"".join(f"{k}={x}\0".encode("utf-16-le") for _, (k, x) in sorted(v.items())) + b"\0\0"; si, pi = bytearray(104), ctypes.create_string_buffer(24); struct.pack_into("<I", si, 0, 104)
    if not _k.CreateProcessW(ancho(exe), ancho(subprocess.list2cmdline([exe, *map(str, args)])), None, None, 0, u32(0x08000400), bloque, ancho(aqui), bytes(si), pi): raise OSError(f"CreateProcess: {_k.GetLastError()}")
    h, hilo = struct.unpack_from("<QQ", pi, 0); cierra(hilo); n = u32()
    if espera: _k.WaitForSingleObject(ptr(h), u32(30000)); _k.GetExitCodeProcess(ptr(h), byref(n))
    cierra(h); return n.value


def powershell():
    v = [f"{posix(d)}/pwsh.exe" for d in entorno().get("Path", "").split(";") if d]; return next((x for x in v if os.path.isfile(x)), "/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")


def abre(que):
    """Lo abre con el programa que tenga asignado, sin pasar por ninguna consola."""
    return _sh.ShellExecuteW(None, ancho("open"), ancho(que), None, None, 1) > 32


def idioma(): return "es" if ctypes.CDLL("kernel32.dll").GetUserDefaultUILanguage() & 0x3ff in (0x0a, 0x03, 0x56, 0x2d) else "en"      # también si Windows está en catalán, gallego o vasco


def hay_imagen(): return any(_us.IsClipboardFormatAvailable(u32(f)) for f in (2, 8, 17))
