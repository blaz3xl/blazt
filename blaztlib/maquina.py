"""Uso de cada hilo del procesador y de la gráfica, y temperatura del chip. Solo se mide mientras alguien lo mira."""
import glob, os, time
from .base import lee

PROC, SYS = os.environ.get("BLAZT_PROC") or "/proc", os.environ.get("BLAZT_SYS") or "/sys"


class Chip:
    """La gráfica integrada va dentro del procesador: se usan por separado, pero la temperatura es la misma."""
    def __init__(self):
        self.f_grados = next((os.path.dirname(f) + "/temp1_input" for f in sorted(glob.glob(f"{SYS}/class/hwmon/hwmon*/name")) if lee(f).strip() in ("coretemp", "k10temp")), "")
        self.f_sueno = next(iter(sorted(glob.glob(f"{SYS}/class/drm/card*/gt/gt0/rc6_residency_ms"))), "")       # ms que la gráfica lleva dormida
        self.hilos, self.nucleo, self.gpu, self.grados, self.antes = [], [], None, None, None                    # hilos ordenados por el núcleo al que pertenecen

    def mide(self):
        """Compara con la medida anterior: la primera vez aún no hay porcentajes."""
        ya, v = time.monotonic(), {}; s = lee(self.f_sueno).strip() if self.f_sueno else ""
        for l in lee(f"{PROC}/stat", n=16384).split("\n")[1:]:
            if not l.startswith("cpu"): break
            x = [int(n) for n in l.split()[1:9]]; v[int(l[3:l.index(" ")])] = (sum(x), x[3] + x[4])
        if self.antes:
            t0, s0, v0 = self.antes; pct = lambda libre, todo: max(0, min(100, round(100 - libre * 100 / todo))) if todo > 0 else 0
            if v.keys() != v0.keys() or not self.nucleo:
                self.de = {i: int(lee(f"{SYS}/devices/system/cpu/cpu{i}/topology/core_id").strip() or i) for i in v}; self.orden = sorted(v, key=lambda i: (self.de[i], i))
            self.nucleo = [self.de[i] for i in self.orden]
            self.hilos = [pct(v[i][1] - v0[i][1], v[i][0] - v0[i][0]) if i in v0 else 0 for i in self.orden]
            if s.isdigit() and s0.isdigit(): self.gpu = pct(int(s) - int(s0), (ya - t0) * 1000)
        g = lee(self.f_grados).strip() if self.f_grados else ""
        self.grados = round(int(g) / 1000) if g.isdigit() else None; self.antes = (ya, s, v)
