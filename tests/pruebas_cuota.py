#!/usr/bin/env python3
"""La cuota, lo que hay escrito en un chat y las medidas del chip. Con archivos inventados, en una carpeta aparte."""
import json, os, shutil, sys, tempfile, time, unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASA = tempfile.mkdtemp(prefix="blazt-cuota-", dir=f"/run/user/{os.getuid()}")
os.environ.update(LC_ALL="es_ES.UTF-8", BLAZT_CASA=CASA, BLAZT_STATE=f"{CASA}/estado", BLAZT_RUN=f"{CASA}/run", BLAZT_PROC=f"{CASA}/proc", BLAZT_SYS=f"{CASA}/sys", BLAZT_TMUX="blazt-prueba-cuota"); sys.path.insert(0, f"{RAIZ}/build")
from blaztlib import chats as ch, cuota as cu, energia as en, maquina as mq, terminal as tm

AHORA = int(time.time()); UNO, DOS = "uno@ejemplo.com", "dos@ejemplo.com"


class Cuota(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(CASA, ignore_errors=True); [os.makedirs(f"{CASA}/{d}") for d in (".claude", "estado", "run", "proc", "sys")]
        self.olvida(); cu._act = (-1, "")

    @classmethod
    def tearDownClass(cls): shutil.rmtree(CASA, ignore_errors=True)

    def olvida(self): cu._memo, cu._guardado = None, ("", 0)
    def pon(self, ruta, texto, t=AHORA): os.makedirs(os.path.dirname(f"{CASA}/{ruta}"), exist_ok=True); open(f"{CASA}/{ruta}", "w").write(texto); os.utime(f"{CASA}/{ruta}", (t, t))
    def entra(self, quien, t): self.pon(".claude.json", json.dumps(dict(oauthAccount=dict(emailAddress=quien), knownAccounts=dict(a=dict(emailAddress=UNO), b=dict(emailAddress=DOS))))); self.pon(".claude/.credentials.json", "", t)
    def lectura(self, t, cinco, semana): cu.escribe(cu.MEDIDA, json.dumps({**(cu.lee_json(cu.MEDIDA) or {}), cu.actual(): dict(a=t, uso=dict(cinco=cinco, semana=semana))}))

    def test_cada_cuenta_con_la_suya(self):
        self.entra(UNO, AHORA - 5000); a, b, c, d = AHORA + 3000, AHORA + 90000, AHORA + 17000, AHORA + 200000
        self.lectura(AHORA - 900, (96, a), (40, b)); self.assertEqual(cu.mira()["cuentas"], {UNO: dict(cinco=[96, a], semana=[40, b])})
        m = cu.mira([(AHORA - 800, a, "five_hour")]); self.assertEqual(m["cuentas"][UNO]["cinco"], [100, a], "un chat cortado dice más que la última lectura"); self.assertFalse(cu.libre(m["cuentas"][UNO]))
        self.entra(DOS, AHORA - 600); m = cu.mira([(AHORA - 700, a, "five_hour")]); self.assertEqual((m["actual"], DOS in m["cuentas"]), (DOS, False), "los cortes de antes del cambio no son de la nueva")
        m = cu.mira([(AHORA - 590, a, "five_hour")]); self.assertEqual((m["cuentas"][UNO]["cinco"], DOS in m["cuentas"]), ([100, a], False), "una respuesta que ya iba en camino es de la de antes")
        self.lectura(AHORA - 500, (3, c), (17, d)); m = cu.mira(); self.assertEqual(m["cuentas"][DOS], dict(cinco=[3, c], semana=[17, d]))
        cu.escribe(cu.MEMO, json.dumps(m)); self.olvida(); self.assertEqual(cu.mira(), m, "se recuerda de una vez para otra")
        self.pon(".claude/.credentials.json", "", AHORA - 100); self.assertEqual(cu.mira()["desde"], AHORA - 600, "renovar la sesión no es cambiar de cuenta")

    def test_cuando_se_mira(self):
        a, b = AHORA + 9000, AHORA + 90000; self.assertFalse(cu.toca_mirar(cu.mira()), "sin cuenta no hay nada que mirar"); self.entra(UNO, AHORA - 50000); self.assertTrue(cu.toca_mirar(cu.mira()))
        self.lectura(AHORA - cu.CADA + 60, (97, a), (40, b)); corte = [(AHORA - 800, a, "five_hour")]; m = cu.mira(corte); self.assertFalse(cu.toca_mirar(m)); self.assertFalse(cu.libre(m["cuentas"][UNO]))
        self.lectura(AHORA + 5, (2, a), (1, b)); m = cu.mira(corte); self.assertEqual(m["cuentas"][UNO]["cinco"], [2, a], "si baja antes de su hora, los cortes de antes ya no cuentan"); self.entra(DOS, AHORA + 20); self.assertTrue(cu.toca_mirar(cu.mira()), "al entrar con otra cuenta, otra vez")
        self.assertEqual(cu.ventanas(dict(five_hour=dict(utilization=41.6, resets_at="2030-01-01T00:00:00+00:00"), seven_day=None, otra=3)), dict(cinco=[42, 1893456000]), "lo que la pantalla de uso no diga, no se inventa")
        cu.FUENTES.append(lambda: (AHORA + 50, dict(cinco=[8, a + 700]))); self.addCleanup(cu.FUENTES.pop); self.assertEqual(cu.mira()["cuentas"][DOS]["cinco"], [8, a + 700], "vale la lectura más nueva, venga de donde venga")

    def test_donde_se_mira(self):
        """En una carpeta ya aceptada: en las demás, y siempre en la personal, Claude Code pregunta antes y no se llega a ver la cuota."""
        for d in ("una", "otra", "nueva"): os.makedirs(f"{CASA}/{d}")
        abiertos = []; antes = ch.vivos; ch.vivos = lambda: [dict(cli=c, cwd=d) for c, d in abiertos]; self.addCleanup(setattr, ch, "vivos", antes)
        def fia(*si): self.pon(".claude.json", json.dumps(dict(projects={d: dict(hasTrustDialogAccepted=d in si) for d in (CASA, f"{CASA}/nueva", f"{CASA}/borrada", f"{CASA}/una", f"{CASA}/otra")})))
        self.assertEqual(cu.carpeta_de_fiar(), CASA, "sin ajustes, la personal"); abiertos[:] = [("codex", f"{CASA}/otra"), ("claude", CASA), ("claude", f"{CASA}/nueva")]
        fia(); self.assertEqual(cu.carpeta_de_fiar(), CASA, "sin ninguna aceptada, la de un chat"); fia(CASA, f"{CASA}/borrada", f"{CASA}/una", f"{CASA}/otra"); self.assertEqual(cu.carpeta_de_fiar(), f"{CASA}/una", "ni la personal ni una que ya no existe")
        abiertos.append(("claude", f"{CASA}/otra")); self.assertEqual(cu.carpeta_de_fiar(), f"{CASA}/otra", "mejor la de un chat abierto")

    def test_lo_que_se_lee(self):
        c = dict(cinco=[42, AHORA + 3000], semana=[16, AHORA + 90000]); self.assertEqual((cu.resumen(c), cu.resumen(c, "\n")), ("5 h al 42 % (↻ 50m), semana al 16 % (↻ 1d 1h 0m)", "5 h al 42 % (↻ 50m)\nsemana al 16 % (↻ 1d 1h 0m)")); self.assertEqual(cu.resumen({}), "sin datos de su cuota"); self.assertTrue(cu.libre({}))
        self.assertEqual([cu.falta(time.time() + x) for x in (0, 61, 5300, 5500, 4 * 86400 + 60)], ["0m", "2m", "1h 29m", "1h 32m", "4d 0h 1m"]); self.assertEqual(cu.porciento([100, AHORA - 1]), ("0 %", "")); self.assertEqual(cu.usada([100, AHORA - 1]), 0, "pasada su hora empieza de cero")
        t = time.mktime((*time.localtime(AHORA + 3 * 86400)[:3], 1, 5, 0, 0, 0, -1)); dia = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")[time.localtime(t).tm_wday]
        self.assertEqual((cu.cuando(t), cu.hasta(t), cu.resumen(dict(c, semana=[100, t]))), (f"{dia} 1:05", f"el {dia} a la 1:05", f"sin cuota hasta el {dia} a la 1:05 (↻ {cu.falta(t)})")); self.assertEqual(cu.alas(t), f"el {dia} a la 1:05"); self.assertRegex(cu.cuando(AHORA + 9 * 86400), r"^\d+ [a-z]{3}$")
        self.assertEqual([cu.momento(x) for x in ("45", "25:00", "luego", "0m")], [0] * 4); self.assertAlmostEqual(cu.momento("45", True), time.time() + 2700, delta=5); self.assertAlmostEqual(cu.momento("2 h"), time.time() + 7200, delta=5); x = time.localtime(cu.momento("1:10pm")); self.assertEqual((x.tm_hour, x.tm_min), (13, 10)); self.assertTrue(0 < cu.momento("13:10") - time.time() <= 86400 + 3600)
        for h, que in ((1, "la 1:00"), (18, "las 18:00")): self.assertTrue(cu.hasta(time.mktime((2020, 1, 1, h, 0, 0, 0, 0, -1))).endswith(que))

    def test_lo_que_hay_escrito(self):
        g = "\x1b[38;5;248m❯\xa0\x1b[39m"
        for linea, sale in ((g, ""), (g + "hola que tal", "hola que tal"), (g + "\x1b[7mT\x1b[0;2mry \"arregla\"\x1b[0m", ""), (g + "\x1b[2mTry algo\x1b[22m", ""), (g + "\x1b[38;5;2mverde\x1b[39m", "verde"), ("  ❯ 1. Stop and wait", "1. Stop and wait"), ("\x1b[38;2;2;7;2m❯\x1b[0m \x1b[7m \x1b[0m", ""), ("nada", None)):
            self.assertEqual(tm.escrito(f"antes\n{linea}\nfin"), sale, repr(linea))

    def test_chip(self):
        def cpu(*v): self.pon("proc/stat", "cpu 1 1 1 1 1 1 1 1 0 0\n" + "".join(f"cpu{i} {u} 0 0 {l} 0 0 0 0 0 0\n" for i, u, l in v) + "intr 5\n")
        for i, n in ((0, 0), (1, 1), (2, 0), (3, 1)): self.pon(f"sys/devices/system/cpu/cpu{i}/topology/core_id", f"{n}\n")
        self.pon("sys/class/hwmon/hwmon0/name", "nvme\n"); self.pon("sys/class/hwmon/hwmon1/name", "coretemp\n"); self.pon("sys/class/hwmon/hwmon1/temp1_input", "76400\n"); self.pon("sys/class/drm/card1/gt/gt0/rc6_residency_ms", "1000\n")
        cpu((0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)); c = mq.Chip(); c.mide(); self.assertEqual((c.hilos, c.gpu, c.grados), ([], None, 76))
        cpu((0, 100, 0), (1, 25, 75), (2, 50, 50), (3, 0, 100)); c.antes = (c.antes[0] - 10, *c.antes[1:]); t = 1000 + 7500; self.pon("sys/class/drm/card1/gt/gt0/rc6_residency_ms", f"{t}\n"); c.mide()
        self.assertEqual((c.nucleo, c.hilos), ([0, 0, 1, 1], [100, 50, 25, 0]), "los hilos de un mismo núcleo van juntos"); self.assertIn(c.gpu, (25, 26))
        cpu((0, 100, 100), (1, 25, 175)); c.mide(); self.assertEqual(c.hilos, [0, 0], "si se apagan hilos, no se rompe")
        shutil.rmtree(f"{CASA}/sys"); c = mq.Chip(); c.mide(); c.mide(); self.assertEqual((c.gpu, c.grados, len(c.hilos)), (None, None, 2), "sin sensores enseña lo que hay")

    def test_energia(self):
        f = "sys/devices/system/cpu/cpufreq/policy0/energy_performance_preference"; en.SERVICIO = f"{CASA}/servicio"; self.pon(f, "power\n"); self.assertEqual(en.actual(), "", "sin el servicio que los cambia, no hay botón"); self.pon("servicio", "")
        for v, p in (("performance", "performance"), ("balance_performance", "balanced"), ("balance_power", "balanced"), ("default", "balanced"), ("power", "power-saver")): self.pon(f, v + "\n"); self.assertEqual(en.actual(), p, v)
        os.remove(f"{CASA}/{f}"); self.assertEqual(en.actual(), ""); self.pon("sys/firmware/acpi/platform_profile", "low-power\n"); self.assertEqual(en.actual(), "power-saver", "otros ordenadores lo dicen en otro sitio")
        antes = os.environ["PATH"]; os.environ["PATH"] = f"{CASA}/bin:{antes}"; self.addCleanup(os.environ.update, PATH=antes)
        def bus(t): self.pon("bin/busctl", "#!/bin/sh\n" + t); os.chmod(f"{CASA}/bin/busctl", 0o755)
        perfil = lambda n: '{"Profile":{"type":"s","data":"' + n + '"}}'; bus("echo '{\"type\":\"aa{sv}\",\"data\":[" + perfil("power-saver") + "," + perfil("balanced") + "]}'\n"); self.assertEqual(en.hay(), ["power-saver", "balanced"], "solo los que tiene este ordenador"); self.assertEqual(en.pon("balanced"), "")
        bus("echo 'Failed to set property ActiveProfile on interface x: Access denied' >&2; exit 1\n"); self.assertEqual(en.pon("balanced"), "permiso"); self.assertEqual(en.hay(), list(en.PERFILES)); bus("echo 'Failed to set property ActiveProfile on interface x: Connection timed out' >&2; exit 1\n"); self.assertEqual(en.pon("balanced"), "Connection timed out")


if __name__ == "__main__": unittest.main(verbosity=2, warnings="ignore")
