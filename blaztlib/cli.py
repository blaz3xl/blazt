"""Órdenes de blazt."""
import os, re, subprocess, sys, time
from .base import BLAZT, CASA, ESTADO, IDIOMA, L, RESCATE, RUN, SH, dura, escribe, extra, guardian, lee, pal, pide, tam

USO = L("""blazt                            abre la terminal con todos los chats
blazt estado                     procesador, memoria, cuota y pruebas en marcha
blazt continua [hora] [chats]    dice «Continue» a los chats parados, ya o a esa hora (13:10, 45m)
blazt telegram [no|avisa|todo]   nada, solo avisos o las conversaciones enteras por Telegram
blazt chats                      chats abiertos y dormidos
blazt abrir <número o texto>     abre uno aquí mismo, sin la terminal de blazt
blazt historial [cuántos]        conversaciones anteriores
blazt run [--mem MB] -- orden…   lanza algo pesado esperando su turno
blazt pausa | sigue | para <id>  actúa sobre una prueba (el id sale en «estado»)
blazt eventos [cuántos]          lo que ha ido haciendo el guardián
blazt energia [perfil]           ahorro, equilibrado o rendimiento
blazt idioma [es|en]             español o inglés
blazt instalar | desinstalar | comprobar""", """blazt                             opens the terminal with all your chats
blazt status                      processor, memory, quota and running tests
blazt continue [time] [chats]     says “Continue” to the stopped chats, now or at that time (13:10, 45m)
blazt telegram [off|alerts|all]   nothing, alerts only or full conversations on Telegram
blazt chats                       open and sleeping chats
blazt open <number or text>       opens one right here, without the blazt terminal
blazt history [how many]          earlier conversations
blazt run [--mem MB] -- command…  runs something heavy when its turn comes
blazt pause | resume | stop <id>  acts on a test (the id is in “status”)
blazt events [how many]           what the guardian has been doing
blazt power [profile]             saver, balanced or performance
blazt language [es|en]            español or English
blazt install | uninstall | check""")
# Los nombres ingleses valen siempre, esté blazt en el idioma que esté.
INGLES = {"continue": "continua", "open": "abrir", "history": "historial", "pause": "pausa", "resume": "sigue", "stop": "para", "events": "eventos",
          "power": "energia", "language": "idioma", "install": "instalar", "uninstall": "desinstalar", "check": "comprobar"}
ORDENES = {}                                                                         # las que añada tu extra.py: {nombre: función que recibe el resto}
SOLAS = ("registrar", "run", "_inicio", "_copia", "_pega", "_enlace", "_examina")     # estas no lo necesitan, y tienen que ir rápido


def estado():
    g = guardian()
    if not g: print(L("El guardián no está en marcha. Mira por qué con: blazt comprobar", "The guardian is not running. See why with: blazt check")); return 1
    from . import cuota as cu, energia as en, maquina as mq
    h = mq.Chip(); h.mide(); time.sleep(.5); h.mide(); m = cu.mira()
    if h.hilos: print(L(f"Procesador: {sum(h.hilos) // len(h.hilos)} % ({len(set(h.nucleo))} núcleos, {len(h.hilos)} hilos: {' '.join(map(str, h.hilos))})", f"Processor: {sum(h.hilos) // len(h.hilos)}% ({len(set(h.nucleo))} cores, {len(h.hilos)} threads: {' '.join(map(str, h.hilos))})") + (L(f", gráfica {h.gpu} %", f", graphics {h.gpu}%") if h.gpu is not None else "") + (f", {h.grados} °C" if h.grados else "") + (L(f", perfil {en.PERFILES[p][0].lower()}", f", {en.PERFILES[p][0].lower()} profile") if (p := en.actual()) else "") + ".")
    if m["actual"]: print(L(f"Cuenta: {cu.dice(m, m['actual'])}.", f"Account: {cu.dice(m, m['actual'])}."))
    print(L(f"Memoria: {tam(g['disp'])} libres de {tam(g['total'])}, {g['nivel_txt']}. Intercambio usado: {tam(g['swap_t'] - g['swap_l'])} de {tam(g['swap_t'])}.", f"Memory: {tam(g['disp'])} free of {tam(g['total'])}, {g['nivel_txt']}. Swap used: {tam(g['swap_t'] - g['swap_l'])} of {tam(g['swap_t'])}.") + (L(f" /tmp ocupa {tam(g['tmp'])} de memoria.", f" /tmp is using {tam(g['tmp'])} of memory.") if g["tmp"] >= 500 else ""))
    v = [t for t in g["trabajos"] if t["tipo"] == 2 or t["mem"] >= 100 or t["est"] in ("cola", "pausa")]
    print(L("Pruebas:", "Tests:") if v else L("Ninguna prueba en marcha.", "No tests running."))
    for t in v: print(f"  {pal(t['est']):9}{pal(t['clase']):13}{t['proy'][:20]:21}{tam(t['mem']):>8}{dura(t['seg']):>12}  {t['cli']:9} {t['id']}  {t['orden'][:70]}")
    for k in sorted(g["contenedores"], key=lambda k: -k["mem"])[:4]:
        if k["mem"] >= 200: print(f"  Docker  {k['nombre'][:32]:33}{tam(k['mem']):>8}" + ("" if k["limite"] else L("  sin límite", "  no limit")))
    return 0


def lista():
    from . import chats as ch
    v = {x["clave"]: x for x in ch.vivos()}
    r = [{**c, **v.pop(c["clave"], {})} for c in ch.todos() if c["estado"] != "cerrado" or c["clave"] in v]
    return r + list(v.values())


def chats():
    N = {"trabaja": L("trabajando", "working"), "pregunta": L("te pregunta", "asks you"), "libre": L("en espera", "idle"), "cuota": L("sin cuota", "no quota")}
    r = lista()
    for i, c in enumerate(r, 1): print(f"{i:2}  {N.get(c.get('est'), L('dormido', 'asleep')):12}{os.path.basename(c['cwd'])[:20]:21}{c['cli']:9} {(c.get('titulo') or c.get('nota') or '')[:70]}")
    if not r: print(L("No hay chats abiertos ni dormidos.", "No open or sleeping chats."))
    return 0


def continua(r):
    """blazt continua [13:10 | 45m | 2h] [chats, por su número en «blazt chats» o por su nombre]"""
    from . import continua as co, cuota as cu
    t = cu.momento(r[0]) if r and re.search("[:.hm]", r[0]) else 0; r = r[1:] if t else r; v, q = lista(), []
    for x in r:
        e = v[int(x) - 1:int(x)] if x.isdigit() and 0 < int(x) <= len(v) else [c for c in v if x == c["clave"] or x.lower() in f"{c['cwd']} {c.get('titulo', '')}".lower()][:1]
        if not e: print(L(f"No encuentro el chat «{x}». Los tienes en: blazt chats", f"I can't find the chat “{x}”. They are in: blazt chats")); return 1
        q += e
    if not t: return co.continua([c["clave"] for c in q])
    q = q or [c for c in v if c.get("est") == "cuota"]
    if not q: print(L("No hay ningún chat parado por la cuota. Di a cuáles: blazt continua 13:10 1 3", "No chat is stopped by the quota. Say which ones: blazt continue 13:10 1 3")); return 1
    co.planea(q, t); print(L(f"«Continue» a {len(q)} chat{'s' * (len(q) > 1)} {cu.alas(t)}. Si entonces no hay cuota, cuando vuelva.", f"“Continue” to {len(q)} chat{'s' * (len(q) > 1)} {cu.alas(t)}. If there is no quota by then, when it is back.")); return 0


def historial(n):
    from . import chats as ch
    for c in ch.recientes(n): print(f"{time.strftime('%d/%m %H:%M', time.localtime(c['visto']))}  {c['cli']:9}{os.path.basename(c['cwd'])[:20]:21}{' '.join(c['titulo'].split())[:70]}  {c['id']}")
    return 0


def abrir(q):
    from . import chats as ch
    r = lista(); c = r[int(q) - 1] if q.isdigit() and 0 < int(q) <= len(r) else None
    if not c:
        t = q.lower(); r = [x for x in r + ch.recientes(60, {x["clave"] for x in r}) if t in f"{x['id']} {x['cwd']} {x.get('titulo', '')}".lower()]
        if not r: print(L("No encuentro ningún chat así.", "I can't find a chat like that.")); return 1
        c = r[0]
    if c.get("est"): print(L("Ese chat ya está abierto.", "That chat is already open.")); return 1
    print(L(f"{ch.NOMBRE[c['cli']]} en {c['cwd']}: {c.get('titulo', '')}", f"{ch.NOMBRE[c['cli']]}  in {c['cwd']}: {c.get('titulo', '')}")); os.chdir(c["cwd"])
    os.execv(SH, [SH, "--chat", c["clave"], "--", *ch.orden(c)])


def barre_tmp():
    """Una vez al día, borra lo que las pruebas dejaron hace más de 3 días en su propia carpeta temporal del disco."""
    m = f"{ESTADO}/barrido"
    if os.path.exists(m) and time.time() - os.path.getmtime(m) < 86400: return
    open(m, "w").close(); subprocess.run(["systemd-tmpfiles", "--user", "--clean", "-"], input=f"d /var/tmp/blazt-{os.getuid()} 0700 - - 3d\n", text=True, stderr=subprocess.DEVNULL)


def idioma(r):
    """blazt idioma [es | en]"""
    v = {"es": "es", "sp": "es", "en": "en", "in": "en"}.get(r[0].lower()[:2]) if r else ""
    if not v: print(L("Español. Para ponerlo en inglés: blazt idioma en", "English. To have it in Spanish: blazt language es")); return 2 * bool(r)
    escribe(IDIOMA, v + "\n"); pide("IDIOMA"); print({"es": "Idioma: español", "en": "Language: English"}[v], flush=True)
    os.execv(BLAZT, [BLAZT, "_recarga"])                                       # otro proceso, que ya nace con los textos en el nuevo


def main(a):
    o, r = (a[0], a[1:]) if a else ("", [])
    mal = "" if o in SOLAS else extra()
    if o == "_panel": from .panel import main as p; return p(mal)
    if mal: print(L(f"Tu extra.py falla y sigo sin él: {mal}", f"Your extra.py fails, so I go on without it: {mal}"), file=sys.stderr)
    o = INGLES.get(o, o)
    if o in ORDENES: return ORDENES[o](r)
    if o == "": from .terminal import abre; return abre()
    if o == "registrar": from . import chats as ch; ch.importa(); ch.registra(); barre_tmp(); return 0
    if o == "_inicio": from .terminal import inicio; return inicio()
    if o == "_copia": from .terminal import copia; return copia()
    if o == "_pega" and r: from .terminal import pega; return pega(r[0])
    if o == "_enlace": from .terminal import enlace; return enlace()
    if o == "_examina": from .terminal import examina; return examina()
    if o == "_recarga": from .terminal import recarga; return recarga()
    if o == "_uso": from .cuota import mira_uso; return mira_uso()
    if o == "telegram":
        from . import continua as co, telegram as tg
        s = {"send": "envia", "connect": "conecta", "guide": "guia"}.get(r[0], r[0]) if r else ""
        return tg.dice(r[1:]) if s == "envia" else tg.conecta() if s == "conecta" else tg.guia() if s == "guia" else co.aparte(tg.pon, r)
    if o in ("_dice", "_avisa"): from . import telegram as tg; return getattr(tg, o[1:])(r)
    if o in ("_llega", "_hilos"): from . import telegram as tg; return getattr(tg, o[1:])()
    if o == "continua": from .continua import aparte; return aparte(continua, r)
    if o in ("estado", "status"): return estado()
    if o == "energia": from .energia import orden; return orden(r)
    if o == "idioma": return idioma(r)
    if o == "chats": return chats()
    if o == "historial": return historial(int(r[0]) if r and r[0].isdigit() else 20)
    if o == "abrir" and r: return abrir(" ".join(r))
    if o == "run" and r: os.execv(SH, [SH, "--pesado", *r])
    if o in ("pausa", "sigue", "para") and r: print(pide({"pausa": "PAUSAR ", "sigue": "SEGUIR ", "para": "PARA "}[o] + r[0])); return 0
    if o == "eventos":
        n = int(r[0]) if r and r[0].isdigit() else 20
        ls = sorted((lee(f"{ESTADO}/eventos.log") or lee(f"{RUN}/eventos")).splitlines() + lee(RESCATE).splitlines(), key=lambda l: l[:19])
        print("\n".join("  ".join(pal(x) for x in l.split("\t") if x) for l in ls[-n:]) or L("Aún no ha pasado nada.", "Nothing has happened yet.")); return 0
    if o in ("instalar", "desinstalar", "comprobar"): from . import instalar as i; return getattr(i, o)()
    print(USO); return 0 if o in ("ayuda", "help", "-h", "--help") else 2
