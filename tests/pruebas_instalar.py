#!/usr/bin/env python3
"""Instalar y quitar, en una carpeta de usuario inventada y con un systemctl de mentira."""
import json, os, shutil, subprocess, tempfile, time, tomllib, unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AJUSTES = '{\n  "model": "opus",\n  "env": {\n    "OTRA": "sí"\n  },\n  "permissions": {\n    "allow": [\n      "Bash(ls:*)"\n    ]\n  }\n}'
CODEX = 'model = "gpt"\n\n# mi comentario\n[projects."/x y"]\ntrust_level = "trusted"\n'


class Instalar(unittest.TestCase):
    def setUp(self):
        self.c = tempfile.mkdtemp(prefix="blazt-inst-", dir=f"/run/user/{os.getuid()}"); self.addCleanup(shutil.rmtree, self.c, True)
        for d in (".claude", ".codex", ".config/opencode", "bin", "run"): os.makedirs(f"{self.c}/{d}")
        self.arranca(True); self.pon(AJUSTES, CODEX)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("BLAZT", "CLAUDE", "CODEX")) and k != "BASH_ENV"}
        self.env.update(LC_ALL="es_ES.UTF-8", HOME=self.c, BLAZT_CASA=self.c, BLAZT_RUN=f"{self.c}/run", BLAZT_TMUX="blazt-prueba-inst", PATH=f"{self.c}/bin:{os.environ['PATH']}")

    def arranca(self, si):
        with open(f"{self.c}/bin/systemctl", "w") as f:
            f.write(f'#!/bin/sh\necho "$@" >> {self.c}/ordenes\n' + (f'mkdir -p {self.c}/run; case "$2 $3" in *"start blaztd"*) printf \'{{"v":1,"hora":%s}}\' $(date +%s) > {self.c}/run/estado.json;; esac\nexit 0\n' if si else '[ "$2" = restart ] && exit 1\nexit 0\n'))
        os.chmod(f"{self.c}/bin/systemctl", 0o755)

    def pon(self, ajustes, codex):
        with open(f"{self.c}/.claude/settings.json", "w") as f: f.write(ajustes)
        with open(f"{self.c}/.codex/config.toml", "w") as f: f.write(codex)

    def lee(self, r):
        with open(f"{self.c}/{r}") as f: return f.read()

    def blazt(self, o):
        r = subprocess.run([f"{RAIZ}/build/blazt", o], env=self.env, capture_output=True, text=True, timeout=30); self.assertEqual(r.stderr, ""); return r.stdout

    def test_ida_y_vuelta(self):
        s = self.blazt("instalar"); self.assertEqual(s.count(": listo"), 3, s)
        pref = f"{self.c}/.local/lib/blazt/blazt-sh"
        self.assertEqual(json.loads(self.lee(".claude/settings.json"))["env"], {"OTRA": "sí", "CLAUDE_CODE_SHELL_PREFIX": pref})
        self.assertEqual(tomllib.loads(self.lee(".codex/config.toml"))["shell_environment_policy"]["set"]["BASH_ENV"], f"{self.c}/.local/lib/blazt/bashenv.sh"); self.assertIn("# mi comentario", self.lee(".codex/config.toml"))
        self.assertTrue(os.path.exists(f"{self.c}/.config/opencode/plugins/blazt.js")); self.assertTrue(os.access(f"{self.c}/.local/bin/blazt", os.X_OK))
        self.assertIn(f"registrar = {self.c}/.local/lib/blazt/blazt\n", self.lee(".config/blazt/blazt.conf"))
        copias = [f for d in os.listdir(f"{self.c}/.local/state/blazt/copias") for f in os.listdir(f"{self.c}/.local/state/blazt/copias/{d}")]; self.assertEqual(sorted(copias), ["claude_settings.json", "codex_config.toml"])
        self.assertEqual(self.blazt("instalar").count("ya estaba"), 3)
        self.assertEqual([l for l in self.lee("ordenes").splitlines() if "start blaztd" in l], ["--user restart blaztd.service", "--user start blaztd.service"], "si el guardián no ha cambiado, no se reinicia: soltaría de golpe lo que hay en cola")
        with open(f"{self.c}/.local/lib/blazt/blaztd", "ab") as f: f.write(b"viejo")
        with open(f"{self.c}/run/estado.json", "w") as f: json.dump(dict(v=1, hora=int(time.time()), trabajos=[dict(est="corre"), dict(est="pausa")]), f)
        self.assertIn("El guardián nuevo entrará solo", self.blazt("instalar")); self.assertEqual(self.lee("ordenes").count("restart blaztd"), 1, "si ha cambiado pero hay algo esperando, todavía no"); self.assertTrue(os.path.exists(f"{self.c}/.local/state/blazt/relevo"))
        with open(f"{self.c}/.local/lib/blazt/blaztd", "ab") as f: f.write(b"viejo")
        with open(f"{self.c}/run/estado.json", "w") as f: json.dump(dict(v=1, hora=int(time.time()), trabajos=[dict(est="corre")]), f)
        self.blazt("instalar"); self.assertEqual(self.lee("ordenes").count("restart blaztd"), 2, "si no espera nadie, sí")
        self.assertEqual(self.blazt("desinstalar").count(": quitado"), 3)
        self.assertEqual((self.lee(".claude/settings.json"), self.lee(".codex/config.toml")), (AJUSTES, CODEX))
        self.assertEqual(sorted(os.listdir(f"{self.c}/.local/lib/blazt")), ["bashenv.sh", "blazt-sh"]); self.assertFalse(os.path.lexists(f"{self.c}/.local/bin/blazt"))
        self.assertEqual(os.listdir(f"{self.c}/.config/systemd/user"), []); self.assertEqual(os.listdir(f"{self.c}/.config/opencode/plugins"), [])
        for orden in ([pref, "echo sigue"], ["/bin/bash", "-c", "echo sigue"]):       # un chat que aún no se ha cerrado
            self.assertEqual(subprocess.run(orden, env=dict(self.env, BASH_ENV=f"{self.c}/.local/lib/blazt/bashenv.sh"), capture_output=True, text=True, timeout=5).stdout, "sigue\n")

    def test_si_lo_nuevo_no_arranca_no_toca_nada(self):
        """Un fallo en el panel no puede llegar a los chats que están en marcha."""
        self.blazt("instalar"); f = ".local/lib/blazt/blaztlib/panel.py"; antes = self.lee(f); b = f"{self.c}/nuevo"; shutil.copytree(f"{RAIZ}/build", b, symlinks=True)
        with open(f"{b}/blaztlib/panel.py", "a") as x: x.write("\n[x for x in (y := [1])]\n")
        r = subprocess.run([f"{b}/blazt", "instalar"], env=self.env, capture_output=True, text=True, timeout=30); self.assertEqual((r.returncode, r.stderr), (1, "")); self.assertIn("No instalo nada", r.stdout); self.assertIn("SyntaxError", r.stdout); self.assertEqual(self.lee(f), antes)

    def test_lo_que_codex_escribe_entre_las_marcas_se_queda(self):
        self.blazt("instalar"); f = f"{self.c}/.codex/config.toml"; t = self.lee(".codex/config.toml"); fin = "# <<< blazt\n"; self.assertTrue(t.endswith(fin)); env = lambda t: tomllib.loads(t).get("shell_environment_policy", {}).get("set", {}).get("BASH_ENV", "")
        suyo = '\n[mcp_servers.x]\ncommand = "y"\n\n# otro comentario\n[projects."/z"]\ntrust_level = "trusted"\n'; open(f, "w").write(t[:-len(fin)] + suyo + fin)
        for _ in range(2): self.assertIn("Codex: ", self.blazt("instalar")); t = self.lee(".codex/config.toml"); self.assertIn(suyo.strip(), t); self.assertEqual(t.count("BASH_ENV"), 1); self.assertIn("bashenv.sh", env(t))
        self.blazt("desinstalar"); t = self.lee(".codex/config.toml"); self.assertEqual(tomllib.loads(t), tomllib.loads(CODEX + suyo)); self.assertNotIn("blazt", t); self.assertIn("# otro comentario", t)
        self.pon(AJUSTES, "a = [\n"); self.assertIn("la dejo como está", self.blazt("instalar")); self.assertEqual(self.lee(".codex/config.toml"), "a = [\n", "si no se entiende, ni tocarlo")

    def test_con_el_tmux_del_sistema(self):
        """Si no hay uno propio usa el del sistema, y si tampoco lo hay no instala nada."""
        b = f"{self.c}/nuevo"; shutil.copytree(f"{RAIZ}/build", b, symlinks=True, ignore=shutil.ignore_patterns("tmux"))
        def instala(v):
            with open(f"{self.c}/bin/tmux", "w") as f: f.write(f'#!/bin/sh\n[ "$1" = -V ] && {v}\nexit 1\n')
            os.chmod(f"{self.c}/bin/tmux", 0o755); r = subprocess.run([f"{b}/blazt", "instalar"], env=self.env, capture_output=True, text=True, timeout=30); self.assertEqual(r.stderr, ""); return r.returncode, r.stdout
        c, s = instala("exit 127"); self.assertEqual(c, 1); self.assertIn("Falta tmux", s); self.assertEqual(self.lee(".claude/settings.json"), AJUSTES); self.assertFalse(os.path.exists(f"{self.c}/.local/lib/blazt"))
        c, s = instala("echo tmux 3.4 && exit"); self.assertEqual(c, 0, s); self.assertIn("el tuyo es anterior", s); self.assertEqual(s.count(": listo"), 3, s); self.assertFalse(os.path.exists(f"{self.c}/.local/lib/blazt/tmux"))
        for v in ("3.6a", "next-3.8", "master"): self.assertNotIn("anterior", instala(f"echo tmux {v} && exit")[1], v)

    def test_respeta_lo_que_ya_habia(self):
        tabla = 'model = "gpt"\n\n[shell_environment_policy.set]\nA = "1"\n\n[otra]\nb = 2\n'
        self.pon('{\n  "env": {\n    "CLAUDE_CODE_SHELL_PREFIX": "/otro"\n  }\n}\n', tabla)
        self.assertIn("ya usaba otro envoltorio (/otro)", self.blazt("instalar"))
        self.assertEqual(sorted(tomllib.loads(self.lee(".codex/config.toml"))["shell_environment_policy"]["set"]), ["A", "BASH_ENV"])
        self.blazt("desinstalar"); self.assertEqual(self.lee(".codex/config.toml"), tabla); self.assertIn('"/otro"', self.lee(".claude/settings.json"))
        for t in ('[shell_environment_policy]\nset = { A = "1" }\n', '[shell_environment_policy.set]\nBASH_ENV = "/mio"\n'):
            self.pon("{}", t); self.blazt("instalar"); self.assertEqual(self.lee(".codex/config.toml"), t)
        self.assertIn("CLAUDE_CODE_SHELL_PREFIX", self.lee(".claude/settings.json")); self.blazt("desinstalar"); self.assertEqual(json.loads(self.lee(".claude/settings.json")), {})

    def test_si_el_guardian_no_arranca_no_conecta_nada(self):
        self.arranca(False); self.assertIn("no conecto las CLI", self.blazt("instalar"))
        self.assertEqual((self.lee(".claude/settings.json"), self.lee(".codex/config.toml")), (AJUSTES, CODEX)); self.assertFalse(os.path.exists(f"{self.c}/.config/opencode/plugins"))


if __name__ == "__main__":
    unittest.main(verbosity=2, warnings="ignore")
