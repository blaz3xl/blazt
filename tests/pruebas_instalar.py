#!/usr/bin/python3
"""Instalar y quitar, en una carpeta aparte: ni tu escritorio ni tu instalación intervienen."""
import json, os, shutil, subprocess, sys, tempfile, time, unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ); os.environ["MSYS2_ARG_CONV_EXCL"] = "*"
from blaztlib import windows as w
T = w.posix(w.entorno()["LOCALAPPDATA"]) + "/blazt/pruebas"; os.makedirs(T, exist_ok=True)


class Instalar(unittest.TestCase):
    def setUp(self):
        d = self.d = tempfile.mkdtemp(prefix="blazt-i-", dir=T); self.addCleanup(shutil.rmtree, d, True); [os.makedirs(f"{d}/{x}") for x in ("casa", "mesa")]
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith(("BLAZT", "CLAUDE"))}, "BLAZT_CASA": f"{d}/casa", "BLAZT_SITIO": f"{d}/sitio", "BLAZT_ESCRITORIO": f"{d}/mesa", "BLAZT_TMUX": f"blazt-inst-{os.getpid()}", "BLAZT_SOLO": str(w.de_msys(os.getpid()))}

    def b(self, *a, de=RAIZ): r = subprocess.run([f"{de}/blazt", *a], env=self.env, capture_output=True, text=True); return r.returncode, r.stdout + r.stderr
    def enlace(self):
        q = "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('" + w.nativa(f"{self.d}/mesa/blazt.lnk") + "'); $s.TargetPath; $s.Arguments; $s.IconLocation"
        return subprocess.run(["/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-Command", q], capture_output=True, text=True).stdout.replace("\r", "").split("\n")

    def test_poner_y_quitar(self):
        d = self.d; c, s = self.b("instalar"); self.assertEqual(c, 0, s); self.assertIn("blazt.lnk", s); lib = f"{d}/sitio/lib"
        for f in (f"{lib}/blazt", f"{lib}/blaztlib/panel.py", f"{lib}/integra/telegram.sh", f"{d}/sitio/ventana.conf", f"{d}/casa/.config/blazt/blazt.conf", f"{d}/casa/.local/bin/blazt.cmd", f"{d}/casa/.local/bin/blazt", f"{d}/mesa/blazt.lnk"): self.assertTrue(os.path.exists(f), f)
        prog, args, ico = self.enlace()[:3]; self.assertTrue(os.path.exists(w.posix(prog)) and prog.endswith("mintty.exe"), prog); self.assertIn(f'"{lib}/blazt"', args); self.assertTrue(os.path.exists(w.posix(ico.rsplit(",", 1)[0])), ico)
        r = subprocess.run(["/c/Windows/System32/cmd.exe", "/d", "/c", w.nativa(f"{d}/casa/.local/bin/blazt.cmd"), "help"], env={**self.env, "MSYS2_ARG_CONV_EXCL": "*"}, capture_output=True, text=True); self.assertIn("blazt instalar", r.stdout, r.stderr)
        r = subprocess.run(["/c/Program Files/Git/bin/bash.exe", "-c", f"'{d}/casa/.local/bin/blazt' run -- printf '%s|' /a 'b c'"], env=self.env, capture_output=True, text=True); self.assertEqual(r.stdout, "/a|b c|", r.stderr)

        # otra vez: conserva lo que hayas cambiado
        with open(f"{d}/casa/.config/blazt/blazt.conf", "a") as f: f.write("# mío\n")
        self.assertEqual(self.b("instalar")[0], 0); self.assertTrue(open(f"{d}/casa/.config/blazt/blazt.conf").read().endswith("# mío\n")); self.assertEqual([x for x in os.listdir(lib) if x.endswith((".n", ".v"))], [])
        c, s = self.b("desinstalar", de=lib); self.assertEqual(c, 0, s); self.assertEqual((os.listdir(f"{d}/mesa"), os.listdir(f"{d}/casa/.local/bin"), os.path.exists(lib)), ([], [], False)); self.assertTrue(os.path.exists(f"{d}/casa/.config/blazt/blazt.conf"))

    def test_respeta_lo_ajeno(self):
        os.makedirs(f"{self.d}/casa/.local/bin"); f = f"{self.d}/casa/.local/bin/blazt.cmd"; open(f, "w").write("@echo mio\n"); c, s = self.b("instalar"); self.assertEqual(c, 0, s); self.assertIn("no lo toco", s); self.assertEqual(open(f).read(), "@echo mio\n"); self.b("desinstalar"); self.assertEqual(open(f).read(), "@echo mio\n")

    def test_si_lo_nuevo_no_arranca_no_se_instala(self):
        o = f"{self.d}/roto"; [shutil.copytree(f"{RAIZ}/{n}", f"{o}/{n}") for n in ("blaztlib", "integra")]; shutil.copy2(f"{RAIZ}/blazt", o); open(f"{o}/blaztlib/panel.py", "a").write("\n1 / 0\n")
        c, s = self.b("instalar", de=o); self.assertEqual(c, 1); self.assertIn("ZeroDivisionError", s); self.assertFalse(os.path.exists(f"{self.d}/sitio/lib"))


if __name__ == "__main__": unittest.main(verbosity=2, warnings="ignore")
