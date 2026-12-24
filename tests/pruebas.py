#!/usr/bin/env python3
"""Pruebas de blazt. Usan un cgroup propio y una memoria simulada: no tocan nada de lo que haya en marcha."""
import json, os, random, re, shutil, signal, socket, subprocess, tempfile, threading, time, unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D, SH = f"{RAIZ}/build/blaztd", f"{RAIZ}/build/blazt-sh"
LIMPIO = {k: v for k, v in os.environ.items() if not k.startswith(("BLAZT", "CLAUDE", "CODEX", "LC_")) and k != "TMPDIR"} | {"LANG": "es_ES.UTF-8"}


def clasifica(orden):
    r = subprocess.run([SH, "--clasifica", orden], capture_output=True, text=True, env=LIMPIO).stdout.rstrip("\n")
    t, clase, mb, firma, visto, resto = r.split("\t", 5)
    return t, clase, int(mb), firma, resto, visto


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
            self.assertEqual(subprocess.run([SH, "--clasifica", s], capture_output=True, env=LIMPIO).returncode, 0, repr(s))


class Banco:
    """Guardián de verdad sobre un cgroup propio, con /proc/meminfo simulado."""

    def __init__(self, conf=""):
        self.dir = tempfile.mkdtemp(prefix="blazt-prueba-", dir=f"/run/user/{os.getuid()}")
        self.unidad = "blazt-prueba-%d-%d" % (os.getpid(), int(time.time() * 1000) % 100000)
        os.makedirs(f"{self.dir}/proc/pressure"); os.makedirs(f"{self.dir}/run"); os.makedirs(f"{self.dir}/estado")
        open(f"{self.dir}/conf", "w").write("reserva_mb=2500\npausa_mb=1600\nparada_mb=900\nmax_pesados=2\n" + conf)
        self.env = dict(LIMPIO, BLAZT_RUN=f"{self.dir}/run", BLAZT_STATE=f"{self.dir}/estado", BLAZT_PROC=f"{self.dir}/proc", BLAZT_CONF=f"{self.dir}/conf", BLAZT_DOCKER="/no/existe")
        self.memoria(9000)
        subprocess.run(["systemd-run", "--user", "-q", f"--unit={self.unidad}", "-p", "Delegate=cpu memory pids", "-p", "DelegateSubgroup=ancla", "-p", "Type=notify", "-p", "KillMode=control-group",
                        f"--setenv=BLAZT_RUN={self.dir}/run", f"--setenv=BLAZT_STATE={self.dir}/estado", f"--setenv=BLAZT_CONF={self.dir}/conf", D, "--ancla"], check=True)
        self.cg = open(f"{self.dir}/run/cgroup").read().strip()
        self.d = None
        self.guardian()

    def guardian(self):
        self.d = subprocess.Popen([D], env=self.env)
        for _ in range(100):
            if os.path.exists(f"{self.dir}/run/estado.json"): return
            time.sleep(0.03)
        raise RuntimeError("el guardián no arranca")

    def memoria(self, disp, full=0.0):
        open(f"{self.dir}/proc/m", "w").write(f"MemTotal: {16000 * 1024} kB\nMemFree: 1 kB\nMemAvailable: {disp * 1024} kB\nSwapTotal: 4096000 kB\nSwapFree: 100 kB\nShmem: 1 kB\n")
        os.rename(f"{self.dir}/proc/m", f"{self.dir}/proc/meminfo")
        open(f"{self.dir}/proc/pressure/m", "w").write(f"some avg10={full:.2f} avg60=0.00 avg300=0.00 total=1\nfull avg10={full:.2f} avg60=0.00 avg300=0.00 total=1\n")
        os.rename(f"{self.dir}/proc/pressure/m", f"{self.dir}/proc/pressure/memory")

    def lanza(self, *args, **env):
        return subprocess.Popen([SH, *args], env=dict(self.env, **env), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True, cwd=self.dir)

    def estado(self):
        return json.load(open(f"{self.dir}/run/estado.json"))

    def espera(self, cond, seg=12, que=""):
        fin = time.time() + seg
        while time.time() < fin:
            try:
                r = cond(self.estado())
                if r: return r
            except (ValueError, FileNotFoundError): pass
            time.sleep(0.05)
        raise AssertionError(f"no pasó: {que or cond}; estado: {self.estado()['trabajos']}")

    def pide(self, txt):
        s = socket.socket(socket.AF_UNIX); s.connect(f"{self.dir}/run/sock"); s.sendall((txt + "\n").encode())
        b = b""
        while (x := s.recv(65536)): b += x
        s.close()
        return b.decode()

    def cierra(self):
        if self.d and self.d.poll() is None: self.d.terminate(); self.d.wait(5)
        subprocess.run(["systemctl", "--user", "stop", self.unidad], stderr=subprocess.DEVNULL)
        shutil.rmtree(self.dir, ignore_errors=True)


COME = "python3 -c \"import time;x=bytearray(%d<<20);time.sleep(%s)\""     # ocupa MB reales durante N segundos


class Guardian(unittest.TestCase):
    def setUp(self): self.b = Banco(); self.addCleanup(self.b.cierra)

    def test_transparente(self):
        for orden, sal, cod in (("echo hola; exit 3", "hola\n", 3), ("printf 'a b' | cat; kill -TERM $$", "a b", -15), ("cat <<< dentro", "dentro\n", 0)):
            p = self.b.lanza("--cli", "codex", "-c", orden)
            self.assertEqual((p.communicate(timeout=5)[0], p.returncode), (sal, cod), orden)
        def una(*con): t = time.time(); subprocess.run([*con, "-c", "true"], env=self.b.env, check=True); return time.time() - t
        solo, con = map(sorted, zip(*((una("bash"), una(SH, "--cli", "codex")) for _ in range(40)))); self.assertLess(con[10] - solo[10], 0.02, "lo que añade blazt a cada orden; por turnos y sin contar las peores, para que no dependa de lo cargado que esté el ordenador")
        self.b.espera(lambda e: not [n for n in os.listdir(self.b.cg + "/trabajos") if n.startswith("t-")], que="limpia los cgroups")

    def test_argumentos_de_bash_c(self):
        p = subprocess.run([SH, "--cli", "codex", "-c", 'echo "$0|$1|$2"', "cero", "a b", "c"], env=self.b.env, capture_output=True, text=True)
        self.assertEqual(p.stdout, "cero|a b|c\n")

    def test_bash_env_no_hace_bucle(self):
        casa = f"{self.b.dir}/casa"; os.makedirs(f"{casa}/.local/lib/blazt"); os.makedirs(f"{casa}/bin")
        for n in ("blazt-sh", "bashenv.sh"): shutil.copy2(f"{RAIZ}/build/{n}", f"{casa}/.local/lib/blazt/{n}")
        with open(f"{casa}/bin/claude", "w") as f: f.write("#!/bin/sh\n/bin/bash -c 'cat /proc/self/cgroup; echo \"$0,$1\"' cero uno; exit 0\n")
        os.chmod(f"{casa}/bin/claude", 0o755); env = dict(self.b.env, HOME=casa, BASH_ENV=f"{casa}/.local/lib/blazt/bashenv.sh")
        for orden in ([f"{casa}/bin/claude"], ["/bin/bash", "-c", "cat /proc/self/cgroup; bash -c 'echo \"$0,$1\"' cero uno"]):
            p = subprocess.run(orden, env=env, capture_output=True, text=True, timeout=5)
            self.assertRegex(p.stdout, r"/trabajos/t-\w+-\d+\ncero,uno\n$")
        os.remove(f"{casa}/.local/lib/blazt/blazt-sh")
        self.assertEqual(subprocess.run(["/bin/bash", "-c", "echo igual"], env=env, capture_output=True, text=True, timeout=5).stdout, "igual\n")
        os.symlink("/bin/bash", f"{casa}/.local/lib/blazt/blazt-sh")               # aunque el envoltorio volviera a llamar a bash, solo se pasa una vez
        self.assertEqual(subprocess.run(["/bin/bash", "-c", "echo una"], env=env, capture_output=True, text=True, timeout=5).stdout, "una\n")

    def test_entrada_y_entorno(self):
        p = subprocess.run([SH, "--cli", "codex", "-c", "read x; echo $x-$BLAZT_JOB; cat /proc/self/oom_score_adj; cat /proc/self/cgroup"], env=self.b.env, input="abc\n", capture_output=True, text=True)
        self.assertRegex(p.stdout, r"^abc-\w+-\d+\n800\n0::.*/trabajos/t-\w+-\d+\n$")

    def test_sin_guardian_funciona_igual(self):
        self.b.d.kill(); self.b.d.wait()
        p = self.b.lanza("--cli", "codex", "-c", "echo sigue; exit 4")
        self.assertEqual((p.communicate(timeout=5)[0], p.returncode), ("sigue\n", 4))
        p = subprocess.run([SH, "--cli", "codex", "-c", "echo ok"], env=dict(LIMPIO, BLAZT_RUN="/no/existe"), capture_output=True, text=True)
        self.assertEqual((p.stdout, p.returncode), ("ok\n", 0))

    def test_guardian_atascado_no_bloquea(self):
        self.b.d.send_signal(signal.SIGSTOP)
        t = time.time(); p = self.b.lanza("--cli", "codex", "-c", "echo sigue"); s = p.communicate(timeout=8)[0]
        self.b.d.send_signal(signal.SIGCONT)
        self.assertEqual(s, "sigue\n"); self.assertLess(time.time() - t, 3)

    def test_cola_por_turnos(self):
        a = self.b.lanza("--pesado", "--mem", "300", "--", "sleep", "4"); time.sleep(.15)
        b = self.b.lanza("--pesado", "--mem", "300", "--", "sleep", "6"); time.sleep(.15)
        c = self.b.lanza("--pesado", "--mem", "300", "--", "echo", "tercera")
        self.b.espera(lambda e: [t["est"] for t in e["trabajos"]].count("cola") == 1, que="la tercera espera")
        self.assertIsNone(c.poll())
        s = c.communicate(timeout=10)[0]
        self.assertIn("EN COLA (puesto 1)", s); self.assertIn("EMPIEZA tras", s); self.assertTrue(s.endswith("tercera\n"))
        self.assertIsNotNone(a.poll()); self.assertIsNone(b.poll()); b.communicate()

    def test_no_arranca_si_no_cabe(self):
        self.b.memoria(3400)
        a = self.b.lanza("--pesado", "--mem", "300", "--", "sleep", "30"); self.b.espera(lambda e: [t for t in e["trabajos"] if t["est"] == "corre"])
        b = self.b.lanza("--pesado", "--mem", "2500", "--", "echo", "entra"); time.sleep(2.5)
        self.assertIsNone(b.poll()); self.b.memoria(9000)
        s = b.communicate(timeout=6)[0]; self.assertIn("suele pedir 2,4 GB", s); self.assertIn("entra", s); os.killpg(a.pid, signal.SIGKILL)

    def test_cancelar_en_cola(self):
        self.b.memoria(1700)
        a = self.b.lanza("--pesado", "--mem", "2500", "--", "echo", "no"); self.b.espera(lambda e: [t for t in e["trabajos"] if t["est"] == "cola"])
        os.killpg(a.pid, signal.SIGTERM); self.assertNotIn("no\n", a.communicate(timeout=3)[0])
        self.b.espera(lambda e: not e["trabajos"], que="la cola se vacía")

    def test_pausa_la_ultima_y_reanuda(self):
        a = self.b.lanza("--pesado", "--mem", "200", "--", "bash", "-c", COME % (150, 7)); self.b.espera(lambda e: [t for t in e["trabajos"] if t["mem"] > 120])
        b = self.b.lanza("--pesado", "--mem", "200", "--", "bash", "-c", COME % (170, 3)); self.b.espera(lambda e: len([t for t in e["trabajos"] if t["mem"] > 120]) == 2)
        self.b.memoria(1300)
        t = self.b.espera(lambda e: [t for t in e["trabajos"] if t["est"] == "pausa"], que="pausa")
        self.assertGreater(t[0]["mem"], 160)
        self.assertEqual(open(f"{self.b.cg}/trabajos/t-{t[0]['id']}/cgroup.freeze").read().strip(), "1")
        self.b.memoria(9000)
        s = b.communicate(timeout=15)[0]
        self.assertEqual(b.returncode, 0); self.assertIn("PAUSADO: solo quedan 1,3 GB libres", s); self.assertIn("llegó antes", s); self.assertIn("REANUDADO", s); self.assertIn("tiempo agotado", s)
        self.assertEqual(a.communicate(timeout=10)[0], ""); self.assertEqual(a.returncode, 0)

    def test_para_y_explica(self):
        a = self.b.lanza("--pesado", "--mem", "200", "--", "bash", "-c", COME % (260, 60)); self.b.espera(lambda e: [t for t in e["trabajos"] if t["mem"] > 230])
        self.b.memoria(600)
        s = a.communicate(timeout=6)[0]
        self.assertEqual(a.returncode, 137); self.assertIn("PARADO a propósito", s); self.assertIn("solo quedaban 600 MB libres", s); self.assertIn("Qué hacer", s)

    def test_en_ingles(self):
        """Con el guardián en marcha, basta con decírselo: ni se reinicia ni suelta lo que está en cola."""
        a = self.b.lanza("--pesado", "--mem", "200", "--", "bash", "-c", COME % (260, 60)); self.b.espera(lambda e: [t for t in e["trabajos"] if t["mem"] > 230]); self.assertEqual(self.b.estado()["nivel_txt"], "tranquilo")
        with open(f"{self.b.dir}/estado/idioma", "w") as f: f.write("en\n")
        self.b.pide("IDIOMA"); self.b.espera(lambda e: e["nivel_txt"] == "fine")
        b = self.b.lanza("--pesado", "--mem", "9000", "--", "true"); self.b.espera(lambda e: "cola" in [t["est"] for t in e["trabajos"]]); time.sleep(1.6); b.terminate(); s = b.communicate(timeout=6)[0]; self.assertIn("[blazt] QUEUED (position 1). ", s); self.assertRegex(s, r"\d\.\d GB free and this command usually needs 8\.8 GB\. Now running: “"); self.assertIn("It starts by itself", s)
        self.b.memoria(600); s = a.communicate(timeout=6)[0]; self.assertIn("STOPPED on purpose", s); self.assertIn("Reason: only 600 MB were free and this command was using", s); self.assertIn("What to do: do not repeat it as it is", s)
        ev = [l for l in open(f"{self.b.dir}/run/eventos") if "\tpara\t" in l][-1]; self.assertRegex(ev, r"\tpara\t“.*” in \S+ \(claude\)\tonly 600 MB were free"); self.assertNotRegex(s + ev, "[áéíóúñ«»]")

    def test_el_aviso_no_lleva_la_orden(self):
        avisos, prog = f"{self.b.dir}/avisos", f"{self.b.dir}/aviso"; open(prog, "w").write(f'#!/bin/sh\nprintf "%s\\n" "$1" >> {avisos}\n'); os.chmod(prog, 0o755)
        self.b.d.terminate(); self.b.d.wait(5); os.path.exists(f"{self.b.dir}/run/estado.json") and os.unlink(f"{self.b.dir}/run/estado.json"); open(f"{self.b.dir}/conf", "a").write(f"aviso_cmd = {prog}\n"); self.b.guardian()
        lee = lambda: open(avisos).read().splitlines() if os.path.exists(avisos) else []
        a = self.b.lanza("--cli", "claude", "--pesado", "--mem", "200", "--", "bash", "-c", "X=clave-privada; " + COME % (260, 60)); self.b.espera(lambda e: [t for t in e["trabajos"] if t["mem"] > 230])
        self.b.memoria(600); a.communicate(timeout=6); self.b.memoria(9000); self.b.espera(lambda e: not e["trabajos"]); time.sleep(.3)
        self.assertEqual(len(lee()), 1); self.assertRegex(lee()[0], r"^blazt ha parado una prueba de \S+ \(claude\): solo quedaban 600 MB libres y este comando usaba .* El agente ya sabe por qué y cómo seguir\.$"); self.assertNotIn("clave-privada", lee()[0])
        for k, v in (("memory.max", 200 << 20), ("memory.high", 200 << 20), ("memory.swap.max", 0)): open(f"{self.b.cg}/trabajos/{k}", "w").write(str(v))
        p = self.b.lanza("--cli", "codex", "-c", "python3 -c 'x=bytearray(400<<20)'; echo despues"); self.assertIn("PARADO por el límite de memoria", p.communicate(timeout=30)[0]); time.sleep(.3)
        self.assertEqual(len(lee()), 2); self.assertRegex(lee()[1], r"^blazt ha visto cortarse una prueba de \S+ \(codex\): llegó a su tope de memoria tras "); self.assertIn("llegó a su tope", open(f"{self.b.dir}/run/eventos").read())
        c = self.b.lanza("--pesado", "--", "sleep", "30"); t = self.b.espera(lambda e: [t for t in e["trabajos"] if t["est"] == "corre"])[0]; self.b.pide("PARA " + t["id"]); c.wait(5); time.sleep(.3)
        self.assertEqual(len(lee()), 2, "lo que paras tú a mano no hace falta contártelo")

    def test_para_lo_que_dejo_abierto_y_avisa_despues(self):
        a = self.b.lanza("--cli", "claude", "--pesado", "--", "bash", "-c", (COME % (260, 90)) + " & sleep 2", CLAUDE_CODE_SESSION_ID="ses-1")
        self.b.espera(lambda e: [t for t in e["trabajos"] if t["mem"] > 230]); a.wait(8)
        self.b.espera(lambda e: [t for t in e["trabajos"] if t["est"] == "resto"], que="queda un resto")
        self.b.memoria(600); self.b.espera(lambda e: not e["trabajos"], que="cierra el resto"); self.b.memoria(9000)
        otra = subprocess.run([SH, "--cli", "claude", "-c", "echo x; : pwd -P"], env=dict(self.b.env, CLAUDE_CODE_SESSION_ID="ses-2"), capture_output=True, text=True)
        self.assertEqual(otra.stderr, "")
        mia = subprocess.run([SH, "--cli", "claude", "-c", "echo x; : pwd -P"], env=dict(self.b.env, CLAUDE_CODE_SESSION_ID="ses-1"), capture_output=True, text=True)
        self.assertIn("AVISO: he cerrado los procesos que seguían abiertos", mia.stderr); self.assertEqual(mia.stdout, "x\n")

    def test_servidor_no_ocupa_turno(self):
        s = [self.b.lanza("--cli", "codex", "-c", "sleep 20; uvicorn --version >/dev/null 2>&1") for _ in range(3)]
        time.sleep(.5); p = self.b.lanza("--pesado", "--mem", "300", "--", "echo", "pasa")
        self.assertEqual(p.communicate(timeout=3)[0], "pasa\n")
        for x in s: os.killpg(x.pid, signal.SIGKILL)

    def test_tope_del_kernel_sin_guardian(self):
        self.b.d.kill(); self.b.d.wait()
        for k, v in (("memory.max", 200 << 20), ("memory.high", 200 << 20), ("memory.swap.max", 0)): open(f"{self.b.cg}/trabajos/{k}", "w").write(str(v))
        p = self.b.lanza("--cli", "codex", "-c", "python3 -c 'x=bytearray(400<<20)'; echo despues"); s = p.communicate(timeout=30)[0]
        self.assertEqual(p.returncode, 137); self.assertIn("PARADO por el límite de memoria", s); self.assertNotIn("despues", s)

    def test_ordenes_del_panel(self):
        a = self.b.lanza("--pesado", "--", "bash", "-c", COME % (120, 60)); t = self.b.espera(lambda e: [t for t in e["trabajos"] if t["mem"] > 100])[0]
        self.assertEqual(self.b.pide("PAUSAR " + t["id"]), "en pausa\n"); time.sleep(4)
        self.assertEqual(self.b.estado()["trabajos"][0]["est"], "pausa")          # una pausa manual no se levanta sola
        self.assertEqual(self.b.pide("SEGUIR " + t["id"]), "reanudado\n"); self.assertEqual(self.b.pide("PARA " + t["id"]), "parado\n")
        self.assertIn("lo has pedido tú", a.communicate(timeout=5)[0]); self.assertIn("no encuentro", self.b.pide("PARA nada"))

    def test_reinicio_del_guardian(self):
        a = self.b.lanza("--pesado", "--", "bash", "-c", (COME % (120, 5)) + "; echo fin"); self.b.espera(lambda e: [t for t in e["trabajos"] if t["mem"] > 100])
        self.b.d.kill(); self.b.d.wait(); os.unlink(f"{self.b.dir}/run/estado.json"); self.b.guardian()
        self.assertEqual(len(self.b.espera(lambda e: e["trabajos"], que="lo adopta")), 1)
        self.assertEqual(a.communicate(timeout=10)[0], "fin\n"); self.b.espera(lambda e: not e["trabajos"])

    def test_matar_una_pausada_desde_la_cli(self):
        a = self.b.lanza("--pesado", "--", "sleep", "60"); t = self.b.espera(lambda e: [t for t in e["trabajos"] if t["est"] == "corre"])[0]
        self.b.pide("PAUSAR " + t["id"]); os.killpg(a.pid, signal.SIGTERM); a.communicate(timeout=4)
        self.b.espera(lambda e: not e["trabajos"], que="no deja nada congelado")

    def test_aprende(self):
        for _ in range(2):
            p = self.b.lanza("--pesado", "--mem", "2000", "--", "bash", "-c", (COME % (420, 1.5)) + " #curva"); p.communicate(timeout=15)
        a = self.b.lanza("--pesado", "--mem", "2000", "--", "bash", "-c", (COME % (420, 9)) + " #curva"); self.b.espera(lambda e: [t for t in e["trabajos"] if t["mem"] > 400])
        self.assertGreaterEqual(self.b.estado()["trabajos"][0]["suele"], 1); os.killpg(a.pid, signal.SIGKILL)

    def cola(self, orden, **env):
        """¿Hace cola esa orden cuando ya hay dos pesadas en marcha?"""
        o = [self.b.lanza("--pesado", "--mem", "100", "--", "sleep", "30") for _ in range(2)]; self.b.espera(lambda e: [t["est"] for t in e["trabajos"]].count("corre") == 2)
        p = self.b.lanza("--cli", "codex", "-c", orden, **env); time.sleep(.6); r = p.poll() is None
        for x in (*o, p): os.killpg(x.pid, signal.SIGKILL) if x.poll() is None else None; x.communicate()
        self.b.espera(lambda e: not e["trabajos"]); return r

    def test_aprende_solo_de_lo_que_acaba_bien(self):
        with open(f"{self.b.dir}/run_tests.py", "w") as f: f.write("import sys; sys.exit(len(sys.argv) - 1)\n")
        for _ in range(3): self.b.lanza("--cli", "codex", "-c", "python3 run_tests.py falla").communicate(timeout=5)
        self.assertTrue(self.cola("python3 run_tests.py"), "fallar enseguida no dice que sea ligera")
        for _ in range(2): self.assertEqual(self.b.lanza("--cli", "codex", "-c", "python3 run_tests.py").wait(5), 0)
        time.sleep(.3); self.assertFalse(self.cola("python3 run_tests.py"), "dos veces bien y sin gastar: ya no hace cola")

    def docker(self, guion):
        os.makedirs(f"{self.b.dir}/bin", exist_ok=True)
        with open(f"{self.b.dir}/bin/docker", "w") as f: f.write("#!/bin/sh\n" + guion + "\n")
        os.chmod(f"{self.b.dir}/bin/docker", 0o755); return dict(PATH=f"{self.b.dir}/bin:{os.environ['PATH']}")

    def test_docker_gasta_fuera_y_no_se_aprende(self):
        env = self.docker("true")
        for _ in range(3): self.b.lanza("--cli", "codex", "-c", "docker build .", **env).communicate(timeout=5)
        self.assertTrue(self.cola("docker build .", **env), "que el cliente gaste poco no significa que construir sea ligero")

    def docker_de_mentira(self, cont, mudo=lambda: False):
        """Contenedores inventados, {id: (nombre, límite, MB)}, y quien contesta por Docker. Devuelve lo que se le va pidiendo."""
        self.b.d.terminate(); self.b.d.wait(5); os.path.exists(f"{self.b.dir}/run/estado.json") and os.unlink(f"{self.b.dir}/run/estado.json"); cgs, sock, pedido = f"{self.b.dir}/cgd", f"{self.b.dir}/docker.sock", []
        for i, (_, _, mb) in cont.items():
            os.makedirs(f"{cgs}/docker-{i}.scope"); open(f"{cgs}/docker-{i}.scope/memory.stat", "w").write(f"anon {mb << 20}\nfile 0\nshmem 0\n"); open(f"{cgs}/docker-{i}.scope/memory.swap.current", "w").write("0\n")
        def sirve():
            while True:
                try: c, _ = s.accept()
                except OSError: return
                q = c.recv(4096).decode().split()[:2]; pedido.append(q); nom, lim, _ = cont[q[1].split("/")[2]]
                if q[0] != "GET": open(f"{self.b.dir}/muerto", "w").close(); c.sendall(b"HTTP/1.0 204 No Content\r\n\r\n")
                elif mudo(): c.sendall(b"HTTP/1.0 500 Internal Server Error\r\n\r\n")
                else: c.sendall(("HTTP/1.0 200 OK\r\n\r\n" + json.dumps({"Name": "/" + nom, "HostConfig": {"Memory": lim}, "Labels": {"com.docker.compose.project": "tienda", "com.docker.compose.service": "backend"}}, separators=(",", ":"))).encode())
                c.close()
        s = socket.socket(socket.AF_UNIX); s.bind(sock); s.listen(8); threading.Thread(target=sirve, daemon=True).start(); self.addCleanup(s.close)
        self.b.env.update(BLAZT_DOCKER=sock, BLAZT_DOCKER_CG=cgs); self.b.guardian(); return pedido

    def test_para_un_contenedor_y_se_lo_dice_a_quien_lo_usa(self):
        id_ = "a" * 64; pedido = self.docker_de_mentira({id_: ("tienda-backend-1", 0, 2000), "b" * 64: ("base-de-datos", 1 << 30, 3000)})
        self.b.espera(lambda e: sorted(k["nombre"] for k in e["contenedores"]) == ["base-de-datos", "tienda-backend-1"], que="sabe cómo se llaman")
        env = self.docker(f"while [ ! -e {self.b.dir}/muerto ]; do sleep .1; done; exit 137")
        p = self.b.lanza("--cli", "claude", "-c", "docker exec tienda-backend-1 pytest -q; : pwd -P", **env); self.b.espera(lambda e: [t for t in e["trabajos"] if t["est"] == "corre"])
        self.b.memoria(600); sal = p.communicate(timeout=8)[0]
        self.assertIn("El contenedor «tienda-backend-1» se ha parado", sal); self.assertIn("solo quedaban 600 MB libres", sal)
        time.sleep(3); self.assertEqual([q for q in pedido if q[0] == "POST"], [["POST", f"/containers/{id_}/kill"]], "el que tiene un límite propio razonable no se toca")

    def test_un_contenedor_protegido_no_se_para_ni_recien_llegado(self):
        """Hasta que Docker no dice cómo se llama, puede ser de los protegidos."""
        with open(f"{self.b.dir}/conf", "a") as f: f.write("proteger = tienda-db-1\n")
        otro = "b" * 64; calla = f"{self.b.dir}/calla"; open(calla, "w").close(); para = lambda: [q for q in pedido if q[0] == "POST"]
        pedido = self.docker_de_mentira({"a" * 64: ("tienda-db-1", 0, 3000), otro: ("tienda-cache-1", 0, 2000)}, lambda: os.path.exists(calla)); self.b.espera(lambda e: len(e["contenedores"]) == 2)
        self.b.memoria(600); time.sleep(4); self.assertEqual(para(), [], "sin saber cuáles son, ninguno"); os.remove(calla)
        self.b.espera(lambda _: para(), que="en cuanto lo sabe, para el que puede"); time.sleep(3); self.assertEqual(para(), [["POST", f"/containers/{otro}/kill"]])

    def test_un_agente_lanza_a_otro(self):
        casa = f"{self.b.dir}/casa"; os.makedirs(f"{casa}/.local/lib/blazt"); os.makedirs(f"{casa}/bin")
        for n in ("blazt-sh", "bashenv.sh"): shutil.copy2(f"{RAIZ}/build/{n}", f"{casa}/.local/lib/blazt/{n}")
        with open(f"{casa}/bin/codex", "w") as f: f.write(f"#!/bin/sh\necho yo $(cat /proc/self/cgroup)\nBASH_ENV={casa}/.local/lib/blazt/bashenv.sh /bin/bash -c 'echo orden $(cat /proc/self/cgroup); bash -c \"echo dentro \\$(cat /proc/self/cgroup)\"'\nexit 0\n")
        with open(f"{casa}/orquesta.sh", "w") as f: f.write(f"{casa}/bin/codex exec hola\necho fin\n")
        os.chmod(f"{casa}/bin/codex", 0o755)
        for orden, yo in ((f"{casa}/bin/codex exec hola", r"/chats/aux-\d+"), (f"sh {casa}/orquesta.sh", r"/trabajos/(t-\w+-\d+)")):
            s = self.b.lanza("--cli", "claude", "-c", orden, HOME=casa).communicate(timeout=6)[0]
            m = re.search(r"^yo 0::\S*" + yo + r"\norden 0::\S*/trabajos/(t-\w+-\d+)\ndentro 0::\S*/trabajos/(t-\w+-\d+)\n", s); self.assertTrue(m, s)
            g = m.groups(); self.assertEqual(g[-1], g[-2], "lo que lanza una orden es parte de ella"); self.assertEqual(len(set(g)), len(g) - 1, "la orden del agente anidado cuenta aparte")

    def test_no_guarda_secretos(self):
        a = self.b.lanza("--pesado", "--", "bash", "-c", "API_TOKEN=supersecreto123 sleep 5"); t = self.b.espera(lambda e: e["trabajos"])[0]
        self.assertNotIn("supersecreto", json.dumps(self.b.estado())); self.assertIn("API_TOKEN=…", t["orden"]); os.killpg(a.pid, signal.SIGKILL)

    def test_sin_sitio(self):
        self.b.memoria(1700)
        p = self.b.lanza("--pesado", "--mem", "2500", "--", "echo", "ejecutada", BLAZT_ESPERA_MAX="3"); s = p.communicate(timeout=8)[0]
        self.assertEqual(p.returncode, 75); self.assertIn("NO se ha ejecutado", s); self.assertNotIn("ejecutada\n", s)


if __name__ == "__main__":
    unittest.main(verbosity=2, warnings="ignore")
