#!/usr/bin/env python3
"""Ensayo con memoria de verdad: comprueba que el guardián pausa, reanuda y para a tiempo. Usa un cgroup propio y márgenes altos."""
import os, re, signal, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pruebas as p

def libre(): return int(re.search(r"MemAvailable:\s+(\d+)", open("/proc/meminfo").read()).group(1)) // 1024
def presion(): return float(re.search(r"full avg10=([\d.]+)", open("/proc/pressure/memory").read()).group(1))

class Real(p.Banco):
    def __init__(self, conf, **env):
        super().__init__(conf)
        self.d.terminate(); self.d.wait(5)
        self.env.pop("BLAZT_PROC"); self.env.update(BLAZT_SOLO_PROPIO="1", **env)
        self.guardian()

GLOTON = "import time,sys\nx=[]\nfor i in range(%d):\n  x.append(b'x'*(50<<20)); time.sleep(%s)\ntime.sleep(%s); print('terminado')"

class Mira(threading.Thread):
    def __init__(self): super().__init__(daemon=True); self.min, self.psi, self.fin = 10**6, 0, False
    def run(self):
        while not self.fin: self.min = min(self.min, libre()); self.psi = max(self.psi, presion()); time.sleep(.05)

base = libre()
if base < 9000: sys.exit(f"Hace falta la máquina tranquila (hay {base} MB libres)")
print(f"libres al empezar: {base} MB")

print("\n1) dos pruebas que crecen: la segunda se pausa, la primera acaba, la segunda sigue y se para al pasarse")
b = Real(f"reserva_mb={base-1500}\npausa_mb={base-3000}\nparada_mb={base-4500}\nmax_pesados=3\n")
try:
    m = Mira(); m.start(); t0 = time.time()
    a = b.lanza("--pesado", "--mem", "300", "--", "python3", "-c", GLOTON % (30, .02, 9)); time.sleep(1.5)
    c = b.lanza("--cli", "claude", "--pesado", "--mem", "300", "--", "python3", "-c", GLOTON % (120, .12, 5))
    sa = a.communicate(timeout=60)[0]; print("  primera:", a.returncode, repr(sa), f"{time.time()-t0:.1f} s")
    sc = c.communicate(timeout=120)[0]; m.fin = True
    print("  segunda:", c.returncode, f"{time.time()-t0:.1f} s"); print("   |" + sc.rstrip().replace("\n", "\n   |"))
    print(f"  mínimo libre {m.min} MB; presión máxima {m.psi} %")
finally: b.cierra()

time.sleep(2)
print("\n2) una sola prueba que se dispara a toda velocidad, con los márgenes de serie")
b = Real("")
try:
    m = Mira(); m.start(); t0 = time.time()
    a = b.lanza("--pesado", "--", "python3", "-c", GLOTON % (400, 0, 5)); s = a.communicate(timeout=120)[0]; m.fin = True
    print("  acaba con", a.returncode, f"en {time.time()-t0:.1f} s"); print("   |" + s.rstrip().replace("\n", "\n   |"))
    print(f"  mínimo libre {m.min} MB; presión máxima {m.psi} %")
finally: b.cierra()
print("\nlibres al acabar:", libre(), "MB")
