"""Chats de Claude Code, Codex y OpenCode: cuáles hay abiertos, cuáles quedaron a medias y cómo retomarlos."""
import datetime, fcntl, glob, hashlib, json, mmap, os, re, shutil, sqlite3, time, uuid
from .base import CASA, ESTADO, L, escribe, lee, lee_json

NOMBRE = {"claude": "Claude", "codex": "Codex", "opencode": "OpenCode"}
LISTA = f"{ESTADO}/chats.json"
SIGUE = (L("El ordenador se reinició o cerré esta conversación a medias. Comprueba en qué punto se quedó el trabajo "
         "(archivos, git, procesos en marcha) y continúa desde ahí.", "The computer restarted or I closed this conversation halfway. Check where the work was left (files, git, running processes) and carry on from there."))
# Opciones con las que se abrió el chat y que conviene mantener al retomarlo (con valor = True).
OPC = {"claude": {"--dangerously-skip-permissions": 0, "--allow-dangerously-skip-permissions": 0, "--chrome": 0, "--permission-mode": 1, "--model": 1, "--effort": 1, "--add-dir": 1},
       "codex": {"--dangerously-bypass-approvals-and-sandbox": 0, "--yolo": 0, "--search": 0, "-m": 1, "--model": 1, "-p": 1, "--profile": 1},
       "opencode": {"--auto": 0}}
# Otros proveedores para Claude Code: el nombre con el que los abres («claude nombre», una función de tu .bashrc) y parte de su dirección.
PERFILES = [l.split()[:2] for l in lee(f"{CASA}/.config/blazt/perfiles").splitlines() if len(l.split()) > 1 and l[0] != "#"]


def arranque(): return lee("/proc/sys/kernel/random/boot_id").strip()
def clave(cli, id_): return hashlib.sha1(f"{cli}:{id_}".encode()).hexdigest()[:10]
def _frase(si): return {"frase": True} if si else {}                              # lo que hay en «titulo» no es un título: es lo primero o lo último que escribiste


# ---------- procesos ----------
def proceso(pid):
    """(padre, nombre, arranque, MB), o None si ya no existe."""
    b = lee(f"/proc/{pid}/stat"); z = b.rfind(")")
    if z < 0: return None
    f = b[z + 2:].split(); return int(f[1]), b[b.find("(") + 1:z], f[19], int(f[21]) // 256


def procesos(raices=None):
    """Todos los procesos. Si se dan unas raíces (lo que corre en cada hueco de la terminal), solo los agentes que hay debajo, los de
    Claude y los ya apuntados, con sus antecesores: cuesta cincuenta veces menos."""
    if raices is None: return {int(n): p for n in os.listdir("/proc") if n.isdigit() and (p := proceso(n))}
    ps, baja = {}, list(raices)
    while baja:
        pid = baja.pop()
        if pid in ps or not (p := proceso(pid)): continue
        ps[pid] = p
        if not p[1].startswith(tuple(NOMBRE)): baja += map(int, lee(f"/proc/{pid}/task/{pid}/children").split())
    for pid in [int(n) for f in glob.glob(f"{CASA}/.claude/sessions/*.json") if (n := os.path.basename(f)[:-5]).isdigit()] + [c.get("pid", 0) for c in todos() if c["estado"] == "abierto"]:
        while pid > 1 and pid not in ps and (p := proceso(pid)): ps[pid] = p; pid = p[0]
    return ps


def linea(pid): return [x for x in lee(f"/proc/{pid}/cmdline").split("\0") if x]


def ascendientes(pid, ps):
    r = []
    while pid in ps and pid > 1 and len(r) < 40: r.append(pid); pid = ps[pid][0]
    return r


_fijo = {}
def _de_proceso(pid, inicio, cli):
    """Proveedor y opciones con que se abrió. No cambian mientras vive el proceso."""
    k = (pid, inicio)
    if k not in _fijo:
        m = re.search(r"(?:^|\0)ANTHROPIC_BASE_URL=([^\0]*)", lee(f"/proc/{pid}/environ")) if cli == "claude" else None
        url = m.group(1) if m else ""
        perfil = next((n for n, u in PERFILES if u in url), "")
        a, ops, i = linea(pid), [], 1
        while i < len(a):
            x, ig, v = a[i].partition("=")
            if x in OPC[cli]:
                if OPC[cli][x] and not ig and i + 1 < len(a): ops += [x, a[i + 1]]; i += 1
                else: ops.append(a[i])
            i += 1
        _fijo[k] = (perfil, ops)
    return _fijo[k]


# ---------- quién está abierto ahora ----------
OCUPADO = ("busy", "working", "running")
def _a_las(txt, t):
    """El momento que dice «… at 6:20pm» o «… Dec 25, 12am», contando desde t; 0 si no lo dice."""
    m = re.search(r"(?:\b([A-Z][a-z]{2}) (\d{1,2}),? (?:at )?)?\b(\d{1,2})(?::(\d\d))?(am|pm)\b", txt)
    if not m: return 0
    x = time.localtime(t); mes = "JanFebMarAprMayJunJulAugSepOctNovDec".find(m[1]) // 3 + 1 if m[1] else x.tm_mon
    f = lambda dia: int(time.mktime((x.tm_year + (mes < x.tm_mon), mes, dia, int(m[3]) % 12 + 12 * (m[5] == "pm"), int(m[4] or 0), 0, 0, 0, -1)))
    return f(int(m[2])) if m[1] else f(x.tm_mday) if f(x.tm_mday) > t else f(x.tm_mday + 1)


_ruta, _corte = {}, {}
def conversacion(id_):
    """El archivo donde Claude la va apuntando; nada si aún no se ha dicho nada."""
    if not os.path.exists(_ruta.get(id_, "")): _ruta[id_] = next(iter(glob.glob(f"{CASA}/.claude/projects/*/{id_}.jsonl")), "")
    return _ruta[id_]


def corte(id_):
    """(cuándo, hasta cuándo, qué ventana) si lo último de la conversación es que se acabó la cuota; si no, None."""
    try:
        ruta = conversacion(id_); st = os.stat(ruta)
        if _corte.get(id_, (0,))[0] != st.st_mtime_ns:
            _corte[id_] = (st.st_mtime_ns, None)
            with open(ruta, "rb") as f: f.seek(max(0, st.st_size - 262144)); ls = f.read().split(b"\n")
            i = max((i for i, l in enumerate(ls) if b'"type":"assistant"' in l), default=0)       # desde la última respuesta: es ella misma un error, o viene detrás el aviso
            l = next((l for l in ls[i:] if b'"apiError":"usage_limit_reached"' in l or b'"content":"Usage limit reached' in l), None); d = lambda k: (re.search(k, l) or (0, b""))[1].decode()
            if l: t = datetime.datetime.fromisoformat(d(rb'"timestamp":"([^"]+)"')).timestamp(); _corte[id_] = (st.st_mtime_ns, (t, int(d(rb'"resetsAt":(\d+)') or 0) or _a_las(d(rb'"content":"Usage limit reached([^"]*)"'), t), d(rb'"rateLimitType":"([^"]+)"')))
        return _corte[id_][1]
    except (OSError, ValueError): return None


USO = "blazt-uso"                                                                    # la sesión en la que blazt mira la cuota: no es un chat
def _claude(ps):
    for f in glob.glob(f"{CASA}/.claude/sessions/*.json"):
        d = lee_json(f, {}); pid = d.get("pid")
        if pid not in ps or ps[pid][2] != str(d.get("procStart", ps[pid][2])) or d.get("kind", "interactive") != "interactive" or not d.get("sessionId"): continue
        if d.get("name") == USO or str(d.get("entrypoint") or "").startswith(("sdk", "mcp")): continue         # «claude -p»: una tarea suelta de un agente, no un chat
        perfil, ops = _de_proceso(pid, ps[pid][2], "claude")
        s = d.get("status") or ""
        est = "trabaja" if s in OCUPADO else "pregunta" if d.get("waitingFor") or s in ("waiting", "blocked", "needs_input") else "libre"
        c = corte(d["sessionId"]) if est != "trabaja" and not perfil else None         # también si pregunta: el límite puede abrir un menú
        est = "cuota" if c else "trabaja" if s == "shell" else est                   # «shell»: el agente ha acabado, pero dejó algo en marcha
        yield dict(corte=c, espera=d.get("waitingFor") or "", fondo=s == "shell", cli="claude", id=d["sessionId"], cwd=d.get("cwd") or CASA, titulo=d.get("name") or "", pid=pid, est=est, desde=(d.get("statusUpdatedAt") or 0) / 1000, perfil=perfil, ops=ops)


def _base(ruta, sql, *a):
    try:
        c = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True, timeout=0.3)
        try: return c.execute(sql, a).fetchall()
        finally: c.close()
    except sqlite3.Error: return []


def _codex_base():
    v = sorted(glob.glob(f"{CASA}/.codex/state_*.sqlite"), key=lambda f: int(re.sub(r"\D", "", os.path.basename(f)) or 0))
    return v[-1] if v else ""


_cola = {}
def _codex_estado(ruta):
    try: st = os.stat(ruta)
    except OSError: return "libre", 0
    if _cola.get(ruta, (0,))[0] != st.st_mtime:
        with open(ruta, "rb") as f: f.seek(max(0, st.st_size - 262144)); b = f.read()
        ini = max(b.rfind(b'"type":"task_started"'), b.rfind(b'"type":"turn_started"'))
        fin = max(b.rfind(b'"type":"task_complete"'), b.rfind(b'"type":"turn_complete"'), b.rfind(b'"type":"turn_aborted"'))
        est = "libre" if fin > ini else "trabaja" if ini >= 0 or time.time() - st.st_mtime < 60 else "libre"
        _cola[ruta] = (st.st_mtime, est)
    return _cola[ruta][1], st.st_mtime


def _filas(ruta, sql, *a):
    """Como _base, pero cada fila es un diccionario: las columnas cambian de una versión a otra de Codex."""
    try:
        c = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True, timeout=0.3); c.row_factory = sqlite3.Row
        try: return [dict(x) for x in c.execute(sql, a).fetchall()]
        finally: c.close()
    except sqlite3.Error: return []


def _arrancado(ticks):
    """Hora a la que nació un proceso, a partir de sus tics desde el arranque."""
    m = re.search(r"^btime (\d+)", lee("/proc/stat"), re.M); return (int(m[1]) if m else 0) + int(ticks) / os.sysconf("SC_CLK_TCK")


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}")
def _nacido(i): return int(i.replace("-", "")[:12], 16) / 1000                 # un UUIDv7 lleva dentro la hora en que se creó


def _codex(ps):
    """Un proceso de fondo común lleva todas las conversaciones de Codex: hay que averiguar cuál enseña cada ventana."""
    tuis = []
    for pid, (padre, com, ini, _) in ps.items():
        if com != "codex": continue
        a = linea(pid)[1:]
        if {"exec", "app-server", "mcp-server", "e", "review"} & set(a[:2]): continue
        try: cwd = os.readlink(f"/proc/{pid}/cwd")
        except OSError: continue
        cwd = next((os.path.join(cwd, a[i + 1]) for i, x in enumerate(a[:-1]) if x in ("-C", "--cd")), cwd)
        dado = next((x for x in a if UUID.fullmatch(x)), "") if {"resume", "fork"} & set(a) else ""
        tuis.append(dict(pid=pid, ini=ini, t=_arrancado(ini), cwd=os.path.normpath(cwd), dado=dado, id=""))
    if not tuis: return
    fs = _filas(_codex_base(), f"select * from threads where archived=0 and (updated_at>=? or id in ({','.join('?' * len(tuis))})) order by id desc limit 200", int(min(t["t"] for t in tuis)) - 5, *[t["dado"] for t in tuis])
    fs = {f["id"]: f for f in fs if f.get("thread_source") in (None, "", "user") and not f.get("agent_path") and f.get("source") != "exec" and (f.get("originator") or "codex-tui") in ("codex-tui", "codex_cli_rs")}
    aqui = arranque(); reg = {c["id"]: c for c in todos() if c["cli"] == "codex" and c.get("arranque") == aqui}; libres = dict(fs); r = []
    def de(i): c = reg.get(i, {}); return 0 if c.get("dudosa") else c.get("pid", 0)           # ventana que la llevaba la última vez; 0 = no se sabe
    for t in tuis:                                                             # seguro: lo dice la orden, o la conversación nació con la ventana
        cerca = [i for i, f in libres.items() if f["cwd"] == t["cwd"] and -2 < _nacido(i) - t["t"] < 20]
        t["id"] = t["dado"] if t["dado"] in libres else min(cerca, key=lambda i: abs(_nacido(i) - t["t"]), default=""); libres.pop(t["id"], None)
    for t in sorted(tuis, key=lambda t: -t["t"]):                              # con /new o /resume, la ventana pasa a otra: vale la última que haya usado
        suyas = [i for i in libres if de(i) == t["pid"]] + [t["id"]] * bool(t["id"])
        nuevas = [i for i, f in libres.items() if not de(i) and f["cwd"] == t["cwd"] and f["updated_at"] >= t["t"]]
        if sum(x["cwd"] == t["cwd"] for x in tuis) == 1: suyas += nuevas
        else: r += [(t, i, True) for i in nuevas]                              # varias ventanas en esa carpeta: no se sabe de cuál es, pero no se pierde
        for i in suyas + nuevas: libres.pop(i, None)
        if suyas: r.append((t, max(suyas, key=lambda i: fs[i]["updated_at"]), False))
    for t, i, dud in r:
        f = fs[i]; est, desde = _codex_estado(f["rollout_path"]); ops = _de_proceso(t["pid"], t["ini"], "codex")[1]
        yield dict(cli="codex", id=i, cwd=f["cwd"], titulo=(f.get("name") or f.get("title") or "")[:200], pid=t["pid"], est=est, desde=desde, perfil="", ops=ops, **({"dudosa": True} if dud else {}), **_frase(not f.get("name")))


OC = f"{CASA}/.local/share/opencode/opencode.db"
def _opencode(ps):
    otros = {"serve", "service", "run", "api", "acp", "auth", "mcp", "plugin", "models", "stats", "upgrade", "update", "debug", "session", "reload", "machine", "pair"}
    vistos = set()
    for pid, (padre, com, ini, _) in ps.items():
        if not com.startswith("opencode"): continue
        a = linea(pid)[1:]
        if otros & set(a[:2]) or ps.get(padre, (0, ""))[1].startswith("opencode"): continue
        try: cwd = os.readlink(f"/proc/{pid}/cwd")
        except OSError: continue
        dado = next((a[i + 1] for i, x in enumerate(a[:-1]) if x in ("-s", "--session")), ""); ultima = bool({"-c", "--continue"} & set(a))
        q = "select id,title,time_busy,time_idle,time_updated from session_v2 where parent_id is null and time_archived is null and "
        r = _base(OC, q + "directory=? order by time_updated desc limit 4", cwd)       # solo cuentan las que se han usado desde que se abrió la ventana
        r = [x for x in r if x[0] not in vistos and (x[0] == dado or ultima or (x[4] or 0) / 1000 >= _arrancado(ini) - 2)] or (_base(OC, q + "id=?", dado) if dado else [])
        if not r: continue
        id_, tit, ocu, lib, act = next((x for x in r if x[0] == dado), r[0]); vistos.add(id_)
        yield dict(cli="opencode", id=id_, cwd=cwd, titulo=tit or "", pid=pid, est="trabaja" if (ocu or 0) > (lib or 0) else "libre", desde=max(ocu or 0, lib or 0) / 1000, perfil="", ops=_de_proceso(pid, ini, "opencode")[1])


def vivos(ps=None):
    ps = ps or procesos(); r = []
    for f in (_claude, _codex, _opencode):
        try: r += list(f(ps))
        except (OSError, ValueError, KeyError, TypeError): continue            # una CLI que cambia de formato no tumba a las demás
    for v in r: v["clave"] = clave(v["cli"], v["id"])
    return r


# ---------- memoria de los chats ----------
class Lista:
    """chats.json con cerrojo: «with Lista() as l: l.chats…». Solo escribe si algo ha cambiado."""
    def __enter__(self):
        os.makedirs(ESTADO, exist_ok=True)
        self.f = open(f"{ESTADO}/chats.cerrojo", "w"); fcntl.flock(self.f, fcntl.LOCK_EX)
        d = lee_json(LISTA) or lee_json(LISTA + ".1") or {}
        self.chats = d.get("chats", []); self.antes = json.dumps(self.chats)
        return self

    def __exit__(self, t, *_):
        if t is None and json.dumps(self.chats) != self.antes:
            if os.path.exists(LISTA): shutil.copyfile(LISTA, LISTA + ".1")
            ab = [c for c in self.chats if c["estado"] != "cerrado"]
            ce = sorted((c for c in self.chats if c["estado"] == "cerrado"), key=lambda c: -c["visto"])[:60]
            escribe(LISTA, json.dumps({"v": 1, "chats": ab + ce}, ensure_ascii=False, indent=1))
        self.f.close()

    def de(self, k): return next((c for c in self.chats if c["clave"] == k), None)

    def pon(self, k, **que):
        c = self.de(k)
        if not c: c = dict(clave=k, visto=time.time()); self.chats.append(c)
        c.update(que); return c


def importa():
    """Primera vez: rescata las conversaciones que estaban en marcha justo antes del último arranque."""
    if os.path.exists(LISTA): return 0
    m = re.search(r"^btime (\d+)", lee("/proc/stat"), re.M); b = int(m.group(1)) if m else 0
    r = [c for c in recientes(30) if b - 3600 < c["visto"] < b + 60]
    with Lista() as l:
        for c in reversed(r): l.chats.append({**c, "estado": "dormido", "nota": L("abierto antes del reinicio", "open before the restart"), "desde": c["visto"]})
    return len(r)


def todos(): return (lee_json(LISTA) or lee_json(LISTA + ".1") or {}).get("chats", [])


def yendose(c, ya):
    """Ya se ha mandado cerrar, pero el proceso tarda un momento en irse: no hay que volver a darlo por abierto."""
    return bool(c) and c["estado"] != "abierto" and c.get("cerrando", 0) > ya - 20


def registra(v=None):
    """Apunta los chats abiertos. Lo llama el guardián cada 30 s: así, tras un corte, se sabe cuáles había."""
    v = vivos() if v is None else v
    ya, aqui = time.time(), arranque()
    with Lista() as l:
        v = [x for x in v if not yendose(l.de(x["clave"]), ya)]
        for x in v:
            c = l.de(x["clave"]) or l.pon(x["clave"], desde=ya, titulo="", estado="", visto=0)
            nuevo = dict(cli=x["cli"], id=x["id"], cwd=x["cwd"], perfil=x["perfil"], ops=x["ops"], pid=x["pid"], arranque=aqui, estado="abierto")
            if x["titulo"]: nuevo["titulo"] = x["titulo"]; c.pop("frase", None); nuevo |= _frase(x.get("frase"))
            if c["estado"] != "abierto" or ya - c["visto"] > 600: nuevo["visto"] = ya
            if c["estado"] in ("cerrado", ""): l.chats.remove(c); l.chats.append(c)
            for k in ("nota", "lanzado", "dudosa", "cerrando"): c.pop(k, None)
            c.update(nuevo, **({"dudosa": True} if x.get("dudosa") else {}))
        hay, pids = {x["clave"] for x in v}, {x["pid"] for x in v}
        for c in l.chats:
            if c["estado"] != "abierto" or c["clave"] in hay: continue
            if c.get("arranque") != aqui: c.update(estado="dormido", nota=L("abierto antes del reinicio", "open before the restart"))
            elif c.get("pid") in pids: c.update(estado="cerrado", visto=ya)          # /clear o /resume: ese proceso ya está en otra conversación
            elif c.get("lanzado", 0) > ya - 45: continue                            # aún está abriéndose
            elif c.get("en_blazt"): c.update(estado="dormido", nota="")
            elif c["cli"] == "claude" and lee_json(f"{CASA}/.claude/sessions/{c.get('pid')}.json", {}).get("sessionId") == c["id"]: c.update(estado="dormido", nota=L("se cortó", "it was cut off"))
            else: c.update(estado="cerrado", visto=ya)
    return l.chats


# ---------- retomar y abrir ----------
def programa(cli, perfil=""):
    """Cómo se llama a la CLI. Los proveedores alternativos de Claude son funciones de .bashrc."""
    if cli == "claude" and perfil: return None
    return shutil.which(cli) or next((p for p in (f"{CASA}/.opencode/bin/{cli}", f"{CASA}/.local/bin/{cli}") if os.access(p, os.X_OK)), None)


def _envuelve(cli, perfil, args):
    p = programa(cli, perfil)
    if p: return [p, *args]
    import shlex
    return ["/bin/bash", "-ic", " ".join([cli, *([perfil] if perfil else []), *map(shlex.quote, args)])]


def orden(c, sigue=False):
    ops, fin = list(c.get("ops") or []), [SIGUE] if sigue else []
    if c["cli"] == "claude":                       # si no llegó a escribirse nada, no hay conversación que retomar: se abre con el mismo identificador
        a = [*ops, "--resume", c["id"], *fin] if glob.glob(f"{CASA}/.claude/projects/*/{c['id']}.jsonl") else [*ops, "--session-id", c["id"]]
    elif c["cli"] == "codex": a = [*ops, "resume", c["id"], *fin]
    else: a = [*ops, "-s", c["id"], *(["--prompt", SIGUE] if sigue else [])]
    return _envuelve(c["cli"], c.get("perfil", ""), a)


def orden_nueva(cli, perfil="", *mas):
    """Devuelve (orden, id); solo Claude deja elegir el identificador de antemano. «mas» son opciones y, si acaso, lo primero que se le dice."""
    if cli == "claude": i = str(uuid.uuid4()); return _envuelve(cli, perfil, ["--session-id", i, *mas]), i
    return _envuelve(cli, "", []), ""


# ---------- historial ----------
def _transcrito(f):
    """Carpeta, título y si, a falta de título, es una frase tuya. De una conversación de Claude solo se lee el principio y el final."""
    cwd = tit = pet = ""
    try:
        n = os.path.getsize(f)
        with open(f, "rb") as h: ini = h.read(65536); h.seek(max(0, n - 262144)); fin = h.read()
    except OSError: return None
    m = re.search(rb'"cwd":"((?:[^"\\]|\\.)*)"', ini) or re.search(rb'"cwd":"((?:[^"\\]|\\.)*)"', fin)
    por = re.findall(rb'"entrypoint":"([\w-]+)"', ini + fin)
    if not m or por and all(x.startswith((b"sdk", b"mcp")) for x in por): return None       # «claude -p»: una tarea suelta, no un chat
    cwd = json.loads(b'"' + m.group(1) + b'"')
    for b in (fin, ini):
        for l in reversed(b.split(b"\n")):
            if not tit and re.search(rb'"type":"(custom-title|ai-title|agent-name|summary)"', l[:400] + l[-400:]):
                try: d = json.loads(l); tit = d.get("customTitle") or d.get("aiTitle") or d.get("agentName") or d.get("summary") or ""
                except ValueError: pass
            if len(pet) < 20 and b'"type":"last-prompt"' in l[:200]:            # sin título: la última petición que diga algo
                try: pet = max(pet, " ".join((json.loads(l).get("lastPrompt") or "").split()), key=len)
                except ValueError: pass
        if tit: break
    if not tit and 327680 < n < 80 << 20:             # el título quedó en medio: se busca de atrás hacia delante
        with open(f, "rb") as h, mmap.mmap(h.fileno(), 0, access=mmap.ACCESS_READ) as m:
            p = max(m.rfind(b'"type":"ai-title"'), m.rfind(b'"type":"custom-title"'))
            if p >= 0:
                a, z = m.rfind(b"\n", 0, p) + 1, m.find(b"\n", p)
                try: d = json.loads(m[a:z if z > 0 else n]); tit = d.get("customTitle") or d.get("aiTitle") or ""
                except ValueError: pass
    return cwd, (tit or pet)[:120], not tit


def recientes(n=30, menos=()):
    r = []
    fs = sorted(glob.glob(f"{CASA}/.claude/projects/*/*.jsonl"), key=lambda f: -os.path.getmtime(f))
    sabe = {c["clave"]: c for c in todos()}
    for f in fs:
        id_ = os.path.basename(f)[:-6]; k = clave("claude", id_)
        if len(id_) != 36 or k in menos: continue
        t = _transcrito(f)
        if t and t[1]: r.append(dict(cli="claude", id=id_, clave=k, cwd=t[0], titulo=t[1], visto=os.path.getmtime(f), perfil=sabe.get(k, {}).get("perfil", ""), ops=sabe.get(k, {}).get("ops", []), estado="cerrado", **_frase(t[2])))
        if len(r) >= n: break
    q = _base(_codex_base(), "select id,coalesce(nullif(name,''),title),cwd,updated_at,coalesce(name,'')='' from threads where archived=0 and coalesce(source,'')<>'exec' and coalesce(source,'') not like '{%' order by updated_at desc limit ?", n)
    r += [dict(cli="codex", id=i, clave=clave("codex", i), cwd=c, titulo=(t or "")[:120], visto=u, perfil="", ops=[], estado="cerrado", **_frase(s)) for i, t, c, u, s in q]
    q = _base(OC, "select id,title,directory,time_updated from session_v2 where parent_id is null and time_archived is null order by time_updated desc limit ?", n)
    r += [dict(cli="opencode", id=i, clave=clave("opencode", i), cwd=c, titulo=(t or "")[:120], visto=u / 1000, perfil="", ops=[], estado="cerrado") for i, t, c, u in q]
    return sorted((x for x in r if x["clave"] not in menos), key=lambda x: -x["visto"])[:n]


def carpetas(n=9):
    """Proyectos usados hace poco, para abrir un chat nuevo."""
    v = [c["cwd"] for c in sorted(todos(), key=lambda c: -c.get("visto", 0))] + [c["cwd"] for c in recientes(40)]
    return [d for d in dict.fromkeys(v) if os.path.isdir(d) and not d.startswith("/tmp")][:n]
