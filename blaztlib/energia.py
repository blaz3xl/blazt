"""Modo de energía de Windows: ahorro, equilibrado o rendimiento. Es el mismo de Configuración › Sistema › Energía, y no pide permisos."""
import ctypes, os, uuid
from .base import L, escribe, lee

PERFILES = {"power-saver": (L("Ahorro", "Power saver"), L("Más lento y con menos calor.", "Slower and cooler.")),
            "balanced": (L("Equilibrado", "Balanced"), L("Acelera cuando hace falta.", "Speeds up when needed.")),
            "performance": (L("Rendimiento", "Performance"), L("Lo más rápido, con más calor.", "As fast as it gets, but hotter."))}
NOMBRES = {"ahorro": "power-saver", "saver": "power-saver", "equilibrado": "balanced", "rendimiento": "performance"}
MODOS = {"power-saver": "961cc777-2547-4f9d-8174-7d86181b8a7a", "balanced": "00000000-0000-0000-0000-000000000000", "performance": "ded574b5-45a0-4f42-8737-46345c09c238"}
try: _pw = ctypes.CDLL("powrprof.dll"); _pw.PowerGetActualOverlayScheme, _pw.PowerSetActiveOverlayScheme
except (OSError, AttributeError): _pw = None
if PRUEBA := os.environ.get("BLAZT_ENERGIA"):                              # un Windows de mentira: el modo es lo que ponga ese archivo
    class _pw:
        def PowerGetActualOverlayScheme(b): b.raw = uuid.UUID(MODOS[lee(PRUEBA).strip()]).bytes_le; return 0
        def PowerSetActiveOverlayScheme(b): g = str(uuid.UUID(bytes_le=b.raw[:16])); escribe(PRUEBA, next(p for p, m in MODOS.items() if m == g)); return 0


def actual():
    """El que hay puesto. "" si este Windows no los tiene."""
    b = ctypes.create_string_buffer(16)
    if not _pw or _pw.PowerGetActualOverlayScheme(b): return ""
    g = str(uuid.UUID(bytes_le=b.raw)); return next((p for p, m in MODOS.items() if m == g), "balanced")


def hay(): return list(PERFILES)


def pon(p):
    """Lo cambia. Devuelve "" o por qué no ha podido."""
    e = _pw.PowerSetActiveOverlayScheme(ctypes.create_string_buffer(uuid.UUID(MODOS[p]).bytes_le, 16)) if _pw else 1
    return "" if not e and actual() == p else L("Windows no deja cambiarlo con este plan de energía", "Windows does not allow it with this power plan")


def _puesto(p): return L("Energía: ", "Power: ") + PERFILES[p][0].lower()


def orden(r):
    """blazt energia [ahorro | equilibrado | rendimiento]"""
    a = actual()
    if not a: print(L("Este ordenador no tiene perfiles de energía.", "This computer has no power profiles.")); return 1
    if not r: print(_puesto(a)); return 0
    p = NOMBRES.get(r[0].lower(), r[0].lower())
    if p not in PERFILES: print(L("Puede ser: ahorro, equilibrado o rendimiento", "It can be: saver, balanced or performance")); return 2
    if mal := pon(p): print(L(f"No ha funcionado: {mal}", f"It did not work: {mal}")); return 1
    print(_puesto(p)); return 0
