#!/usr/bin/python3
"""Pruebas del guardián. Los agentes son de mentira y la memoria también, y solo mira lo que cuelga de estas pruebas: no toca nada de lo que tengas abierto."""
import json, os, random, re, shutil, signal, socket, subprocess, sys, tempfile, time, unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from blaztlib import clasifica as cl, windows as w
T = w.posix(w.entorno()["LOCALAPPDATA"]) + "/blazt/pruebas"; os.makedirs(T, exist_ok=True)      # aparte de lo tuyo, y con un camino corto: ahí va un zócalo
BLAZT, AG = f"{RAIZ}/blazt", f"{T}/claude.exe"                                     # el agente de mentira es node con otro nombre
if not os.path.exists(AG): shutil.copy("/c/Program Files/nodejs/node.exe", AG + ".n"); os.replace(AG + ".n", AG)


def clasifica(orden, ps=False):
    r = orden if ps else cl.orden_original(orden); c = cl.clasifica(r, ps); return cl.TIPOS[c.tipo], c.clase, c.mb, c.firma, r, cl.ensena(r)


class Clasificador(unittest.TestCase):
    CASOS = {
        "npx vitest run": ("pesado", "vitest"), "cd web && CI=1 npx vitest run src/a.test.ts 2>&1 | tail -40": ("pesado", "vitest"),
        "pnpm -C apps/web test:e2e": ("pesado", "playwright"), "npm run test -- --run": ("pesado", "pruebas"), "npm t": ("pesado", "pruebas"),
        "uv run pytest -q": ("pesado", "pytest"), "cd backend && uv run --extra dev pytest tests/test_a.py": ("pesado", "pytest"),
        "timeout 600 python3 -m pytest -x": ("pesado", "pytest"), "bash -lc 'npx playwright test'": ("pesado", "playwright"),
        'OUT="$(npx vitest run 2>&1)"; echo "$OUT" | tail': ("pesado", "vitest"), "for i in 1 2; do npx playwright test; done": ("pesado", "playwright"),
        "docker compose up -d --build": ("pesado", "docker-build"), "docker compose -f a.yml build api": ("pesado", "docker-build"),
        "docker compose up -d": ("servidor", "contenedor"), "docker run --rm -d ejemplo/docker-android:emulator": ("servidor", "emulador"),
        "./gradlew assembleDebug": ("pesado", "gradle"), "npm run dev": ("servidor", "servidor"), "npm run dev & npx vitest run": ("pesado", "vitest"),
        "npm ci": ("pesado", "instalar"), "npx tsc --noEmit": ("pesado", "tipos"), "npx next build": ("pesado", "build"), "npx next dev": ("servidor", "servidor"),
        "node node_modules/vitest/vitest.mjs run": ("pesado", "vitest"), "node --test": ("pesado", "node-test"), "./scripts/run-e2e.sh": ("pesado", "guion"),
        "env -u X FOO=1 nice -n 10 npx jest": ("pesado", "jest"), "xargs -n 1 npx vitest run < lista": ("pesado", "vitest"), "sudo -u x pytest": ("pesado", "pytest"),
        "nohup npx vitest run > /tmp/a.log 2>&1 &": ("pesado", "vitest"), "taskset -c 0-3 cargo test": ("pesado", "cargo"),
        "python3 run_tests.py --workers 8": ("pesado", "guion"), "python3 tests/run.py": ("pesado", "guion"), "node runTests.js": ("pesado", "guion"), "bash scripts/ci.sh": ("pesado", "guion"),
        "npx --yes vitest@latest run": ("pesado", "vitest"), "npx cross-env CI=1 vitest run": ("pesado", "vitest"), "npx dotenv -e .env.test -- jest": ("pesado", "jest"),
        "docker compose exec -T backend npm test": ("pesado", "pruebas"), "docker exec -it -w /app api python -m pytest": ("pesado", "pytest"), "docker run --rm -v a:b node:22 npm test": ("pesado", "pruebas"),
        "php artisan test": ("pesado", "pruebas"), "bundle exec rspec": ("pesado", "pruebas"), "flutter build apk": ("pesado", "build"), "make -j 8 test": ("pesado", "make"), "blazt run --mem 900 -- node x.js": ("pesado", "manual"),
        "make logs": ("servidor", "servidor"), "make -C web dev": ("servidor", "servidor"),
        "python3 latest.py": ("ligero",), "npm run informe": ("ligero",), "make clean": ("ligero",), "docker exec db psql -c 'select 1'": ("ligero",), "codex exec 'corre npm test'": ("ligero",),
        # nada de esto es una prueba, aunque lo mencione
        "grep -rn vitest src": ("ligero",), "cat package.json | grep playwright": ("ligero",), 'echo "npx vitest run"': ("ligero",),
        'git commit -m "test: vitest run; npm test"': ("ligero",), "ls node_modules/.bin/vitest": ("ligero",), "npm view vitest": ("ligero",),
        "npm ls": ("ligero",), "npx playwright install chromium": ("ligero",), "docker ps -a": ("ligero",), "docker logs vitest": ("ligero",),
        "cat > a.sh <<'EOF'\nnpx vitest run\npytest\nEOF\nchmod +x a.sh": ("ligero",), "rg pytest -l": ("ligero",), "sed -n 1,20p vitest.config.ts": ("ligero",),
        "python3 - <<'E'\nimport os\npytest\nE\nls": ("ligero",), "": ("ligero",), "'": ("ligero",), '"$(': ("ligero",),
    }

    def test_tabla(self):
        for orden, espera in self.CASOS.items():
            with self.subTest(orden=orden):
                r = clasifica(orden)
                self.assertEqual(r[:len(espera)], espera)

    def test_lo_que_se_ensena_no_lleva_secretos(self):
        x = "supersecreto"
        for orden, ve in ((f'cd /x && API_TOKEN="uno {x}" npm test', 'API_TOKEN="…" npm test'), (f"DATABASE_URL=postgres://ana:{x}@db/x npx vitest run", "DATABASE_URL=postgres://…@db/x npx vitest run"),
                          (f'curl -H "Authorization: Bearer {x}" https://x.es', 'curl -H "Authorization: …" https://x.es'), (f"curl -H 'X-Api-Key:{x}' x.es", "curl -H 'X-Api-Key:…' x.es"), (f"a --password {x} --retry 2", "a --password … --retry 2"),
                          (f"a --api-key={x} y", "a --api-key=… y"), (f"a --password 'super {x}' y", "a --password '…' y"), (f"""curl -d '{{"password": "{x}", "a": 1}}' x.es""", """curl -d '{"password": "…", "a": 1}' x.es"""),
                          (f"curl -u ana:{x} x.es", "curl -u ana:… x.es"), (f"mysqldump -u root -p{x} tienda", "mysqldump -u root -p… tienda"), (f"git clone https://{x}@github.com/x/y", "git clone https://…@github.com/x/y")):
            with self.subTest(orden=orden): self.assertEqual(clasifica(orden)[5], ve)
        for orden in ("npx vitest run --passWithNoTests src/auth.test.ts", 'pytest tests/test_auth.py::test_a -k "a and b"', 'npm run test:auth -- --grep "x: y"', "sudo -u x pytest"): self.assertEqual(clasifica(orden)[5], orden)

    def test_tras_heredoc_sigue_leyendo(self):
        self.assertEqual(clasifica("cat > a <<EOF\nhola\nEOF\nnpx vitest run")[1], "vitest")

    def test_saca_la_orden_de_claude(self):
        real = "cd '/x y' && npx vitest run \"a b\" 2>&1 | tail -5"
        q = lambda s: "'" + s.replace("'", "'\"'\"'") + "'"
        guion = ("source /h/.claude/shell-snapshots/s.sh 2>/dev/null || true && { 'eval' 'case \":${X:-/}:\" in *) echo pytest;; esac' 2>/dev/null || :; } && eval "
                 + q(real) + " < /dev/null && pwd -P >| /tmp/claude-1-cwd")
        r = clasifica("/bin/bash -c " + q(guion))
        self.assertEqual((r[0], r[1], r[4]), ("pesado", "vitest", real))

    def test_basura_no_lo_rompe(self):
        random.seed(7)
        letras = "ab '\"\\$(){}<>|&;\n#=-EOF " + chr(96)
        for _ in range(1500):
            s = "".join(random.choice(letras) for _ in range(random.randint(0, 80)))
            clasifica(s)

    def test_powershell(self):
        for orden, espera in {"cd C:\\x; npx vitest run": ("pesado", "vitest"), ".\\scripts\\run-tests.ps1 -All": ("pesado", "guion"), "& 'C:\\Program Files\\nodejs\\npm.cmd' test": ("pesado", "pruebas"), "Get-ChildItem -Recurse | Select-String vitest": ("ligero",),
                              "powershell -NoProfile -File .\\tests\\todo.ps1": ("pesado", "guion"), "npm run dev": ("servidor", "servidor"), "cmd /c npm test": ("pesado", "pruebas"), "node_modules\\.bin\\vitest.cmd run": ("pesado", "vitest"),
                              "$env:CI=1; npx playwright test": ("pesado", "playwright"), "dotnet test": ("pesado", "make"), "$r = npm test": ("pesado", "pruebas"), "Start-Process npm -ArgumentList 'run dev'": ("ligero",)}.items():
            with self.subTest(orden=orden): self.assertEqual(clasifica(orden, True)[:len(espera)], espera)


AGENTE = r"""// Hace de claude.exe: lanza una orden como él y enseña lo que saca
const {spawn} = require('child_process'), [,, como, orden] = process.argv, env = {...process.env}; let p;
if (como === 'bash') p = spawn('C:\\Program Files\\Git\\bin\\bash.exe', ['-c', `source /x/.claude/shell-snapshots/s.sh 2>/dev/null || true && eval '${orden.replace(/'/g, `'"'"'`)}' < /dev/null && pwd -P >| /dev/null`], {env, stdio: ['ignore', 'pipe', 'pipe']});
else if (como === 'ps') p = spawn('C:\\Windows\\System32\\cmd.exe', ['/d', '/s', '/c', '"chcp 65001 >nul & powershell -NoProfile -NonInteractive -Command "Invoke-Expression $env:CLAUDE_CODE_SHELL_LAUNCHER_SCRIPT; exit $LASTEXITCODE""'], {env: {...env, CLAUDE_CODE_SHELL_LAUNCHER_SCRIPT: orden}, windowsVerbatimArguments: true, stdio: ['ignore', 'pipe', 'pipe']});
else p = spawn('C:\\Program Files\\Git\\bin\\bash.exe', ['-c', orden], {env, stdio: ['ignore', 'pipe', 'pipe']});       // un servidor MCP o un hook
p.stdout.pipe(process.stdout); p.stderr.pipe(process.stdout); p.on('close', c => setTimeout(() => process.exit(c ?? 1), process.env.SIGUE || 0));
"""
PESADA = """const [,, mb, seg, dice, poco] = process.argv, v = []; if (!poco) for (let i = 0; i < mb / 10; i++) v.push(Buffer.alloc(10 << 20, 1));       // ocupa MB reales durante unos segundos
if (poco) setInterval(() => v.length < mb / 100 && v.push(Buffer.alloc(100 << 20, 1)), 10);                       // o va creciendo, muy deprisa
setTimeout(() => { if (dice) console.log(dice); process.exit(v.length < 0 ? 1 : 0) }, seg * 1000)
"""


class Banco:
    """Guardián de verdad que solo ve lo que cuelga de estas pruebas."""
    def __init__(self, conf=""):
        self.dir = tempfile.mkdtemp(prefix="blazt-g-", dir=T); self.d = None; self.ps = []
        for x in ("run", "estado", "proc", "web"): os.makedirs(f"{self.dir}/{x}")
        for f, t in (("conf", "reserva_mb=2500\npausa_mb=1600\nparada_mb=900\nmax_pesados=2\nregla = pesada.js | 200 | pesado\nregla = pide2500 | 2500 | pesado\nregla = sirve | 100 | servidor\n" + conf), ("estado/idioma", "es\n"), ("agente.js", AGENTE), ("web/pesada.js", PESADA), ("web/run_tests.js", PESADA)):
            with open(f"{self.dir}/{f}", "w") as h: h.write(t)
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith(("BLAZT", "CLAUDE", "CODEX"))}, "BLAZT_RUN": f"{self.dir}/run", "BLAZT_STATE": f"{self.dir}/estado", "BLAZT_PROC": f"{self.dir}/proc", "BLAZT_CONF": f"{self.dir}/conf", "BLAZT_SOLO": str(w.de_msys(os.getpid()))}
        e = w.entorno(); self.suyo = {**{k: v for k, v in e.items() if k.upper() != "PATH"}, "PATH": ":".join(w.posix(x) for x in (e.get("Path") or e.get("PATH")).split(";") if x), "MSYSTEM": "MINGW64"}
        self.memoria(9000); self.guardian()

    def guardian(self):
        f = f"{self.dir}/run/estado.json"; os.path.exists(f) and os.remove(f); self.d = subprocess.Popen([BLAZT, "_guardian"], env=self.env)
        for _ in range(200):
            if os.path.exists(f): return
            time.sleep(.03)
        raise RuntimeError("el guardián no arranca")

    def memoria(self, disp):
        with open(f"{self.dir}/proc/n", "w") as f: json.dump(dict(total=16000, disp=disp), f)
        os.replace(f"{self.dir}/proc/n", f"{self.dir}/proc/memoria.json")

    def lanza(self, orden, como="bash", ses="ses-1", **mas):
        p = subprocess.Popen([AG, w.nativa(f"{self.dir}/agente.js"), como, orden], env={**self.suyo, "CLAUDE_CODE_SESSION_ID": ses, **mas}, cwd=f"{self.dir}/web", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT); self.ps.append(p); return p

    def acaba(self, p, seg=25): s = p.communicate(timeout=seg)[0].decode("utf-8", "replace").replace("\r", ""); return s, p.returncode
    def estado(self): return json.load(open(f"{self.dir}/run/estado.json"))
    def ests(self): return sorted(t["est"] for t in self.estado()["trabajos"])

    def espera(self, cond, seg=15, que=""):
        fin = time.time() + seg
        while time.time() < fin:
            try:
                if r := cond(self.estado()): return r
            except (ValueError, FileNotFoundError): pass
            time.sleep(.05)
        g = f"{self.dir}/estado/guardian.log"; raise AssertionError(f"no pasó: {que or cond}; estado: {self.estado()['trabajos']}\n{open(g).read()[-3000:] if os.path.exists(g) else ''}")

    def pide(self, txt):
        s = socket.socket(socket.AF_UNIX); s.connect(f"{self.dir}/run/sock"); s.sendall((txt + "\n").encode()); b = b""
        while x := s.recv(65536): b += x
        s.close(); return b.decode()

    def cierra(self):
        for p in self.ps:
            if p.poll() is None: [w.mata(x) for x in w.arbol([w.de_msys(p.pid)], w.procesos())]; p.wait()
            p.stdout.close()
        if self.d and self.d.poll() is None: self.d.terminate(); self.d.wait(5)
        g = f"{self.dir}/estado/guardian.log"; mal = open(g).read() if os.path.exists(g) else ""; shutil.rmtree(self.dir, ignore_errors=True)
        if mal: raise AssertionError("el guardián ha fallado por dentro:\n" + mal[-3000:])


class Guardian(unittest.TestCase):
    def setUp(self): self.b = Banco(); self.addCleanup(self.b.cierra)
    def corre(self, n=1, mb=100): return self.b.espera(lambda e: (v := [t for t in e["trabajos"] if t["est"] == "corre" and t["mem"] > mb]) and len(v) >= n and v, que=f"{n} en marcha")

    def test_transparente(self):
        for como, orden, sal, cod in (("bash", "echo hola; exit 3", "hola\n", 3), ("bash", "printf 'a b' | cat", "a b", 0), ("bash", "node pesada.js 10 0 'ya está'", "ya está\n", 0), ("ps", "Write-Output hola; cmd /c exit 4", "hola\n", 4), ("ps", "node pesada.js 10 1 bien", "bien\n", 0)):
            with self.subTest(orden=orden): self.assertEqual(self.b.acaba(self.b.lanza(orden, como)), (sal, cod))

    def test_cola_por_turnos(self):
        a = self.b.lanza("node pesada.js 150 5"); self.corre(); b = self.b.lanza("node pesada.js 150 11"); self.corre(2); c = self.b.lanza("node pesada.js 10 1 tercera"); time.sleep(.5); d = self.b.lanza("node pesada.js 10 1 cuarta", "ps")
        self.b.espera(lambda e: self.b.ests().count("cola") == 2, que="la tercera y la cuarta esperan"); self.assertIsNone(c.poll()); s = self.b.acaba(c)[0]
        self.assertIn("[blazt] EN COLA (puesto 1).", s); self.assertIn("EMPIEZA tras", s); self.assertTrue(s.endswith("tercera\n"), s); self.assertIsNotNone(a.poll()); s = self.b.acaba(d)[0]; self.assertIn("EN COLA", s); self.assertTrue(s.endswith("cuarta\n"), s); self.assertIsNone(b.poll()); self.b.acaba(b)
        self.b.espera(lambda e: not e["trabajos"], que="no queda nada apuntado")

    def test_no_arranca_si_no_cabe(self):
        self.b.memoria(3400); self.b.lanza("node pesada.js 150 30"); self.corre(); b = self.b.lanza("node pesada.js 10 1 entra # pide2500"); time.sleep(3); self.assertIsNone(b.poll()); self.b.memoria(9000)
        s = self.b.acaba(b)[0]; self.assertIn("suele pedir 2,4 GB", s); self.assertIn("entra", s)

    def test_cancelar_en_cola(self):
        self.b.memoria(1700); a = self.b.lanza("node pesada.js 10 2 no # pide2500"); self.b.espera(lambda e: self.b.ests() == ["cola"])
        ps = w.procesos(); [w.mata(x) for x in w.arbol([w.de_msys(a.pid)], ps)]; self.assertNotIn("no\n", self.b.acaba(a)[0]); self.b.espera(lambda e: not e["trabajos"], que="la cola se vacía")

    def test_pausa_la_ultima_y_reanuda(self):
        a = self.b.lanza("node pesada.js 150 11"); self.corre(); b = self.b.lanza("node pesada.js 170 4 fin"); self.corre(2, 140); self.b.memoria(1300); t = self.b.espera(lambda e: [t for t in e["trabajos"] if t["est"] == "pausa"], que="pausa")[0]
        self.assertGreater(t["mem"], 160); time.sleep(5); self.assertIsNone(b.poll(), "está quieta de verdad"); self.b.memoria(9000); s, cod = self.b.acaba(b)
        self.assertEqual(cod, 0); [self.assertIn(x, s) for x in ("PAUSADO: solo quedan 1,3 GB libres", "llegó antes", "REANUDADO", "tiempo agotado", "fin\n")]; self.assertEqual(self.b.acaba(a), ("", 0))

    def test_para_y_explica(self):
        for como in ("bash", "ps"):
            a = self.b.lanza("node pesada.js 260 60", como); self.corre(1, 230); self.b.memoria(600); s, cod = self.b.acaba(a, 8); self.b.memoria(9000)
            self.assertEqual(cod, 137); [self.assertIn(x, s) for x in ("PARADO a propósito", "solo quedaban 600 MB libres", "Qué hacer")]; self.b.espera(lambda e: not e["trabajos"])

    def test_en_ingles(self):
        """Con el guardián en marcha, basta con decírselo."""
        a = self.b.lanza("node pesada.js 260 60"); self.corre(1, 230); self.assertEqual(self.b.estado()["nivel_txt"], "tranquilo")
        with open(f"{self.b.dir}/estado/idioma", "w") as f: f.write("en\n")
        self.b.pide("IDIOMA"); self.b.espera(lambda e: e["nivel_txt"] == "fine"); self.b.memoria(600); s = self.b.acaba(a, 8)[0]; [self.assertIn(x, s) for x in ("STOPPED on purpose", "Reason: only 600 MB were free", "What to do: do not repeat it as it is")]
        ev = [l for l in open(f"{self.b.dir}/run/eventos") if "\tpara\t" in l][-1]; self.assertRegex(ev, r"\tpara\t“.*” in \S+ \(claude\)\tonly 600 MB were free"); self.assertNotRegex(s + ev, "[áéíóúñ«»]")

    def test_el_tope_lo_cumple_windows(self):
        """Todas juntas no pasan de su parte, aunque crezcan de golpe entre dos miradas. Y los ajustes se leen solos al cambiarlos."""
        self.b.lanza("sleep 40", "mcp"); open(f"{self.b.dir}/conf", "a").write("tope_pruebas_pct = 10\n"); time.sleep(1.5); a = self.b.lanza("node pesada.js 3000 6 entera crece"); s, cod = self.b.acaba(a); self.assertNotEqual(cod, 0, s); self.assertNotIn("entera", s); s += self.b.acaba(self.b.lanza("sleep 1; echo x"))[0]; self.assertRegex(s, "llegó al límite de memoria|se quedó sin memoria")

    def test_para_lo_que_dejo_abierto_y_avisa_despues(self):
        self.b.lanza("node pesada.js 260 90 >/dev/null 2>&1 & sleep 2", SIGUE="60000"); self.corre(1, 230); self.b.espera(lambda e: self.b.ests() == ["resto"], que="queda un resto"); self.b.memoria(600); self.b.espera(lambda e: not e["trabajos"], que="cierra el resto"); self.b.memoria(9000)
        self.assertNotIn("AVISO", self.b.acaba(self.b.lanza("sleep 1; echo x", ses="ses-2"))[0]); s = self.b.acaba(self.b.lanza("sleep 1; echo x"))[0]; self.assertIn("AVISO: he cerrado los procesos que seguían abiertos", s); self.assertTrue(s.endswith("x\n"))

    def test_lo_que_no_es_una_orden_no_se_toca(self):
        """Los servidores MCP y los hooks también cuelgan del agente, y también se abren con bash."""
        m = self.b.lanza("node pesada.js 150 5 mcp", "mcp"); time.sleep(3); self.assertEqual(self.b.estado()["trabajos"], []); self.assertEqual(self.b.acaba(m), ("mcp\n", 0))

    def test_servidor_no_ocupa_turno(self):
        for _ in range(3): self.b.lanza("sleep 25; : sirve")
        self.b.espera(lambda e: self.b.ests().count("corre") == 3); self.assertEqual(self.b.acaba(self.b.lanza("node pesada.js 10 0 pasa"), 8), ("pasa\n", 0))

    def test_ordenes_del_panel(self):
        a = self.b.lanza("node pesada.js 120 60"); t = self.corre()[0]; self.assertEqual(self.b.pide("PAUSAR " + t["id"]), "en pausa\n"); time.sleep(4); self.assertEqual(self.b.ests(), ["pausa"], "una pausa manual no se levanta sola")
        self.assertEqual(self.b.pide("SEGUIR " + t["id"]), "reanudado\n"); self.assertEqual(self.b.pide("PARA " + t["id"]), "parado\n"); self.assertIn("lo has pedido tú", self.b.acaba(a, 8)[0]); self.assertIn("no encuentro", self.b.pide("PARA nada"))

    def test_si_muere_el_guardian(self):
        """Lo que estaba en marcha sigue, y el siguiente despierta lo que quedó quieto."""
        a = self.b.lanza("node pesada.js 120 6 fin"); t = self.corre()[0]; self.b.pide("PAUSAR " + t["id"]); time.sleep(.5); w.mata(w.de_msys(self.b.d.pid)); self.b.d.wait(); self.b.guardian(); s, cod = self.b.acaba(a); self.assertEqual((s.split("\n", 1)[1], cod), ("fin\n", 0))
        b = self.b.lanza("node pesada.js 120 7 otra"); self.corre(); w.mata(w.de_msys(self.b.d.pid)); self.b.d.wait(); self.assertEqual(self.b.acaba(self.b.lanza("echo sin nadie; exit 4")), ("sin nadie\n", 4)); self.b.guardian(); self.assertEqual(len(self.corre()), 1, "lo adopta"); self.assertEqual(self.b.acaba(b), ("otra\n", 0))

    def test_aprende(self):
        for _ in range(2): self.b.acaba(self.b.lanza("node run_tests.js 10 1.5")); time.sleep(.6)
        x = [self.b.lanza("node pesada.js 150 20") for _ in range(2)]; self.corre(2); self.assertEqual(self.b.acaba(self.b.lanza("node run_tests.js 10 1 pasa"), 8), ("pasa\n", 0), "dos veces bien y sin gastar: ya no hace cola"); del x

    def test_blazt_run(self):
        r = lambda *a: subprocess.Popen([BLAZT, "run", *a], env=self.b.env, cwd=self.b.dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        p = r("--mem", "300", "--", "bash", "-c", "echo hola; exit 5"); self.assertEqual((p.communicate(timeout=20)[0], p.returncode), (b"hola\n", 5)); [self.b.lanza("node pesada.js 150 8") for _ in range(2)]; self.corre(2)
        p = r("--", "echo", "luego"); s = p.communicate(timeout=30)[0].decode(); self.assertIn("EN COLA (puesto 1)", s); self.assertTrue(s.endswith("luego\n"), s); self.b.d.terminate(); self.b.d.wait(5); p = r("--", "echo", "solo"); self.assertEqual(p.communicate(timeout=20)[0], b"solo\n", "sin guardián, igual")


if __name__ == "__main__": unittest.main(verbosity=2, warnings="ignore")
