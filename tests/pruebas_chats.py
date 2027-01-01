#!/usr/bin/python3
"""Qué conversación enseña cada ventana. Procesos y bases de datos inventados, en una carpeta aparte."""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, time, unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from blaztlib import windows as w
T = w.posix(w.entorno()["LOCALAPPDATA"]) + "/blazt/pruebas"; os.makedirs(T, exist_ok=True)      # aparte de lo tuyo, y con un camino corto: ahí va un zócalo
CASA = tempfile.mkdtemp(prefix="blazt-chats-", dir=T)
os.environ.update(LC_ALL="es_ES.UTF-8", BLAZT_CASA=CASA, BLAZT_STATE=f"{CASA}/estado"); sys.path.insert(0, f"{RAIZ}")
from blaztlib import chats as ch

AHORA = int(time.time())
def uuid7(t, n): return f"{int(t * 1000):012x}"[:8] + "-" + f"{int(t * 1000):012x}"[8:] + f"-7000-8000-{n:012x}"


class Chats(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(CASA, ignore_errors=True); [os.makedirs(f"{CASA}/{d}") for d in (".claude/sessions", ".claude/projects/x", ".codex", ".local/share/opencode", "estado")]
        self.db = sqlite3.connect(f"{CASA}/.codex/state_5.sqlite"); self.db.execute("create table threads (id text primary key, rollout_path text, created_at int, updated_at int, source text, cwd text, title text, archived int default 0, thread_source text, originator text, name text)")
        self.oc = sqlite3.connect(ch.OC); self.oc.execute("create table session_v2 (id text, title text, directory text, parent_id text, time_archived int, time_busy int, time_idle int, time_updated int)")
        self.args, self.cwd, self.ps = {}, {}, {}
        self.antes = (ch.linea, ch._arrancado, w.ficha); real = w.ficha
        ch.linea = lambda p: self.args[p]; ch._arrancado = lambda t: t
        w.ficha = lambda p, *a: dict(cwd=self.cwd[p], env={}) if p in self.cwd else real(p, *a)

    def tearDown(self): ch.linea, ch._arrancado, w.ficha = self.antes; self.db.close(); self.oc.close(); ch._fijo.clear()

    @classmethod
    def tearDownClass(cls): shutil.rmtree(CASA, ignore_errors=True)

    def ventana(self, pid, t, *args, com="codex", cwd="/p"): self.ps[pid] = (1, com, t, 100); self.args[pid] = [com, *args]; self.cwd[pid] = cwd
    def cierra(self, pid): del self.ps[pid]

    def escribe(self, i, t, cwd="/p", origen="codex-tui", fuente="vscode"):
        self.db.execute("insert into threads (id, rollout_path, created_at, updated_at, source, cwd, title, thread_source, originator) values (?,?,?,?,?,?,?,'user',?) on conflict (id) do update set updated_at=excluded.updated_at", (i, "/no", int(t), int(t), fuente, cwd, "t", origen)); self.db.commit()

    def mira(self):
        v = ch.vivos(self.ps); ch.registra(v); return {c["id"]: (c["estado"], c.get("pid")) for c in ch.todos()}

    def test_codex(self):
        t = AHORA - 1000; a, b, c, d = uuid7(t + 1, 1), uuid7(t + 11, 2), uuid7(t + 300, 3), uuid7(t + 500, 4)
        self.ventana(10, t); self.assertEqual(self.mira(), {}, "sin escribir nada todavía no hay conversación")
        self.ventana(11, t + 10); self.escribe(a, t + 20); self.escribe(b, t + 25); self.escribe(uuid7(t + 12, 9), t + 30, origen="codex_exec", fuente="exec")
        self.assertEqual(self.mira(), {a: ("abierto", 10), b: ("abierto", 11)}, "cada ventana con la conversación que nació con ella; lo de «codex exec» no es un chat")
        self.cierra(11); self.escribe(b, t + 200)
        self.assertEqual(self.mira()[a], ("abierto", 10), "la que queda no se apropia de la que se cerró"); self.assertNotEqual(self.mira()[b][0], "abierto")
        self.escribe(c, t + 300); r = self.mira(); self.assertEqual((r[a][0], r[c]), ("cerrado", ("abierto", 10)), "/new: la ventana pasa a la nueva")
        self.ventana(12, t + 400, "--yolo", "resume", b); r = self.mira(); self.assertEqual((r[a][0], r[b], r[c]), ("cerrado", ("abierto", 12), ("abierto", 10)), "retomada en otra ventana")
        self.assertEqual(next(x for x in ch.todos() if x["id"] == b)["ops"], ["--yolo"])
        self.escribe(d, t + 500)
        for _ in range(3): r = self.mira(); self.assertEqual([r[x][0] for x in (b, c, d)], ["abierto"] * 3, "con dos ventanas no se sabe de cuál es: no se pierde ninguna")
        self.escribe(c, t + 600); self.assertEqual([self.mira()[x][0] for x in (b, c, d)], ["abierto"] * 3)

    def test_historial(self):
        t = AHORA - 500; ids = [uuid7(t + i, i) for i in range(7)]
        for i, por, tit in ((0, ["cli"], "mío"), (1, ["sdk-cli"], "suelta"), (2, ["sdk-cli", "cli"], "suelta que luego abrí yo"), (3, [], "antiguo")):
            with open(f"{CASA}/.claude/projects/x/{ids[i]}.jsonl", "w") as f:
                for p in por or [None]: f.write(json.dumps(dict(type="user", cwd="/p", **({"entrypoint": p} if p else {})), separators=(",", ":")) + "\n")
                f.write(json.dumps(dict(type="ai-title", aiTitle=tit), separators=(",", ":")) + "\n")
        self.escribe(ids[4], t); self.escribe(ids[5], t, fuente="exec"); self.escribe(ids[6], t, fuente='{"subagent":{}}'); self.db.commit()
        solo = uuid7(t + 8, 8)
        with open(f"{CASA}/.claude/projects/x/{solo}.jsonl", "w") as f: f.write("".join(json.dumps(x, separators=(",", ":")) + "\n" for x in (dict(type="user", cwd="/p", entrypoint="cli"), dict(type="last-prompt", lastPrompt="arregla lo de la web de Ana"))))
        v = {c["id"]: c for c in ch.recientes()}; self.assertEqual((v.pop(solo)["titulo"], {i for i, c in v.items() if c.get("frase")}), ("arregla lo de la web de Ana", {ids[4]}), "si no hay título se enseña lo que escribiste, y queda apuntado que no es un título"); os.remove(f"{CASA}/.claude/projects/x/{solo}.jsonl")
        c = dict(cli="claude", id="s1", clave="k", cwd="/p", perfil="", ops=[], pid=9, est="libre"); de = lambda: next((x["titulo"], "frase" in x) for x in ch.todos() if x["clave"] == "k")
        ch.registra([dict(c, titulo="lo que dije", frase=True)]); self.assertEqual(de(), ("lo que dije", True)); ch.registra([dict(c, titulo="")]); self.assertEqual(de(), ("lo que dije", True)); ch.registra([dict(c, titulo="Web de Ana")]); self.assertEqual(de(), ("Web de Ana", False))
        self.assertEqual({c["id"] for c in ch.recientes()}, {ids[0], ids[2], ids[3], ids[4]}, "sin las tareas sueltas de los agentes («claude -p», «codex exec», subagentes)")

    def test_claude(self):
        yo = w.de_msys(os.getpid()); ini = ch.procesos()[yo][2]; self.ps = {yo: (1, "claude", ini, 10)}; self.args[yo] = ["claude", "--model", "opus"]
        os.makedirs(f"{CASA}/bin"); open(f"{CASA}/bin/claude", "w").close(); antes = os.environ["PATH"]; os.environ["PATH"] = f"{CASA}/bin:{antes}"; self.addCleanup(os.environ.update, PATH=antes)
        def sesion(**k): open(f"{CASA}/.claude/sessions/{yo}.json", "w").write(json.dumps(dict(dict(pid=yo, sessionId="s1", cwd="/p", procStart=ini, kind="interactive", entrypoint="cli", name="N"), **k)))
        sesion(entrypoint="sdk-cli"); self.assertEqual(ch.vivos(self.ps), [], "«claude -p» es una tarea suelta de un agente, no un chat")
        sesion(procStart="1"); self.assertEqual(ch.vivos(self.ps), [], "ese número de proceso ya es de otro")
        sesion(status="busy"); v = ch.vivos(self.ps); self.assertEqual([(x["id"], x["est"], x["ops"]) for x in v], [("s1", "trabaja", ["--model", "opus"])])
        c = dict(cli="claude", id="s1", ops=["--model", "opus"]); self.assertEqual(ch.orden(c, True)[-2:], ["--session-id", "s1"], "sin nada escrito no hay qué retomar")
        open(f"{CASA}/.claude/projects/x/s1.jsonl", "w").close(); self.assertEqual(ch.orden(c)[-2:], ["--resume", "s1"]); self.assertEqual(ch.orden(c, True)[-3:], ["--resume", "s1", ch.SIGUE])

    def test_cuota(self):
        yo = w.de_msys(os.getpid()); ini = ch.procesos()[yo][2]; self.ps = {yo: (1, "claude", ini, 10)}; self.args[yo] = ["claude"]; f = f"{CASA}/.claude/projects/x/s1.jsonl"; ch._corte.clear(); ch._ruta.clear()
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t)); lin = lambda **k: json.dumps(k, separators=(",", ":"), ensure_ascii=False) + "\n"
        def mira(estado, *ls):
            with open(f, "a") as h: h.write("".join(ls))
            with open(f"{CASA}/.claude/sessions/{yo}.json", "w") as h: json.dump(dict(pid=yo, sessionId="s1", cwd="/p", procStart=ini, kind="interactive", entrypoint="cli", name="N", status=estado, waitingFor="dialog open" if estado == "waiting" else None), h)
            v, = ch.vivos(self.ps); return v["est"], v["corte"]
        dice = lambda t, **k: lin(type="assistant", timestamp=iso(t), message=dict(role="assistant", content=[dict(type="text", text='You\'ve hit your limit "apiError":"usage_limit_reached"')]), **k); fin = dict(isApiErrorMessage=True, error="rate_limit", apiError="usage_limit_reached", quotaLimits=dict(resetsAt=AHORA + 900, rateLimitType="seven_day"))
        self.assertEqual(mira("idle"), ("libre", None), "aún no hay nada escrito"); self.assertEqual(mira("idle", dice(AHORA - 90)), ("libre", None), "hablar del límite no es el límite")
        self.assertEqual(mira("idle", dice(AHORA - 80, isApiErrorMessage=True, error="rate_limit")), ("libre", None), "un atasco pasajero del servidor tampoco")
        corte = ("cuota", (AHORA - 70, AHORA + 900, "seven_day")); self.assertEqual(mira("idle", dice(AHORA - 70, **fin), lin(type="system", content="otra cosa")), corte)
        self.assertEqual([mira(x) for x in ("shell", "waiting")], [corte] * 2, "también con algo en marcha o con el menú del límite abierto"); self.assertEqual(mira("busy")[0], "trabaja")
        self.assertEqual(mira("idle", dice(AHORA - 60)), ("libre", None), "ya ha seguido")
        aviso = lambda t: lin(type="system", subtype="informational", content=f"Usage limit reached · set to continue automatically at {t}", timestamp=iso(AHORA - 50)); luego = time.localtime(AHORA + 7200)
        r = mira("idle", aviso(time.strftime("%I:%M%p", luego).lower().lstrip("0"))); self.assertEqual((r[0], r[1][0], r[1][1] // 60), ("cuota", AHORA - 50, (AHORA + 7200) // 60), "cuando el turno se cierra antes de que salte el error, solo queda el aviso")
        self.assertEqual(mira("idle", lin(type="user", timestamp="roto")), r); self.assertEqual(mira("idle", dice(AHORA - 40)), ("libre", None))
        t = time.mktime((2026, 12, 23, 16, 0, 0, 0, 0, -1)); d = lambda x: time.strftime("%d/%m/%Y %H:%M", time.localtime(ch._a_las(x, t)))
        self.assertEqual([d(x) for x in ("at 6:20pm", "at 12am", "resets Dec 25, 12am", "resets Jan 2 at 3:05pm")], ["23/12/2026 18:20", "24/12/2026 00:00", "25/12/2026 00:00", "02/01/2027 15:05"]); self.assertEqual(ch._a_las("pronto", t), 0)

    def test_procesos(self):
        h = subprocess.Popen(["/c/Windows/System32/cmd.exe", "/d", "/c", "ping -n 30 127.0.0.1 >nul"]); yo = w.de_msys(os.getpid()); time.sleep(.5); ps = ch.procesos(); debajo = w.arbol([yo], ps)
        self.addCleanup(lambda: [w.mata(p) for p in debajo if p != yo] and h.wait()); self.assertTrue({"cmd", "PING"} <= {ps[p][1] for p in debajo}, [ps[p] for p in debajo]); self.assertNotIn(ps[yo][0], debajo, "solo lo que hay debajo")
        p = next(p for p in debajo if ps[p][1] == "PING"); self.assertEqual(self.antes[0](p)[1:], ["-n", "30", "127.0.0.1"]); self.assertAlmostEqual(w.nacido(ps[p][2]), time.time(), delta=5)

    def test_otros_proveedores(self):
        """Los de ~/.config/blazt/perfiles: el nombre con el que abres Claude y parte de su dirección."""
        os.makedirs(f"{CASA}/.config/blazt"); p = [["nube", "api.ejemplo.com"], ["casa", "localhost:1234"], ["casa", "127.0.0.1"]]
        with open(f"{CASA}/.config/blazt/perfiles", "w") as f: f.write("# nombre y parte de su dirección\n" + "\n".join(map(" ".join, p)) + "\nsuelto\n\n")
        self.assertEqual(json.loads(subprocess.run([sys.executable, "-B", "-c", "import json; from blaztlib import chats; print(json.dumps(chats.PERFILES))"], cwd=f"{RAIZ}", capture_output=True, text=True).stdout), p)
        def con(url): h = subprocess.Popen(["/c/Windows/System32/PING.EXE", "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL, env=dict(os.environ, ANTHROPIC_BASE_URL=url)); self.addCleanup(lambda: h.kill() or h.wait()); time.sleep(.3); p = max(w.arbol([w.de_msys(h.pid)], ch.procesos())); self.args[p] = ["claude", "--model", "z"]; return ch._de_proceso(p, "1", "claude")
        antes, ch.PERFILES = ch.PERFILES, p
        try: self.assertEqual([con(u) for u in ("http://127.0.0.1:8080/x", "https://api.ejemplo.com/v1", "https://otra.ejemplo.com", "")], [("casa", ["--model", "z"]), ("nube", ["--model", "z"])] + [("", ["--model", "z"])] * 2)
        finally: ch.PERFILES = antes
        self.assertIn("claude nube --resume", " ".join(ch._envuelve("claude", "nube", ["--resume", "s1"])), "al retomarlo, con el suyo")

    def test_cerrandose(self):
        v = dict(cli="claude", id="s1", clave="k", cwd="/p", titulo="T", perfil="", ops=[], pid=9, est="libre"); de = lambda: ch.todos()[0]["estado"]
        ch.registra([v]); self.assertEqual(de(), "abierto")
        with ch.Lista() as l: l.de("k").update(estado="dormido", cerrando=time.time())
        ch.registra([v]); self.assertEqual(de(), "dormido", "el proceso tarda un momento en irse: no se vuelve a dar por abierto")
        with ch.Lista() as l: l.de("k").update(cerrando=time.time() - 30)
        ch.registra([v]); self.assertEqual((de(), "cerrando" in ch.todos()[0]), ("abierto", False), "si sigue vivo es que lo has vuelto a abrir")

    def test_opencode(self):
        t = AHORA - 100; pon = lambda i, act: self.oc.execute("insert into session_v2 values (?,?,?,null,null,0,1,?)", (i, "t", "C:\\p", act * 1000)) and self.oc.commit()
        pon("vieja", t - 3600); self.ventana(20, t, com="opencode", cwd="C:\\p"); self.assertEqual(ch.vivos(self.ps), [], "una ventana nueva no es la última conversación de esa carpeta")
        pon("nueva", t + 5); self.assertEqual([x["id"] for x in ch.vivos(self.ps)], ["nueva"])
        self.args[20] = ["opencode", "-s", "vieja"]; self.assertEqual([x["id"] for x in ch.vivos(self.ps)], ["vieja"])


if __name__ == "__main__": unittest.main(verbosity=2, warnings="ignore")
