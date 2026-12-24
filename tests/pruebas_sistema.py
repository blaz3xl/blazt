#!/usr/bin/env python3
"""El refuerzo del sistema, sin ser root: archivos en una carpeta aparte, órdenes de mentira y una falta de memoria simulada."""
import glob, json, os, re, shutil, subprocess, tempfile, time, unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CRD = "/opt/google/chrome-remote-desktop/chrome-remote-desktop-host"


class Rescate(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="blazt-resc-", dir=f"/run/user/{os.getuid()}"); self.addCleanup(shutil.rmtree, self.d, True)
        os.makedirs(f"{self.d}/pressure")
        for pid, com, exe, cg in ((100, "chrome-remote-d", CRD, "session-c1.scope"), (101, "chrome-remote-d", "/usr/bin/python3.14", "session-c1.scope"), (200, "Xorg", "/usr/lib/xorg/Xorg", "session-c1.scope"), (300, "Xorg", "/usr/lib/xorg/Xorg", "session-2.scope")):
            os.makedirs(f"{self.d}/{pid}"); self.pon(f"{pid}/comm", com + "\n"); self.pon(f"{pid}/cgroup", f"0::/user.slice/user-1000.slice/{cg}\n"); self.pon(f"{pid}/oom_score_adj", "0\n"); os.symlink(exe, f"{self.d}/{pid}/exe")
        self.memoria(8000, 0)
        self.p = subprocess.Popen([f"{RAIZ}/build/blazt-rescate"], env=dict(BLAZT_PROC=self.d, BLAZT_SECO=f"{self.d}/hecho", BLAZT_PRISA="50"), stderr=subprocess.DEVNULL); self.addCleanup(lambda: (self.p.kill(), self.p.wait()))

    def pon(self, f, t):
        with open(f"{self.d}/{f}.n", "w") as x: x.write(t)
        os.replace(f"{self.d}/{f}.n", f"{self.d}/{f}")

    def memoria(self, disp, psi):
        self.pon("meminfo", f"MemTotal: {16000 * 1024} kB\nMemFree: 1 kB\nMemAvailable: {disp * 1024} kB\n"); self.pon("pressure/memory", f"some avg10={psi} avg60=0 avg300=0 total=1\nfull avg10={psi:.2f} avg60=0 avg300=0 total=1\n")

    def hecho(self):
        with open(f"{self.d}/hecho") as f: return [l.split("\t")[1:] for l in f.read().splitlines()]

    def test_protege_el_escritorio_remoto(self):
        time.sleep(.5); self.assertEqual([x[0] for x in self.hecho()], ["protejo el escritorio remoto"] + ["reserva"] * 3); self.assertEqual([x[1] for x in self.hecho()[1:]], ["user.slice", "user-1000.slice", "session-c1.scope"])
        adj = {p: open(f"{self.d}/{p}/oom_score_adj").read().strip() for p in (100, 101, 200, 300)}; self.assertEqual(adj, {100: "-900", 101: "0", 200: "-900", 300: "0"}, "solo el servidor y su pantalla")

    def test_no_se_precipita(self):
        for disp, psi in ((4869, 51), (431, 3), (8000, 0)): self.memoria(disp, psi); time.sleep(1.2)            # una prueba ahogada en su cupo; poca memoria pero sin atasco
        self.memoria(431, 40); time.sleep(.35); self.memoria(8000, 0); time.sleep(.6)                                # un atasco de menos de 30 s
        self.assertIsNone(self.p.poll()); self.assertFalse([x for x in self.hecho() if x[0] == "cierro lo que más gasta"])

    def test_cierra_y_nunca_reinicia(self):
        self.memoria(431, 23); time.sleep(14); self.assertIsNone(self.p.poll(), "tras más de 10 minutos ahogado sigue vigilando"); h = [x for x in self.hecho() if x[0] != "reserva"][1:]
        self.assertGreaterEqual(len(h), 15); self.assertEqual({x[0] for x in h}, {"cierro lo que más gasta"}, "solo cierra programas"); self.assertEqual(h[-1][1], "431 MB libres y 23 % de presión")
        cierres = lambda: sum(x[0] == "cierro lo que más gasta" for x in self.hecho()); self.memoria(8000, 0); time.sleep(.3); n = cierres(); time.sleep(.8); self.assertEqual(cierres(), n, "al recuperarse, para")

    def test_nada_puede_reiniciar(self):
        """Un ordenador encendido y lento es mejor que uno que no vuelve a arrancar."""
        t = "".join(open(f"{RAIZ}/{f}").read() for f in ("src/blazt-rescate.c", "sistema/fortaleza.sh")); self.assertEqual(re.findall(r"tecla\('(.)'\)", t), ["f"]); self.assertNotRegex(t, r"\b(reboot|poweroff|kexec|shutdown|mask)\b")

    def test_sin_root_no_hace_nada(self):
        r = subprocess.run([f"{RAIZ}/build/blazt-rescate"], env={}, capture_output=True, text=True, timeout=5); self.assertEqual(r.returncode, 1); self.assertIn("necesita ser root", r.stderr)


class Fortaleza(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="blazt-fort-", dir=f"/run/user/{os.getuid()}"); self.addCleanup(shutil.rmtree, self.d, True); os.makedirs(f"{self.d}/bin"); os.makedirs(f"{self.d}/r/proc")
        hace = dict(sysctl='[ "$1" = vm.swappiness ] && printf "vm.swappiness = 60\\nvm.page-cluster = 3\\nvm.watermark_scale_factor = 10\\n"\n', fallocate=': > "$3"\n', df='echo Avail Type; cat "$(dirname "$0")/disco"\n')
        self.equipo(16000, "200G ext4")
        for n in ("systemctl", "sysctl", "systemd-tmpfiles", "fallocate", "mkswap", "swapoff", "zramctl", "df"):
            with open(f"{self.d}/bin/{n}", "w") as f: f.write(f'#!/bin/sh\necho {n} "$@" >> {self.d}/ordenes\n{hace.get(n, "")}exit 0\n')
            os.chmod(f"{self.d}/bin/{n}", 0o755)

    def equipo(self, ram, disco):
        with open(f"{self.d}/r/proc/meminfo", "w") as f: f.write(f"MemTotal: {ram * 1024} kB\n")
        with open(f"{self.d}/bin/disco", "w") as f: f.write(disco + "\n")

    def corre(self, *a, sale=0, lengua="es_ES.UTF-8"):
        r = subprocess.run([f"{RAIZ}/sistema/fortaleza.sh", *a], env=dict(os.environ, RAIZ=f"{self.d}/r", BLAZT_STATE=f"{self.d}/estado", LC_ALL=lengua, PATH=f"{self.d}/bin:{os.environ['PATH']}"), capture_output=True, text=True, timeout=30); self.assertEqual((r.returncode, r.stderr), (sale, "")); return r.stdout

    def archivos(self): return sorted(os.path.relpath(f, f"{self.d}/r") for f in glob.glob(f"{self.d}/r/**", recursive=True, include_hidden=True) if os.path.isfile(f) and not f.endswith("/proc/meminfo"))
    def ordenes(self): return open(f"{self.d}/ordenes").read() if os.path.exists(f"{self.d}/ordenes") else ""

    def test_ver_no_toca_nada(self): self.assertIn("No he tocado nada", self.corre("--ver")); self.assertEqual((self.archivos(), re.sub("(?m)^df .*\n", "", self.ordenes())), ([], ""))

    def test_en_ingles(self):
        es, en = self.corre("--ver"), self.corre("--ver", lengua="C.UTF-8"); self.assertEqual(len(es.splitlines()), len(en.splitlines())); self.assertFalse(re.findall(r"[áéíóúñ¿¡«»]", en), en)
        os.makedirs(f"{self.d}/estado"); open(f"{self.d}/estado/idioma", "w").write("es\n"); self.assertEqual(self.corre("--ver", lengua="C.UTF-8"), es, "lo elegido en blazt manda sobre el sistema")

    def test_segun_el_equipo(self):
        for ram, zram, swap in ((16000, 6, 8), (3800, 1, 4), (7900, 3, 4), (64000, 25, 16)): self.equipo(ram, "200G ext4"); s = self.corre("--ver"); self.assertIn(f"comprimida en RAM ({zram} GB)", s); self.assertIn(f"Otros {swap} GB de intercambio", s)
        self.assertNotIn("Chrome Remote Desktop se cae", s, "si no está instalado, no hay nada que arrancar"); self.assertEqual(re.findall(r"(?m)^(\d)\.", s), list("12345"))
        for disco in ("17G ext4", "900G btrfs"): self.equipo(16000, disco); self.assertIn("Sin más intercambio en el disco: harían falta 18 GB", self.corre("--ver"))
        self.corre(); self.assertNotIn("fallocate", self.ordenes()); self.assertIn("enable --now blazt-zram.service blazt-rescate.service", self.ordenes()); self.assertFalse([f for f in self.archivos() if "swap.swap" in f or "remote" in f]); self.corre("--deshacer"); self.assertEqual(self.archivos(), [])

    def test_ida_y_vuelta(self):
        u = f"{self.d}/r/usr/lib/systemd/system"; os.makedirs(u); open(f"{u}/chrome-remote-desktop@.service", "w").close()
        self.corre(); self.corre(); o = self.ordenes(); self.assertEqual(len(self.archivos()), 11, self.archivos()); self.assertEqual((o.count("fallocate -l 8G"), o.count("mkswap")), (1, 1), "repetirlo no rehace el intercambio que está en uso")
        self.assertEqual(os.stat(f"{self.d}/r/var/lib/blazt/swap").st_mode & 0o777, 0o600, "en el intercambio acaba memoria de todos: solo lo lee root"); self.assertIn("enable --now blazt-zram.service var-lib-blazt-swap.swap blazt-rescate.service", o); self.assertNotIn("restart", o, "no toca nada de lo que está en marcha")
        self.corre("--deshacer"); self.assertEqual(self.archivos(), ["usr/lib/systemd/system/chrome-remote-desktop@.service"]); self.assertIn("sysctl -q -p", self.ordenes().splitlines()[-2])

    def test_deshacer_lo_deja_como_estaba(self):
        """Sin intercambio en el disco falta una unidad, y systemctl no haría nada con las demás si se las dieran juntas."""
        t = f"{self.d}/r/sys/kernel/mm/lru_gen/min_ttl_ms"; os.makedirs(os.path.dirname(t)); open(t, "w").write("250\n"); self.equipo(16000, "900G btrfs"); self.corre(); open(t, "w").write("1000\n"); self.corre()
        with open(f"{self.d}/r/var/lib/blazt/rescate.log", "w") as f: f.write("x\n")
        self.corre("--deshacer"); self.assertEqual(open(t).read(), "250\n"); self.assertEqual([l for l in self.ordenes().splitlines() if "disable" in l], [f"systemctl disable --now {u}" for u in ("blazt-rescate.service", "blazt-zram.service", "var-lib-blazt-swap.swap")]); self.assertFalse(os.path.exists(f"{self.d}/r/var/lib/blazt"))

    def test_deshacer_sin_sitio(self):
        """Si lo que hay en el intercambio no cabe en la RAM no se borra nada, y al repetirlo termina: aquí no hay reinicio que lo arregle."""
        self.corre(); antes = self.archivos(); os.makedirs(f"{self.d}/r/run"); quita = f"{self.d}/bin/swapoff"; bien = open(quita).read()
        for f, t in (("proc/swaps", "Filename Type Size Used Priority\n/swap.img file 1 1 -1\n/var/lib/blazt/swap file 1 1 -2\n/dev/zram0 partition 1 1 100\n"), ("run/blazt-zram", "/dev/zram0\n")): open(f"{self.d}/r/{f}", "w").write(t)
        open(quita, "w").write("#!/bin/sh\nexit 1\n"); self.assertIn("repítelo", self.corre("--deshacer", sale=1)); self.assertEqual(self.archivos(), sorted(antes + ["proc/swaps", "run/blazt-zram"]))
        open(quita, "w").write(bien); self.assertIn("Quitado", self.corre("--deshacer")); self.assertEqual(self.archivos(), ["proc/swaps"]); o = self.ordenes(); self.assertIn("swapoff /var/lib/blazt/swap\nswapoff /dev/zram0\nzramctl -r /dev/zram0\n", o); self.assertNotIn("/swap.img", o, "el intercambio de siempre no se toca")

    def test_unidades_validas(self):
        self.corre(); u = f"{self.d}/u"; shutil.copytree(f"{self.d}/r/etc/systemd/system", u); shutil.copy("/usr/lib/systemd/system/chrome-remote-desktop@.service", u) if os.path.exists("/usr/lib/systemd/system/chrome-remote-desktop@.service") else None
        for f in filter(os.path.isfile, glob.glob(f"{u}/*")): t = open(f).read().replace("/usr/local/lib/blazt", f"{self.d}/r/usr/local/lib/blazt"); open(f, "w").write(t)
        for n in ("blazt-rescate.service", "blazt-zram.service", "var-lib-blazt-swap.swap", "chrome-remote-desktop@user.service"):
            if n.startswith("chrome") and not os.path.exists(f"{u}/chrome-remote-desktop@.service"): continue
            r = subprocess.run(["systemd-analyze", "verify", "--man=no", "--generators=no", n], env=dict(os.environ, SYSTEMD_UNIT_PATH=f"{u}:/usr/lib/systemd/system"), capture_output=True, text=True); self.assertFalse([l for l in r.stderr.splitlines() if re.search(r"blazt|chrome-remote", l)], r.stderr)
        self.assertEqual(subprocess.run(["sh", "-n", f"{self.d}/r/usr/local/lib/blazt/zram"]).returncode, 0)


if __name__ == "__main__": unittest.main(verbosity=2, warnings="ignore")
