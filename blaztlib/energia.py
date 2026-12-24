"""Perfil de energía del ordenador: ahorro, equilibrado o rendimiento. Lo cambia power-profiles-daemon, el mismo servicio de los ajustes del escritorio."""
import json, os, pwd, re, subprocess, sys, time
from .base import L, lee
from .maquina import SYS

SERVICIO = os.environ.get("BLAZT_PPD") or "/usr/share/dbus-1/system-services/org.freedesktop.UPower.PowerProfiles.service"
BUS = ("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles", "org.freedesktop.UPower.PowerProfiles")
REGLA = "/etc/polkit-1/rules.d/50-blazt-energia.rules"
PERFILES = {"power-saver": (L("Ahorro", "Power saver"), L("Más lento y con menos calor.", "Slower and cooler.")),
            "balanced": (L("Equilibrado", "Balanced"), L("Acelera cuando hace falta.", "Speeds up when needed.")),
            "performance": (L("Rendimiento", "Performance"), L("Lo más rápido, con más calor.", "As fast as it gets, but hotter."))}
NOMBRES = {"ahorro": "power-saver", "saver": "power-saver", "equilibrado": "balanced", "rendimiento": "performance"}


def actual():
    """El que hay puesto, leído del propio procesador, que no cuesta nada. "" si este ordenador no los tiene."""
    if not os.path.exists(SERVICIO): return ""
    v = (lee(f"{SYS}/devices/system/cpu/cpufreq/policy0/energy_performance_preference") or lee(f"{SYS}/firmware/acpi/platform_profile")).strip()
    return {"performance": "performance", "power": "power-saver", "low-power": "power-saver", "quiet": "power-saver"}.get(v, "balanced") if v else ""


def _bus(*a): return subprocess.run(["busctl", "--system", "--timeout=5", *a], env={**os.environ, "LC_ALL": "C"}, stdin=subprocess.DEVNULL, capture_output=True, text=True)


def hay():
    """Los que admite este ordenador: algunos no tienen «rendimiento»."""
    try: v = [x["Profile"]["data"] for x in json.loads(_bus("--json=short", "get-property", *BUS, "Profiles").stdout)["data"]]
    except (ValueError, KeyError): v = []
    return [p for p in PERFILES if p in v] or list(PERFILES)


def pon(p):
    """Lo cambia. Devuelve "" o por qué no ha podido; «permiso» si lo que falta es eso."""
    r = _bus("set-property", *BUS, "ActiveProfile", "s", p)
    if not r.returncode: return ""
    return "permiso" if re.search("denied|authori[sz]|authenticat", r.stderr, re.I) else r.stderr.strip().rpartition(": ")[2] or L("no contesta", "not answering")


def permiso(p=""):
    """El sistema solo deja cambiarlo a quien está sentado delante, y el escritorio remoto no cuenta. Con tu contraseña y una sola vez, apunta que tú puedes desde cualquier sitio."""
    yo = pwd.getpwuid(os.getuid()).pw_name
    t = "// blazt: " + L(f"deja que {yo} cambie el perfil de energía también desde el escritorio remoto.", f"lets {yo} change the power profile from the remote desktop too.") + f'\npolkit.addRule(function(action, subject) {{\n  if (action.id == "org.freedesktop.UPower.PowerProfiles.switch-profile" && subject.user == {json.dumps(yo)}) return polkit.Result.YES;\n}});\n'
    print(L("Para cambiar el perfil de energía desde el escritorio remoto hace falta tu\ncontraseña, una sola vez.\n", "To change the power profile from the remote desktop your password is\nneeded, just once.\n"), flush=True)
    if subprocess.run(["sudo", "sh", "-c", 'umask 022 && printf %s "$1" >"$2.n" && mv "$2.n" "$2"', "sh", t, REGLA]).returncode: print(L("\nNo se ha dado el permiso; todo sigue como estaba.", "\nThe permission was not given; everything stays as it was.")); return 1
    for i in range(25 if p else 0):                                      # el sistema tarda un momento en enterarse
        if (mal := pon(p)) != "permiso": break
        time.sleep(.2)
    else: mal = "permiso" if p else ""
    print(L("\nPermiso dado.", "\nPermission given.") + (f" {_puesto(p)}" if p and not mal else "")); return 1 if mal else 0


def _puesto(p): return L("Energía: ", "Power: ") + PERFILES[p][0].lower()


def orden(r):
    """blazt energia [ahorro | equilibrado | rendimiento | permiso]"""
    a = actual()
    if not a: print(L("Este ordenador no tiene perfiles de energía.", "This computer has no power profiles.")); return 1
    if not r: print(_puesto(a)); return 0
    if r[0] in ("permiso", "permission"): return permiso(*r[1:2])
    p = NOMBRES.get(r[0].lower(), r[0].lower())
    if p not in PERFILES: print(L("Puede ser: ahorro, equilibrado o rendimiento", "It can be: saver, balanced or performance")); return 2
    mal = pon(p)
    if mal == "permiso" and sys.stdin.isatty(): return permiso(p)
    if mal: print(L("El sistema no deja cambiarlo desde aquí. Dale permiso una vez con: blazt energia permiso", "The system does not allow changing it from here. Give it permission once with: blazt power permission") if mal == "permiso" else L(f"No ha funcionado: {mal}", f"It did not work: {mal}")); return 1
    print(_puesto(p)); return 0
