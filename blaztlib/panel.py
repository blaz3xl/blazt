"""Panel lateral: la máquina, la cuenta, los chats y las pruebas. Solo se vuelven a escribir las líneas que cambian."""
import glob, json, os, re, select, shlex, signal, subprocess, sys, termios, time, traceback, tty, unicodedata
from . import chats as ch, continua as co, cuota as cu, energia as en, telegram as tg
from . import windows as w
from .base import BLAZT, CASA, ESTADO, L, RELEVO, RUN, arranca_guardian, dura, escribe, guardian, lee, pal, pide, releva_guardian, tam, tmux_base
from .maquina import Chip
from . import terminal as tm
from .terminal import ANCHO, ESTRECHO, tmux

AYUDA = L("""Los chats siguen vivos aunque
cierres la ventana.

F12  cambia de lista a chat
1-9  abre ese chat
n    chat nuevo
h    conversaciones anteriores
u    mirar la cuota ahora
e    perfil de energía
t    avisos y chats por Telegram
d    dormir: lo cierra, libera su
     memoria y se retoma igual
c    que siga (dormido o cortado)
r    «Continue» a una hora
x    cerrar y quitar de la lista
q    salir (todo sigue en marcha)
p k  pausar y parar una prueba

Con el botón secundario salen las
opciones de cada cosa.
Seleccionar con el ratón copia;
con Mayús, selección normal.""", """The chats stay alive even if
you close the window.

F12  switch between list and chat
1-9  open that chat
n    new chat
h    earlier conversations
u    check the quota now
e    power profile
t    alerts and chats on Telegram
d    sleep: closes it, frees its
     memory and resumes the same
c    carry on (asleep or cut off)
r    “Continue” at a set time
x    close, remove from the list
q    quit (everything keeps going)
p k  pause and stop a test

Right-click shows the options for
each thing.
Selecting with the mouse copies;
with Shift, normal selection.""")

# Tintas para una ventana oscura y para una clara. Los fondos salen del color de la propia ventana.
TINTAS = (dict(tinta="#d9deea", gris="#98a2b8", tenue="#6b758d", frio="#7fb0e6", hielo="#5b8fc7", verde="#7fc8a9", ambar="#f0b95b", brasa="#f2786b"),
          dict(tinta="#222838", gris="#566076", tenue="#8089a0", frio="#1f62ad", hielo="#5a93d4", verde="#1d7850", ambar="#8f5a00", brasa="#b5301f"))
FONDOS = ("fondo", "vista", "elegido", "boton", "fila1", "fila2")
class C: negrita = ";1"                  # el tema en uso, ya como códigos de la terminal


def ancho(s): return sum(0 if unicodedata.combining(x) or x == chr(0xFE0F) else 2 if unicodedata.east_asian_width(x) in "WF" else 1 for x in s)
def limpia(s): return " ".join("".join(x if x.isprintable() else " " for x in s).split())


def corta(s, n):
    if ancho(s) <= n: return s
    r = ""
    for x in s:
        if ancho(r + x) > n - 1: break
        r += x
    return r.rstrip() + "…" if n > 0 else ""


def parte(s, n, lineas):
    """Reparte un texto en varias líneas sin cortar palabras."""
    r = [""]
    for p in s.split():
        if r[-1] and ancho(r[-1] + " " + p) > n: r.append("")
        r[-1] = (r[-1] + " " + p).strip()
    if len(r) > lineas: r = [*r[:lineas - 1], " ".join(r[lineas - 1:])]
    return [corta(x, n) for x in r]


def tine(l, a, z, tinta, f):
    """La misma línea con el fondo, entre las columnas a y z, acercado al color dado: f va de 0 (nada) a 1."""
    r, x, cod = "", 1, ""; mez = lambda m: ";48;2;" + ";".join(str(round(int(u) + (v - int(u)) * f)) for u, v in zip(m.groups(), tinta))
    for c, txt in re.findall(r"(\x1b\[[\d;]*m)|([^\x1b]+)", l):
        if c: cod = c; r += c; continue
        p = ["", "", ""]
        for t in txt: p[(x >= a) + (x > z)] += t; x += ancho(t)
        r += p[0] + (re.sub(r";48;2;(\d+);(\d+);(\d+)", mez, cod) + p[1] + cod) * bool(p[1]) + p[2]
    return r


HUNDE, APAGA = .1, .25                                                                    # lo menos que se ve hundido un botón y lo que tarda en apagarse


class Panel:
    CUOTA = "u"                                                                           # la tecla de las líneas de la cuota

    def __init__(self):
        self.g, self.vivos, self.lista, self.panes, self.ents, self.terms, self.ps = None, [], [], [], [], [], {}
        self.sel = self.menu = self.paso = self.boton = self.busca = None; self.foco = self.presta = False; self.msg, self.msg_fin, self.hueco = "", 0, ""
        self.visto, self.en_pane, self.mem, self.marcas, self.zonas, self.antes, self.hijos = {}, {}, {}, {}, {}, [], []
        self.t_v = self.t_p = self.t_m = self.t_clic = 0; self.t_g = time.time(); self.pos = 0; self.w, self.h = ANCHO, 30; self.buf = b""
        self.chip = Chip(); self.chip.mide(); self.cta = cu.mira(); self.miran = True; self.color = None; self.mirado = {}; self.tg = tg.Cartero(); self.perfil, self.vuelta, self.plan = en.actual(), "", co.plan()

    def viste(self, r):
        """El panel es del color de tu ventana, algo más azulado. El chat que está a la vista lleva el color exacto: parece una pestaña unida a él."""
        if r == self.color: return
        self.color, self.antes = r, []; hexa = lambda v: "#%02x%02x%02x" % tuple(v); mez = lambda p: hexa(round(a + (b - a) * p) for a, b in zip(r, (138, 155, 192)))
        t = dict(TINTAS[r[0] * 3 + r[1] * 6 + r[2] > 1280], fondo=mez(.2), vista=hexa(r), elegido=mez(.42), boton=mez(.55), fila1=mez(.32), fila2=mez(.47)); m = f"bg={mez(.3)}"
        for k, v in t.items(): setattr(C, k, f";{48 if k in FONDOS else 38};2;" + ";".join(str(int(v[i:i + 2], 16)) for i in (1, 3, 5)))
        o = {"pane-border-style": f"fg={t['vista']},bg={t['vista']}", "pane-active-border-style": f"fg={t['vista']},bg={t['vista']}", "menu-style": f"{m},fg={t['tinta']}", "menu-selected-style": f"bg={mez(.6)},fg={t['tinta']}", "menu-border-style": f"{m},fg={t['tenue']}"}
        tmux(*[x for k, v in o.items() for x in ("set-option", "-g", k, v, ";")][:-1])

    def pide_color(self): sys.stdout.write("\x1b]11;?\x1b\\"); sys.stdout.flush()              # tmux contesta con el fondo de la ventana

    # ---------- datos ----------
    def lee_panes(self):
        F = "#{pane_id}\t#{window_id}\t#{pane_pid}\t#{pane_dead}\t#{pane_dead_status}\t#{pane_current_path}\t#{@clave}\t#{@inicio}\t#{pane_current_command}"
        r, self.miran, ps = [], False, w.procesos()
        for l in tmux("list-panes", "-s", "-t", "=blazt", "-F", F, ";", "list-clients", "-t", "=blazt", "-F", "cliente").splitlines():
            f = l.split("\t")
            if f[0] == "cliente": self.miran = True
            elif len(f) == 9: pid = w.de_msys(f[2]); r.append(dict(id=f[0], vent=f[1], msys=f[2], pid=pid, muerto=f[3] == "1", cod=f[4], cwd=f[5], clave=f[6], inicio=f[7] == "1", com=self.que_corre(pid, ps)))
        self.panes = [p for p in r if p["id"] != "%0"]
        v0 = next((p["vent"] for p in r if p["id"] == "%0"), "")
        self.hueco = next((p["id"] for p in self.panes if p["vent"] == v0), "")
        self.t_p = time.time()
        if not self.hueco:                      # alguien ha cerrado la parte derecha: se rehace
            vw = int(tmux("display-message", "-p", "-t", "%0", "#{window_width}"))
            self.hueco = tmux("split-window", "-h", "-d", "-t", "%0", "-l", max(20, vw - ANCHO - 1), "-c", CASA, "-P", "-F", "#{pane_id}", shlex.join([BLAZT, "_inicio"])).strip()
            tmux("set-option", "-p", "-t", self.hueco, "@inicio", "1"); return self.lee_panes()

    def que_corre(self, pid, ps):
        """El programa que hay al final de ese hueco: tmux solo ve el primero, y aquí debajo puede haber más."""
        h = [p for p, x in ps.items() if x[0] == pid and x[1].lower() not in ("conhost", "openconsole")]; return self.que_corre(max(h), ps) if h else ps.get(pid, (0, ""))[1].lower()

    def refresca(self, fuerza=False):
        """Con la ventana cerrada no hay nadie a quien enseñárselo: basta con llevar la lista al día de tarde en tarde."""
        ya = time.time(); self.g = guardian(); self.hijos = [p for p in self.hijos if p.poll() is None]
        if os.path.exists(RELEVO) and not any(t["est"] in ("cola", "pausa") for t in (self.g or {}).get("trabajos", [])): releva_guardian(); self.t_g = ya
        if not self.g and ya - self.t_g > 10 and not os.environ.get("BLAZT_CASA"): self.t_g = ya; arranca_guardian()      # nadie más lo levanta si se cae
        if fuerza or ya - self.t_p > (10 if self.miran else 120): self.lee_panes(); self.entierra()
        if fuerza or ya - self.t_v > (1.8 if self.miran else 29):
            self.t_v = ya; self.lee_chats(ya); self.chip.mide(); self.perfil = en.actual(); self.paso = co.en_marcha()
            self.cta = cu.mira([e["corte"] for e in self.ents if e.get("est") == "cuota"]); k = (self.cta["actual"], self.cta.get("baja"))
            if self.miran and not self.paso and self.g and self.g["disp"] > 1500 and ya - self.mirado.get(k, 0) > cu.CADA and self.toca_mirar(): self.mirado[k] = ya; self.aparte("_uso")
            self.plan = co.plan(); self.cumple(ya); self.tg.mira(self.ents, ya, self.aparte)
        for e in self.ents:                     # «ha acabado» es lo que ha terminado desde la última vez que lo tuviste delante
            if e.get("est") in (None, "abre"): self.visto.pop(e["clave"], None)
            elif e["clave"] not in self.visto or self.miran and e.get("pane") and e["pane"] == self.hueco: self.visto[e["clave"]] = ya
        if fuerza or ya - self.t_m > 10:
            self.t_m = ya; self.mem = {e["clave"]: self.memoria(e["pid"]) for e in self.ents if e.get("est") and e.get("pid") in self.ps}
        self.tg.escucha(ya)

    def lee_chats(self, ya):
        self.ps = ch.procesos(); self.vivos = ch.vivos(self.ps)
        for p in self.panes: p["pid"] = w.de_msys(p["msys"]); p["com"] = self.que_corre(p["pid"], self.ps)       # al convertirse en otro programa, en Windows cambia de número
        pp = {p["pid"]: p["id"] for p in self.panes}
        for v in self.vivos:
            v["pane"] = next((pp[a] for a in ch.ascendientes(v["pid"], self.ps) if a in pp), None)
            if v["pane"]: self.en_pane[v["pane"]] = v["clave"]
        self.lista = ch.todos(); sab = {c["clave"]: c for c in self.lista}; self.vivos = [v for v in self.vivos if not ch.yendose(sab.get(v["clave"]), ya)]; hay = {v["clave"]: v for v in self.vivos}
        nuevo = any(sab.get(k, {}).get("estado") != "abierto" or (v["titulo"] and sab[k].get("titulo") != v["titulo"]) for k, v in hay.items())
        if nuevo or any(c["estado"] == "abierto" and c["clave"] not in hay and c.get("lanzado", 0) < ya - 45 for c in self.lista):
            ch.registra(self.vivos); self.lista = ch.todos(); sab = {c["clave"]: c for c in self.lista}
        falta = [v["clave"] for v in self.vivos if v["pane"] and not sab.get(v["clave"], {}).get("en_blazt")]
        if falta:
            with ch.Lista() as l:
                for c in l.chats:
                    if c["clave"] in falta: c["en_blazt"] = True
        por = {p["clave"]: p["id"] for p in self.panes if p["clave"] and not p["muerto"]}
        self.ents = [{**c, **{k: x for k, x in hay.get(c["clave"], {}).items() if x or k not in c}} for c in self.lista if c["estado"] != "cerrado"]
        for e in self.ents:
            if e["clave"] not in hay: e.pop("pid", None)
            if e["clave"] not in hay and e["clave"] in por: e.update(pane=por[e["clave"]], est="abre")
            if e.get("est") == "trabaja" and e.get("fondo") and (v := [t for t in (self.g or {}).get("trabajos", []) if t["ses"] == e["id"] and t["est"] != "resto"]) and all(t["tipo"] == 1 for t in v): e["est"] = "libre"     # solo ha dejado servidores en marcha: no espera a nada
        con = {e.get("pane") for e in self.ents}
        self.terms = [p for p in self.panes if p["id"] not in con and not p["muerto"] and not (p["inicio"] and re.match("(bash|sh|env|python.*|powershell|pwsh|)$", p["com"]))]
        de = {e["pane"]: "cortado" if e.get("est") == "cuota" else "chat" for e in self.ents if e.get("pane")}; m = {p["id"]: de.get(p["id"], "") for p in self.panes}     # lo mira el menú del ratón
        if n := [x for p, v in m.items() if self.marcas.get(p) != v for x in (";", "set-option", "-p", "-t", p, "@chat", v)]: tmux(*n[1:], ok=False)
        self.marcas = m

    def memoria(self, pid):
        """Lo que ocupa el chat con lo que tenga abierto, sin contar sus órdenes: esas salen aparte, en las pruebas."""
        return sum(self.ps[p][3] for p in w.arbol([pid], self.ps, {t.get("raiz") for t in (self.g or {}).get("trabajos", [])}))

    def entierra(self):
        """Recoge los chats que han terminado y pone otra cosa en su hueco."""
        for p in [p for p in self.panes if p["muerto"]]:
            k = self.en_pane.pop(p["id"], "") or p["clave"]; mal = p["cod"] != "0"
            fin = [l for l in tmux("capture-pane", "-p", "-t", p["id"], ok=False).splitlines() if l.strip()][-2:]
            if k:
                with ch.Lista() as l:
                    c = l.de(k)
                    if c and (c["estado"] == "abierto" or c["estado"] == "dormido" and not c.get("nota") and not c.get("cerrando")):      # el hueco tarda algo más en irse que el programa: puede que ya se haya apuntado como dormido
                        c.pop("lanzado", None)
                        if mal: c.update(estado="dormido", nota=L("se cerró solo", "it closed by itself")); self.di(limpia(" ".join(fin)) or L("El chat se cerró solo.", "The chat closed by itself."), 25)
                        else: c.update(estado="cerrado", visto=time.time())
            self.quita_pane(p["id"]); self.t_p = time.time()
            self.panes = [x for x in self.panes if x["id"] != p["id"]]

    def rellena(self, menos):
        """Deja en el hueco lo que se miraba antes de algo pasajero o, si no, la terminal de inicio (la crea si no hay)."""
        if self.vuelta != menos and any(p["id"] == self.vuelta and not p["muerto"] for p in self.panes): return self.muestra(self.vuelta)
        i = next((p["id"] for p in self.panes if p["inicio"] and not p["muerto"] and p["id"] != menos), None)
        if not i: i = self.crea(CASA, shlex.join([BLAZT, "_inicio"])); tmux("set-option", "-p", "-t", i, "@inicio", "1")
        self.muestra(i, foco=False)

    # ---------- tmux ----------
    def crea(self, cwd, cmd): return tmux("new-window", "-d", "-t", "=blazt:", "-c", cwd, "-P", "-F", "#{pane_id}", cmd).strip()

    def muestra(self, pane, foco=True):
        w, h, z, vw, vh = map(int, tmux("display-message", "-p", "-t", self.hueco or "%0", "#{pane_width} #{pane_height} #{window_zoomed_flag} #{window_width} #{window_height}").split())
        if z: w, h = vw, vh
        if pane != self.hueco: tmux("resize-window", "-t", pane, "-x", w, "-y", h, ";", "swap-pane", "-d", "-Z", "-s", pane, "-t", self.hueco)
        if foco: tmux("select-pane", "-Z", "-t", pane)
        self.hueco = pane; self.t_p = 0; self.vuelta = ""

    def lanza(self, k, cwd, orden, **datos):
        if not os.path.isdir(cwd): return self.di(L(f"Ya no existe la carpeta {cwd}", f"The folder {cwd} no longer exists"))
        ya = time.time()
        if datos.get("id"):
            with ch.Lista() as l: l.pon(k, estado="abierto", arranque=ch.arranque(), en_blazt=True, lanzado=ya, visto=ya, cwd=cwd, **datos).pop("nota", None)
        pane = self.crea(cwd, "exec " + shlex.join([BLAZT, "_chat", k, *orden])); tmux("set-option", "-p", "-t", pane, "@clave", k)
        self.muestra(pane); self.t_v = 0

    # ---------- acciones ----------
    def di(self, txt, s=8): self.msg, self.msg_fin = txt, time.time() + s

    def aparte(self, *a, entra=subprocess.DEVNULL): self.hijos.append(subprocess.Popen([BLAZT, *a], start_new_session=True, stdin=entra, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)); self.t_v = 0

    def toca_mirar(self): return any(e.get("est") in ("trabaja", "cuota") and e["cli"] == "claude" for e in self.ents) and cu.toca_mirar(self.cta)

    def cortados(self): return [e for e in self.ents if e.get("est") == "cuota"]
    def hora_cuota(self): return cu.vuelve(self.cta["cuentas"].get(self.cta["actual"], {}))                 # cuándo vuelve a haber; 0 si la hay

    def parados(self):
        """A los que cortó el límite y no van a seguir solos. Claude Code los retoma al volver la cuota, y se le da un minuto; pero si has vuelto a iniciar sesión, ya no."""
        ya = time.time(); return [e for e in self.cortados() if e.get("pane") and e["clave"] not in self.plan["a"] and (e["corte"][0] < self.cta["desde"] or ya > e["corte"][1] + co.MINUTO)]

    def dudas(self): return [e for e in self.parados() if self.plan["no"].get(e["clave"]) != e["corte"][0]]      # los que aún no has dicho si siguen

    def sigan(self, *quien):
        """Dice «Continue» ya: a esos o, si no se dice, a todos los que cortó el límite y siguen parados."""
        self.aparte("continua", *quien); escribe(co.PASO, json.dumps(dict(pid=self.hijos[-1].pid, texto=L("Diciendo «Continue»…", "Saying “Continue”…"), fin=False, mal=False, hora=time.time())))

    def responde(self, si):
        """Lo que contestas a «¿Que sigan?». Sin cuota, el sí vale para cuando vuelva."""
        v, h = self.dudas(), self.hora_cuota()
        if si and not h: return self.sigan(*[e["clave"] for e in v])
        if si: co.planea(v, h + co.MINUTO)
        else:
            with co.Plan() as p: p["no"].update({e["clave"]: e["corte"][0] for e in v})
        self.plan = co.plan()

    def cumple(self, ya):
        """A su hora, «Continue» a quien toque. Nunca sin cuota, ni a los que ya han vuelto al trabajo."""
        a, est = self.plan["a"], {e["clave"]: e.get("est") for e in self.ents}
        fuera = [k for k, (_, cortado) in a.items() if est.get(k) != "abre" and (not est.get(k) or cortado and est[k] != "cuota")]
        toca = [k for k, (h, _) in a.items() if k not in fuera and ya >= h]; luego = self.hora_cuota() if toca else 0
        if self.paso and not self.paso["fin"] and not luego: toca = []                   # cuando acabe lo que hay a medias
        if not fuera and not toca: return
        with co.Plan() as p:
            for k in fuera + toca: p["a"].pop(k, None)
            if luego: p["a"].update({k: [luego + co.MINUTO, a[k][1]] for k in toca})
        self.plan = co.plan()
        if toca and not luego: self.sigan(*toca)

    def reloj(self, quien=None, sel=0):
        """A qué chats decirles «Continue»; la hora, después."""
        v = [e for e in self.ents if e.get("est") and e.get("pane") and e["cli"] == "claude"]; todos = {e["clave"] for e in v}
        if quien is None: quien = {e["clave"] for e in v if e["est"] == "cuota"}
        self.pregunta(L("¿A qué chats?", "Which chats?"), *[(("✓ " if e["clave"] in quien else "  ") + (os.path.basename(e["cwd"]) or e["cwd"]), "  " + (limpia(e.get("titulo") or "") or L("Sin título", "Untitled")), lambda i=i, k=e["clave"]: self.reloj(quien ^ {k}, i)) for i, e in enumerate(v)], sel=sel)
        self.menu["teclas"] = {"t": (L("ninguno", "none") if quien == todos else L("todos", "all"), lambda: self.reloj(set() if quien == todos else todos, sel)), "h": (L("elegir la hora", "pick the time"), lambda: self.a_que_hora([e for e in v if e["clave"] in quien]))}

    def a_que_hora(self, v):
        """Cuándo decírselo: ya, al volver la cuota, dentro de un rato o a una hora."""
        if not v: return self.di(L("No has elegido ningún chat.", "You have not picked any chat."))
        h, n, que = self.hora_cuota(), len(v), os.path.basename(v[0]["cwd"]) or v[0]["cwd"]; quien = que if n == 1 else L(f"{n} chats", f"{n} chats")
        def pon(t):
            co.planea(v, t); self.plan = co.plan(); self.di(L(f"«Continue» a {quien} {cu.alas(t)}.", f"“Continue” to {quien} {cu.alas(t)}.") if t else L("Quitado: no se les dice nada.", "Removed: nothing will be said."))
        def hora():
            def hace(t): (pon(x) if (x := cu.momento(t, True)) else self.di(L(f"No entiendo «{t}». Vale 13:10, o 45 si son minutos.", f"I don't understand “{t}”. Use 13:10, or 45 for minutes.")))
            self.menu = dict(tit=L("¿A qué hora?", "What time?"), libre=L("13:10, o 45 para dentro de\n45 minutos.", "13:10, or 45 for 45 minutes\nfrom now."), texto="", filas=[], sel=0, hace=hace, pie=L("Intro lo apunta, Esc sale", "Enter sets it, Esc quits"))
        rato = lambda s, t: (t, cu.cuando(time.time() + s), lambda: pon(time.time() + s))
        self.pregunta(L(f"Decir «Continue» a {quien}", f"Say “Continue” to {quien}"), (L("Cuando vuelva la cuota", "When the quota is back"), cu.cuando(h + co.MINUTO), lambda: pon(h + co.MINUTO)) if h else (L("Ahora", "Now"), "", lambda: self.sigan(*[e["clave"] for e in v])),
                      rato(900, L("En 15 minutos", "In 15 minutes")), rato(3600, L("En 1 hora", "In 1 hour")), (L("Otra hora…", "Another time…"), "", hora), *[(L("Quitar el que hay", "Remove the one set"), "", lambda: pon(0))] * any(e["clave"] in self.plan["a"] for e in v))
        self.menu["libre"] = L("Si a esa hora no hay cuota,\nespera a que vuelva.", "If there is no quota by then, it\nwaits until it is back.")
        if n == 1: self.menu["teclas"] = {"m": (L("elegir más chats", "pick more chats"), lambda: self.reloj({v[0]["clave"]}))}

    def conecta(self):
        """Telegram sin configurar: lo guía un chat, avisando de que gasta, o lo haces tú."""
        def chat():
            o, i = ch.orden_nueva("claude", "", *(ops := ["--model", "sonnet"]), tg.ENCARGO); self.lanza(ch.clave("claude", i), CASA, o, cli="claude", id=i, perfil="", ops=ops, titulo="")
        self.pregunta(L("Conectar Telegram", "Connect Telegram"), *[(L("Que me ayude un chat", "Get help from a chat"), L("Abre un chat de Claude nuevo:\nusa una sesión y gasta tokens.", "Opens a new Claude chat: it\nuses a session and tokens."), chat)] * bool(ch.programa("claude")),
                      (L("Hacerlo yo", "Do it myself"), L("Tres pasos en una ventana, sin\ngastar nada.", "Three steps in a window, and it\nspends nothing."), lambda: self.aparte("telegram", "conecta")))

    def telegram(self):
        def pon(m):
            if (self.paso or {}).get("mal"):                              # el fallo de antes ya no cuenta
                self.paso = None
                if os.path.exists(co.PASO): os.remove(co.PASO)
            if m == "todo": self.di(L("Preparando un hilo de Telegram para cada chat…", "Preparing a Telegram thread for each chat…")); self.aparte("telegram", m)
            else: tg.pon([m])
        self.pregunta("Telegram", *[(n + L(" (ahora)", " (now)") * (m == self.tg.modo), d, lambda m=m: pon(m)) for m, (n, d) in tg.MODOS.items()], sel=list(tg.MODOS).index(self.tg.modo))

    def energia(self):
        v = en.hay()
        def pon(p):
            mal = en.pon(p); self.perfil = en.actual()
            self.di(L(f"No ha funcionado: {mal}", f"It did not work: {mal}") if mal else L("Energía: ", "Power: ") + en.PERFILES[p][0].lower())
        self.pregunta(L("Energía", "Power"), *[(en.PERFILES[p][0] + L(" (ahora)", " (now)") * (p == self.perfil), en.PERFILES[p][1], lambda p=p: pon(p)) for p in v], sel=v.index(self.perfil) if self.perfil in v else 0)

    def cancela(self):
        self.di(L("Cancelado.", "Cancelled.")); co.cancela(); self.paso = None

    def opciones(self, z):
        """Botón secundario: (texto, tecla) de lo que se puede hacer con lo que hay debajo; None separa."""
        tipo, cual = z or ("", ""); e = self.ent(cual) if tipo == "chat" else None; t = next((t for t in self.pruebas() if tipo == "prueba" and cual == t["id"]), None); r = []
        if e and e.get("est"): r = [(L("Verlo", "Show it") if e.get("pane") else L("Traerlo aquí…", "Bring it here…"), "a"), *[(L("Que siga", "Carry on"), "c")] * (e["est"] == "cuota"), *[(L("«Continue» a una hora…", "“Continue” at a set time…"), "r")] * (e["cli"] == "claude" and bool(e.get("pane"))), (L("Dormir y liberar su memoria", "Sleep and free its memory"), "d"), (L("Cerrar y quitar de la lista", "Close and remove from the list"), "x"), None]
        elif e: r = [(L("Abrir", "Open"), "a"), (L("Abrir y que siga solo", "Open and carry on"), "c"), (L("Quitar de la lista", "Remove from the list"), "x"), None]
        elif t: r = [(L("Reanudar", "Resume") if t["est"] == "pausa" else L("Pausar", "Pause"), "p"), (L("Parar y avisar al agente…", "Stop and tell the agent…"), "k"), None]
        elif tipo == "term": r = [(L("Verla", "Show it"), "a"), (L("Cerrar", "Close"), "x"), None]
        return r + [(L("Chat nuevo…", "New chat…"), "n"), (L("Conversaciones anteriores…", "Earlier conversations…"), "h"), *tm.MENU, ("Telegram…", "t")] + [(L("Energía…", "Power…"), "e")] * bool(self.perfil) + ([] if r else [None, (L("Idioma…", "Language…"), "i"), (L("Ayuda", "Help"), "?"), (L("Salir (todo sigue en marcha)", "Quit (everything keeps running)"), "q")])

    def emerge(self, ops, x, y):
        """Abre un menú de tmux al lado del puntero, nunca debajo: soltar el botón elegiría. Cada opción devuelve aquí su letra."""
        self.hijos.append(subprocess.Popen([*tmux_base(), "display-menu", "-O", "-M", "-t", "%0", "-x", str(x), "-y", str(y + len(ops) + 1), *[z for o in ops for z in ((*o, f"send-keys -t %0 C-b {o[1]}") if o else ("",))]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))

    def presta_teclado(self):
        """Un menú del panel necesita el teclado; al cerrarse, vuelve al chat."""
        if self.menu and not self.foco and not self.presta: self.presta = True; tmux("select-pane", "-Z", "-t", "%0")
        elif self.presta and not self.menu: self.presta = False; tmux("select-pane", "-Z", "-t", self.hueco, ok=False)

    def pregunta(self, tit, *filas, sel=0): self.menu = dict(tit=tit, filas=[*filas, (L("Volver", "Back"), "", None)], sel=sel)

    def abre(self, e, sigue=False, ya=False):
        if e.get("pane"): return self.muestra(e["pane"])
        if e.get("est"): return self.pregunta(L("Está abierto en otra ventana", "It is open in another window"), (L("Traerlo aquí", "Bring it here"), L("lo cierra allí y lo retoma", "closes it there and resumes it"), lambda: self.trae(e)))
        if not ya and self.g and self.g["nivel"] >= 2:
            return self.pregunta(L(f"Quedan {tam(self.g['disp'])} libres", f"{tam(self.g['disp'])} free"), (L("Abrirlo igualmente", "Open it anyway"), L("un chat pide unos 400 MB", "a chat needs about 400 MB"), lambda: self.abre(e, sigue, True)))
        self.lanza(e["clave"], e["cwd"], ch.orden(e, sigue), cli=e["cli"], id=e["id"], titulo=e.get("titulo", ""), perfil=e.get("perfil", ""), ops=e.get("ops", []), **ch._frase(e.get("frase")))

    def trae(self, e):
        self.cierra_proc(e)
        for _ in range(50):
            if not w.vive(e["pid"]): e.pop("est"); return self.abre(e, ya=True)
            time.sleep(.1)
        self.di(L("El otro chat no se cierra. Ciérralo tú y vuelve a intentarlo.", "The other chat won't close. Close it yourself and try again."))

    def cierra_proc(self, e):
        """Al quitarle la terminal, el agente se despide solo. Uno que está en otra ventana solo se puede cortar."""
        if e.get("pane"): self.quita_pane(e["pane"])
        elif e.get("est") and e.get("pid"): w.mata(e["pid"])

    def quita_pane(self, pane):
        """Nunca se cierra lo que está a la vista sin poner antes otra cosa: tmux desharía el reparto."""
        if pane == self.hueco: self.rellena(pane)
        tmux("kill-pane", "-t", pane, ok=False); self.t_p = self.t_v = 0

    def aparta(self, e, estado, ya=False):
        if e.get("est") in ("trabaja", "pregunta") and not ya:
            return self.pregunta(L("Está a medias de un trabajo", "It is in the middle of a job"), (L("Cerrarlo igualmente", "Close it anyway"), L("se puede retomar después", "it can be resumed later"), lambda: self.aparta(e, estado, True)))
        with ch.Lista() as l:
            c = l.de(e["clave"])
            if c: c.update(estado=estado, visto=time.time(), cerrando=time.time()); c.pop("nota", None); c.pop("lanzado", None)
        self.cierra_proc(e); self.t_v = 0

    def cierra_term(self, pane):
        com = next((p["com"] for p in self.panes if p["id"] == pane), "")
        if com in ("", "bash", "sh", "powershell", "pwsh", "cmd"): return self.quita_pane(pane)
        self.pregunta(L(f"Ahí está en marcha {com}", f"{com} is running there"), (L("Cerrarla igualmente", "Close it anyway"), "", lambda: self.quita_pane(pane)))

    def nuevo(self):
        f = [(os.path.basename(d) or d, os.path.dirname(d).replace(CASA, "~"), lambda d=d: self.elige_cli(d)) for d in ch.carpetas(12)]
        self.pregunta(L("¿En qué carpeta?", "Which folder?"), *f)
        self.menu["teclas"] = {**({"e": (L("examinar…", "browse…"), self.examina)} if tm.ventana_de_carpetas() else {}), "r": (L("escribir la ruta", "type the path"), self.escribe_carpeta)}

    def examina(self):
        """La ventana de elegir carpeta del escritorio, en otro proceso: la elegida llega por su salida."""
        def deja(): self.busca.terminate()
        self.busca = subprocess.Popen([BLAZT, "_examina"], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.menu = dict(tit=L("Elige la carpeta", "Pick the folder"), libre=L("Se ha abierto una ventana para\nque la elijas.", "A window has opened for you to\npick it."), filas=[(L("Cancelar", "Cancel"), "", deja)], sel=0)

    def elegida(self):
        d = self.busca.stdout.read().decode(errors="replace").strip(); self.busca.stdout.close(); self.busca.wait(); self.busca = self.menu = None
        if d: self.elige_cli(w.posix(d))
        else: self.nuevo()

    def escribe_carpeta(self):
        self.menu = dict(tit=L("Escribe la carpeta", "Type the folder"), texto=w.nativa(CASA).replace("\\", "/") + "/", filas=[], sel=0, completa=True, hace=lambda t: self.elige_cli(w.posix(os.path.expanduser(t.strip().strip('"')))), pie=L("Tab completa, Intro abre, Esc sale", "Tab fills, Enter opens, Esc quits"))

    def elige_cli(self, d):
        if not os.path.isdir(d): return self.di(L(f"No existe {d}", f"{d} does not exist"))
        def va(cli, perfil=""):
            o, i = ch.orden_nueva(cli, perfil)
            self.lanza(ch.clave(cli, i or str(time.time())), d, o, **(dict(cli=cli, id=i, perfil=perfil, ops=[], titulo="") if i else {}))
        f = [("Claude", "", lambda: va("claude"))]
        f += [(L(f"Claude con {p}", f"Claude with {p}"), "", lambda p=p: va("claude", p)) for p in dict.fromkeys(n for n, _ in ch.PERFILES)]
        f += [(ch.NOMBRE[x], "", lambda x=x: va(x)) for x in ("codex", "opencode") if ch.programa(x)]
        f += [("Terminal", L("sin agente", "no agent"), lambda: self.muestra(self.crea(d, "bash" if os.environ.get("BLAZT_CASA") else "exec " + shlex.join([BLAZT, "_chat", "-", w.powershell(), "-NoLogo"])))), (L("Volver", "Back"), "", None)]
        self.menu = dict(tit=L(f"Abrir en {os.path.basename(d) or d}", f"Open in {os.path.basename(d) or d}"), filas=f, sel=0)

    def anteriores(self):
        ya = time.time(); r = ch.recientes(40, {e["clave"] for e in self.ents})
        f = [(limpia(c["titulo"]) or L("(sin título)", "(untitled)"), L(f"{os.path.basename(c['cwd'])}, hace {dura(ya - c['visto'])}", f"{os.path.basename(c['cwd'])}, {dura(ya - c['visto'])} ago") + ("" if c["cli"] == "claude" else f", {ch.NOMBRE[c['cli']]}"), lambda c=c: self.abre(c)) for c in r]
        self.menu = dict(tit=L("Conversaciones anteriores", "Earlier conversations"), sel=0, filas=[*f, (L("Volver", "Back"), "", None)])

    def ayuda(self): self.menu = dict(tit=L("Ayuda", "Help"), libre=AYUDA, filas=[(L("English", "Español"), "", self.idioma), (L("Volver", "Back"), "", None)], sel=1)

    def idiomas(self): self.pregunta("Idioma / Language", *[(n + L(" (ahora)", " (now)") * ya, "", None if ya else self.idioma) for n, ya in (("Español", L(1, 0)), ("English", L(0, 1)))], sel=L(0, 1))

    def idioma(self): self.di(L("Switching to English…", "Cambiando a español…")); self.aparte("idioma", L("en", "es"))       # vuelve a arrancar el panel

    # ---------- teclado y ratón ----------
    def elegibles(self): return [("chat", e["clave"]) for e in self.ents] + [("term", p["id"]) for p in self.terms] + [("prueba", t["id"]) for t in self.pruebas()]

    def ent(self, k): return next((e for e in self.ents if e["clave"] == k), None)

    def pruebas(self):
        """Primero lo que está en marcha y luego la cola, cada cosa por antigüedad: así no bailan."""
        v = [t for t in (self.g or {}).get("trabajos", []) if t["tipo"] == 2 or t["est"] in ("cola", "pausa", "parando") or t["mem"] >= 300]
        return sorted(v, key=lambda t: (dict(parando=0, corre=1, pausa=2, cola=4).get(t["est"], 3), -t["seg"]))

    def activa(self, it):
        if it[0] == "chat" and self.ent(it[1]): self.abre(self.ent(it[1]))
        elif it[0] == "term": self.muestra(it[1])

    def elige_menu(self, i):
        f = self.menu["filas"]
        if 0 <= i < len(f):
            self.menu = None
            if f[i][2]: f[i][2]()

    def tecla_texto(self, m, k):
        if k == "esc": self.menu = None
        elif k == "intro": self.menu = None; m["hace"](m["texto"])
        elif k == "borra": m["texto"] = m["texto"][:-1]
        elif k == "tab" and m.get("completa"):
            v = [d for d in sorted(glob.glob(glob.escape(os.path.expanduser(m["texto"].replace("\\", "/"))) + "*")) if os.path.isdir(d)]
            if v: c = os.path.commonprefix(v); m["texto"] = c + "/" if len(v) == 1 else c
        elif len(k) == 1: m["texto"] += k

    def tecla(self, k):
        m = self.menu
        if m and "texto" in m: return self.tecla_texto(m, k)
        if m:
            n = len(m["filas"])
            if k in m.get("teclas", {}): self.menu = None; m["teclas"][k][1]()
            elif k in ("esc", "q"): self.menu = None
            elif k in ("arriba", "abajo"): m["sel"] = (m["sel"] + (1 if k == "abajo" else -1)) % n
            elif k == "intro": self.elige_menu(m["sel"])
            elif k.isdigit() and k != "0": self.elige_menu(int(k) - 1)
            return
        v = self.elegibles(); i = v.index(self.sel) if self.sel in v else -1
        tipo, cual = self.sel or ("", ""); e = self.ent(cual) if tipo == "chat" else None
        t = next((t for t in self.pruebas() if tipo == "prueba" and cual == t["id"]), None)
        if k in ("arriba", "abajo") and v: self.sel = v[(i + (1 if k == "abajo" else -1)) % len(v)]
        elif k == "intro" and self.sel: self.activa(self.sel)
        elif k.isdigit() and 0 < int(k) <= len(self.ents): self.sel = ("chat", self.ents[int(k) - 1]["clave"]); self.activa(self.sel)
        elif k == "n": self.nuevo()
        elif k == "h": self.anteriores()
        elif k == "u": self.di(L("Mirando la cuota…", "Checking the quota…")); self.aparte("_uso")
        elif k == "t": self.telegram() if self.tg.modo else self.conecta()
        elif k == "e" and self.perfil: self.energia()
        elif k == "i": self.idiomas()
        elif k == "v": self.sel = next((z for z in v if z == ("term", self.hueco) or z[0] == "chat" and self.ent(z[1]).get("pane") == self.hueco), None)
        elif k == "a" and self.sel: self.activa(self.sel)
        elif k in ("sigan", "todos", "C"): self.sigan()
        elif k in ("si", "no"): self.responde(k == "si")
        elif k == "r" and e and e.get("est") and e.get("pane") and e["cli"] == "claude": self.a_que_hora([e])
        elif k in ("r", "varios"): self.reloj()
        elif k == "cancela": self.cancela()
        elif k == "?": self.ayuda()
        elif k == "q": tmux("detach-client", ok=False)
        elif k == "d" and e: self.aparta(e, "dormido") if e.get("est") else self.di(L("Ya está dormido: no gasta memoria.", "It is already asleep: it uses no memory."))
        elif k == "c" and e:
            if not e.get("est"): self.abre(e, True)
            elif e["est"] != "cuota": self.di(L("Ya está abierto y tiene cuota.", "It is already open and has quota."))
            elif self.hora_cuota(): self.a_que_hora([e])
            else: self.sigan(cual)
        elif k == "x" and e: self.aparta(e, "cerrado")
        elif k == "x" and tipo == "term": self.cierra_term(cual)
        elif k == "p" and t: self.di(pide(("SEGUIR " if t["est"] == "pausa" else "PAUSAR ") + t["id"]))
        elif k == "k" and t: self.pregunta(L(f"Parar {t['clase']} de {t['proy']}", f"Stop {pal(t['clase'])} in {t['proy']}"), (L("Parar", "Stop"), L("se lo explico al agente", "I explain it to the agent"), lambda: self.di(pide("PARA " + t["id"]))))

    def raton(self, b, x, y, baja):
        if b in (64, 65): return self.tecla("arriba" if b == 64 else "abajo")
        if b == 0 and not baja: return self.suelta(x, y)
        z, tr = self.en(x, y)
        if b not in (0, 2) or not baja: return
        if b == 2:
            if self.menu: self.menu = None; return
            z = z if z and z[0] in ("chat", "prueba", "term") else None; self.sel = z or self.sel; return self.emerge(self.opciones(z), x, y)
        ya, antes = time.time(), self.t_clic; self.t_clic = ya
        if z and ya - antes >= .35: self.boton = dict(z=z, y=y, tr=tr, t=ya, suelto=False, hecho=0)      # el segundo clic de un doble clic caería sobre lo que acaba de salir

    def en(self, x, y):
        """Qué hay ahí y, si comparte la línea con otras cosas, entre qué columnas."""
        z = self.zonas.get(y); return next(((q, (a, f)) for a, f, q in z if a <= x <= f), (None, None)) if isinstance(z, list) else (z, None)

    def suelta(self, x, y):
        """Como en cualquier botón: soltar fuera es arrepentirse."""
        b = self.boton
        if b and not b["suelto"]:
            if self.en(x, y)[0] == b["z"] or y == b["y"] and (not b["tr"] or b["tr"][0] <= x <= b["tr"][1]): b["suelto"] = True
            else: self.boton = None

    def aprieta(self):
        """El botón hace lo suyo al soltarlo, pero se ve hundido un momento aunque el clic sea más rápido. Luego se va apagando."""
        b, ya = self.boton, time.time()
        if not b: return
        if b["hecho"]: self.boton = b if ya - b["hecho"] < APAGA else None
        elif b["suelto"] and ya - b["t"] >= HUNDE:
            b["hecho"], z = ya, b["z"]
            if z[0] == "menu": self.elige_menu(z[1])
            elif z[0] == "tecla": self.tecla(z[1])
            elif z[0] == "hora": self.a_que_hora([e for e in self.ents if self.plan["a"].get(e["clave"], [0])[0] == z[1]])
            else: self.sel = z; self.activa(z)
        elif not b["suelto"] and ya - b["t"] > 5: self.boton = None

    def hunde(self, fs):
        """Pinta el botón apretado. Si ya no está donde estaba, es que ha dado paso a otra cosa."""
        b, i = self.boton, self.boton["y"] - 1; f = .55 * (max(0, 1 - (time.time() - b["hecho"]) / APAGA) if b["hecho"] else 1); tinta = [int(x) for x in C.frio.split(";")[-3:]]
        es = lambda j: 0 <= j < len(fs) and ((*b["tr"], b["z"]) in fs[j][1] if b["tr"] and isinstance(fs[j][1], list) else fs[j][1] == b["z"])
        if not es(i): return fs
        a = z = i
        while not b["tr"] and es(a - 1): a -= 1
        while not b["tr"] and es(z + 1): z += 1
        return [(tine(l, *(b["tr"] or ((2, self.w - 1) if self.es_boton(b["z"]) else (1, self.w))), tinta, f), q) if a <= j <= z else (l, q) for j, (l, q) in enumerate(fs)]

    def entrada(self, b):
        self.buf += b
        while self.buf:
            b = self.buf
            if m := re.match(rb"\x1b\[<(\d+);(\d+);(\d+)([Mm])", b): self.raton(int(m[1]), int(m[2]), int(m[3]), m[4] == b"M")
            elif m := re.match(rb"\x1b(?:\[|O)([ABIO])", b):
                if m[1] in b"IO": self.foco = m[1] == b"I"; self.t_p = 0
                else: self.tecla("arriba" if m[1] == b"A" else "abajo")
            elif m := re.match(rb"\x1b\[[\d;?<]*[ -/]*[@-~]", b): pass
            elif m := re.match(rb"\x1b\]11;rgb:([\da-f]{2})[\da-f]*/([\da-f]{2})[\da-f]*/([\da-f]{2})[\da-f]*(?:\x1b\\|\x07)", b): self.viste([int(x, 16) for x in m.groups()])
            elif m := re.match(rb"\x02([\da-z?])", b): self.menu = None; self.tecla(m[1].decode())
            elif re.match(rb"(\x1b(\[[\d;<?]*|\][^\x07\x1b]*\x1b?)?|\x02)$", b) and select.select([0], [], [], .03)[0]: self.buf += os.read(0, 4096); continue
            elif b[:1] == b"\x1b": m = re.match(rb"\x1b", b); self.tecla("esc")
            elif b[:1] == b"\x01": m = re.match(rb"\x01+", b); self.t_p = self.t_v = 0; self.pide_color()
            elif b[:1] in (b"\r", b"\n"): m = re.match(rb"\r\n|\r|\n", b); self.tecla("intro")
            elif b[:1] in (b"\x7f", b"\x08"): m = re.match(rb"[\s\S]", b); self.tecla("borra")
            elif b[:1] == b"\t": m = re.match(rb"\t", b); self.tecla("tab")
            else:
                n = 1 if b[0] < 128 else 2 if b[0] < 224 else 3 if b[0] < 240 else 4; m = re.match(rb"[\s\S]{1,%d}" % n, b); k = m[0].decode(errors="replace")
                if k.isprintable(): self.tecla(k)
            self.buf = self.buf[m.end():]

    # ---------- dibujo ----------
    def fila(self, *segs, der=(), zona=None, franja="", fondo=""):
        """Una línea: franja de color, trozos (color, texto) recortados al ancho y otros alineados a la derecha. Si al pulsarla pasa algo, es un botón."""
        der = [der] if der and isinstance(der[0], str) else der; fondo = fondo or C.fondo; b = self.es_boton(zona); f = (C.fila2 if zona[1] == self.CUOTA else C.fila1) if b else fondo      # dos tonos: así no se juntan los que van seguidos
        n = self.w - 2 - 2 * b - sum(ancho(t) for _, t in der); libre = n - bool(der); s = f"\x1b[0{fondo}{franja}m{'▎' if franja else ' '}" + f"\x1b[0{f}m " * b
        for c, t in segs:
            v = corta(t, libre); libre -= ancho(v); n -= ancho(v); s += f"\x1b[0{f}{c}m{v}"
            if v != t: break
        return s + f"\x1b[0{f}m{' ' * n}" + "".join(f"\x1b[0{f}{c}m{t}" for c, t in der) + f"\x1b[0{f}m " * b + f"\x1b[0{fondo}m ", zona

    def es_boton(self, z): return isinstance(z, tuple) and z[0] in ("tecla", "hora")

    def cabeza(self):
        g, h, r = self.g, self.chip, [self.fila((C.tinta + C.negrita, "blazt"), der=(C.gris, time.strftime("%H:%M")))]
        if h.hilos:
            k = -(-len(h.hilos) // 8); b = [(h.nucleo[i], h.hilos[i:i + k]) for i in range(0, len(h.hilos), k)]          # los hilos de un núcleo van juntos y del mismo tono
            r.append(self.fila((C.gris, "CPU "), *[((C.frio, C.hielo)[n % 2], "▁▂▃▄▅▆▇█"[min(7, sum(v) * 8 // len(v) // 100)]) for n, v in b], (C.tinta, L(f" {sum(h.hilos) // len(h.hilos)} %", f" {sum(h.hilos) // len(h.hilos)}%")), *([(C.gris, "  GPU "), (C.tinta, L(f"{h.gpu} %", f"{h.gpu}%"))] if h.gpu is not None else ()),
                               der=(C.brasa if h.grados >= 95 else C.ambar if h.grados >= 85 else C.tinta, f"{h.grados}°") if h.grados else ()))
        if g:
            n = self.w - 24; lleno = max(0, min(n, round(n * (1 - g["disp"] / g["total"])))); col = (C.frio, C.ambar, C.brasa, C.brasa)[g["nivel"]]
            r.append(self.fila((C.gris, "RAM "), (col, "━" * lleno), (C.tenue, "─" * (n - lleno)), der=(col if g["nivel"] else C.tinta, tam(g["disp"]) + (L(" libres", " free"), L(", justo", ", tight"), L(", sin sitio", ", full"), L(", al límite", ", critical"))[g["nivel"]])))
            if g["tmp"] >= 1500: r.append(self.fila((C.ambar, L(f"/tmp ocupa {tam(g['tmp'])} de memoria", f"/tmp is using {tam(g['tmp'])} of memory"))))
        else: r += [self.fila((C.brasa, L("El guardián no está en marcha", "The guardian is not running"))), self.fila((C.gris, L("Mira qué pasa: blazt comprobar", "See why: blazt check")))]
        if m := self.tg.modo: tel = [self.fila((C.tinta, "Telegram"), der=(C.brasa, self.tg.mal) if self.tg.mal else (dict(avisa=C.verde, todo=C.ambar).get(m, C.gris), tg.MODOS[m][0].lower()), zona=("tecla", "t"))]
        else: tel = [self.fila((C.tinta, "Telegram"), der=(C.gris, L("configurar", "set up")), zona=("tecla", "t"))]
        if self.perfil: r.append(self.fila((C.tinta, L("Energía", "Power")), der=({"power-saver": C.verde, "performance": C.ambar}.get(self.perfil, C.gris), en.PERFILES[self.perfil][0].lower()), zona=("tecla", "e")))
        return r + self.cuota() + tel + self.aviso() + [self.fila()]

    def cuota(self):
        """La cuenta y, de cada ventana, lo gastado y lo que falta para que se recargue."""
        a = self.cta["actual"]; c, z = self.cta["cuentas"].get(a, {}), ("tecla", self.CUOTA)
        if not a: return []
        def der(k, nom=""):
            u, (p, f) = cu.usada(c.get(k)), cu.porciento(c.get(k) or [0, 0]); return [(C.gris, nom), (C.brasa if u >= 90 else C.ambar if u >= 75 else C.tinta, p), (C.gris, f)] if c.get(k) else ()
        r = [self.fila((C.tinta, cu.corto(a)), der=der("cinco", "5 h "), zona=z)]
        if c.get("semana"): r.append(self.fila((C.tinta, L("Semana", "Week")), der=der("semana"), zona=z))
        return r

    def aviso(self):
        """Lo que está esperando algo de ti: lo que hay a medias o los chats que cortó el límite."""
        p = self.paso
        if not p: r = []
        else: c = C.brasa if p["mal"] else C.verde if p["fin"] else C.ambar; r = [self.fila(), *[self.fila((c, l), franja=c, zona=p.get("tecla") and ("tecla", p["tecla"])) for l in parte(p["texto"], self.w - (4 if p.get("tecla") else 2), 6)]]
        return r + [self.botones(("cancela", L("Cancelar", "Cancel")), franja=c)] if p and not p["fin"] else r + self.sin_cuota()

    def sin_cuota(self):
        """Los chats que cortó el límite: la hora a la que se les dirá «Continue» y la pregunta por los que no van a seguir solos."""
        a, v, h, r = self.plan["a"], self.parados(), self.hora_cuota(), []; duda = self.dudas(); resto = [e for e in self.cortados() if e["clave"] not in a]
        t = lambda s, c=C.brasa, z=None: [self.fila((c, x), franja=C.ambar if c == C.ambar else C.brasa, zona=z) for x in parte(s, self.w - (4 if z else 2), 3)]
        for x in sorted({x for k, (x, _) in a.items() if self.ent(k)}): n = sum(y == x for y, _ in a.values()); r += t(f"Continue {cu.alas(x)}: {n} chat{'s' * (n > 1)}", C.ambar, ("hora", x))
        n = len(duda or v or resto); chats = L(f"{n} chat{'s' * (n > 1)} ", f"{n} chat{'s' * (n > 1)} ")
        if duda: r += t(chats + L(f"parado{'s' * (n > 1)}. ¿Que siga{'n' * (n > 1)}", "stopped. Carry on") + (L(f" cuando vuelva la cuota, {cu.alas(h)}", f" when the quota is back, {cu.alas(h)}") if h else "") + "?") + [self.botones(("si", L("Sí", "Yes")), ("no", "No"), franja=C.brasa)]
        elif v and not h: r += t(chats + L(f"parado{'s' * (n > 1)}", "stopped")) + [self.botones(("todos", "Continue all"), ("varios", L("A una hora…", "At a set time…")), franja=C.brasa)]
        elif resto:
            r += t(chats + L("sin cuota", "out of quota"))
            solos = len(resto) > len(v) and h < time.time() + 86400                       # a más de un día, Claude Code tampoco los retoma
            r += t((L(f"Sigue{'n' * (n > 1)} solo{'s' * (n > 1)} {cu.alas(h)}", f"They go on {cu.alas(h)}") if solos else L(f"Vuelve a haber {cu.alas(h)}", f"It is back {cu.alas(h)}")) if h else L("Ya hay cuota, a ver si siguen", "Quota is back, let's see"), C.gris)
            if h and (b := self.remedios()): r.append(self.botones(*b, franja=C.brasa))
        return [self.fila(), *r] if r else []

    def remedios(self): return []                                                        # botones para cuando se acaba la cuota

    def tono(self, z, pane=None): return C.elegido if self.foco and self.sel == z else C.vista if pane and pane == self.hueco else ""

    def de_chat(self, i, e, alto):
        est, z = e.get("est"), ("chat", e["clave"])
        p, c = dict(trabaja=(L("trabajando", "working"), C.frio), pregunta=(L("te pregunta", "asks you"), C.ambar), cuota=(L("sin cuota", "no quota"), C.brasa), abre=(L("abriendo", "opening"), C.gris)).get(est) or ((L("dormido", "asleep"), C.tenue) if not est else (L("ha acabado", "done"), C.verde) if e.get("desde", 0) > self.visto.get(e["clave"], 0) > 0 else (L("en espera", "idle"), C.gris))
        if est and not e.get("pane"): p = L("otra ventana", "other window")
        elif est not in (None, "trabaja") and (h := self.plan["a"].get(e["clave"])): p, c = f"Continue {cu.cuando(h[0])}", C.ambar
        o = dict(zona=z, franja=c if est else "", fondo=self.tono(z, e.get("pane"))); t = limpia(e.get("titulo") or "") or e.get("nota") or L("Sin título", "Untitled"); t = "  " + (t if e["cli"] == "claude" else f"{ch.NOMBRE[e['cli']]}: {t}")
        n = [(C.tenue, f"{i} " if i < 10 else "  "), (C.tinta + C.negrita if est else C.gris, os.path.basename(e["cwd"]) or e["cwd"])]
        if alto == 1: return [self.fila(*n, (C.gris, t), der=(c, p), **o)]
        m = self.mem.get(e["clave"], 0) if est else 0
        return [self.fila(*n, der=(c, p), **o), self.fila((C.gris if est else C.tenue, t), der=(C.tenue, tam(m)) if m else (), **o)]

    def de_prueba(self, t):
        z, s = ("prueba", t["id"]), " " + dura(t["seg"]) if t["seg"] >= 60 else ""             # con segundos habría que redibujar sin parar
        d, c = {"cola": (L("en cola", "queued") + s, C.ambar), "pausa": (L("en pausa", "paused") + s, C.ambar), "parando": (L("parando", "stopping"), C.brasa), "resto": (L(f"abierto {tam(t['mem'])}", f"open {tam(t['mem'])}"), C.gris)}.get(t["est"], (tam(t["mem"]) + s, C.gris))
        return self.fila((C.tinta, limpia(t["orden"]).split(" ")[0] if t["clase"] == "orden" else pal(t["clase"])), (C.gris, f" {t['proy']}"), der=(c, d), zona=z, franja=c if t["est"] in ("cola", "pausa", "parando") else "", fondo=self.tono(z))

    def botones(self, *v, franja=""):
        """Botones en una línea, cada uno con su fondo. La tecla solo se enseña cuando el panel tiene el teclado; si no caben, van sin márgenes."""
        ts = [[(C.tinta + C.negrita, k), (C.tinta, f" {t}" if t else "")] if self.foco and len(k) == 1 else [(C.tinta, t[:1].upper() + t[1:] or k)] for k, t in v]
        m = " " * (sum(ancho(x) for t in ts for _, x in t) + 3 * len(v) - 1 <= self.w - 2); x, segs, zs = 2, [], []
        for t, (k, _) in zip(ts, v):
            n = sum(ancho(y) for _, y in t) + 2 * len(m); segs += [*((c + C.boton, y) for c, y in [("", m), *t, ("", m)]), ("", " ")]; zs.append((x, x + n - 1, ("tecla", k))); x += n + 1
        return self.fila(*segs, franja=franja, zona=zs)

    def abajo(self): return [("n", L("nuevo", "new")), ("h", L("anteriores", "earlier")), ("?", "")]

    def pie(self):
        if self.msg and time.time() < self.msg_fin: return [self.fila((C.ambar, l), franja=C.ambar) for l in parte(self.msg, self.w - 2, 6)]
        if not self.foco: return [self.botones(*self.abajo()), self.fila((C.tenue, L("F12 pasa el teclado a esta lista", "F12 gives this list the keyboard")))]
        tipo, cual = self.sel or ("", ""); e = self.ent(cual) if tipo == "chat" else None; r = self.fila((C.tenue, L("F12 vuelve al chat", "F12 goes back to the chat")))
        if e and e.get("est"): r = self.botones(*[("c", L("que siga", "carry on"))] * (e["est"] == "cuota"), ("d", L("dormir", "sleep")), ("x", L("cerrar", "close")))
        elif e: r = self.botones(("c", L("abrir y que siga", "open and carry on")), ("x", L("quitar", "remove")))
        elif tipo == "prueba": r = self.botones(("p", L("pausar o reanudar", "pause or resume")), ("k", L("parar", "stop")))
        elif tipo == "term": r = self.botones(("x", L("cerrar", "close")))
        return [r, self.botones(*self.abajo())]

    def suceso(self):
        """Lo último que hizo el guardián, durante media hora."""
        for l in reversed(lee(f"{RUN}/eventos").splitlines()[-40:]):
            f = l.split("\t")
            if len(f) < 4 or f[1] not in ("para", "pausa", "sin sitio"): continue
            try: hace = time.time() - time.mktime(time.strptime(f[0], "%Y-%m-%d %H:%M:%S"))
            except ValueError: continue
            if hace > 1800: return []
            q = {"para": L("paré", "I stopped"), "pausa": L("pausé", "I paused"), "sin sitio": L("sin sitio para", "no room for")}[f[1]]
            que = re.sub(r"^(«.*?» de |“.*?” in )", L("una prueba de ", "a test in "), f[2])                              # la orden entera no cabe ni dice nada: está en «blazt eventos»
            return [self.fila(), *[self.fila((C.gris, x)) for x in parte(f"{f[0][11:16]} {q} {que}: {f[3]}", self.w - 2, 3)]]
        return []

    def cuerpo_menu(self, m):
        n = self.w - 3; r = [self.fila((C.tinta + C.negrita, m["tit"])), self.fila()]
        if m.get("libre"): r += [*[self.fila((C.gris, x)) for x in m["libre"].split("\n")], self.fila()]
        if "texto" in m:
            t = m["texto"] + "▏"; r += [self.fila((C.tinta, t[i:i + n])) for i in range(0, len(t), n)]
            return r, len(r) - 1, [self.fila((C.tenue, m["pie"]))]
        foco = 0
        for i, (t, d, _) in enumerate(m["filas"]):
            o = dict(zona=("menu", i), fondo=C.elegido if i == m["sel"] else "")
            if i == m["sel"]: foco = len(r)
            r.append(self.fila((C.tenue, f"{i + 1} " if i < 9 else "  "), (C.tinta, t), **o))
            r += [self.fila((C.gris, "  " + x), **o) for x in d.split("\n") if x]
        return r, foco, [self.botones(*[(k, t) for k, (t, _) in m.get("teclas", {}).items()])] * ("teclas" in m) + [self.fila((C.tenue, L("Intro elige, Esc vuelve", "Enter picks, Esc goes back")))]

    def cuerpo_lista(self, sitio):
        """Los chats van primero; de las pruebas se enseñan las que quepan."""
        pie = [*self.suceso(), self.fila(), *self.pie()]; otras = [self.de_prueba(t) for t in self.pruebas()]
        otras += [self.fila((C.tinta, k["nombre"]), (C.gris, " Docker"), der=(C.gris, tam(k["mem"]))) for k in [k for k in (self.g or {}).get("contenedores", []) if k["mem"] >= 600][:3]]
        n, queda = len(self.ents), sitio - len(pie) - len(self.terms) - 2 * bool(otras); alto = 2 if 2 * n + min(3, len(otras)) <= queda else 1; r, foco = [], 0
        if not n: r = [self.fila((C.tinta, L("Aún no hay ningún chat.", "No chats yet."))), self.fila((C.gris, L("Pulsa Nuevo para abrir uno.", "Press New to open one.")))]
        for i, e in enumerate(self.ents, 1):
            if self.sel == ("chat", e["clave"]): foco = len(r)
            r += self.de_chat(i, e, alto)
        for p in self.terms:
            z = ("term", p["id"]); r.append(self.fila((C.tinta, "  terminal " if not p["clave"] else f"  {p['com']} "), (C.gris, p["cwd"].replace(CASA, "~")), zona=z, fondo=self.tono(z, p["id"])))
        if otras:
            caben = max(3, queda - alto * n); cola = sum(t["est"] == "cola" for t in self.pruebas())
            pie = [self.fila(), self.fila((C.gris, L("Pruebas", "Tests")), der=(C.gris, L(f"{len(otras) - cola} en marcha, {cola} en cola", f"{len(otras) - cola} running, {cola} queued")) if len(otras) > caben else ()), *otras[:caben], *pie]
        return r, foco, pie

    def dibuja(self):
        cab = self.cabeza(); cuerpo, foco, pie = self.cuerpo_menu(self.menu) if self.menu else self.cuerpo_lista(self.h - len(cab))
        sitio = max(3, self.h - len(cab) - len(pie))
        if len(cuerpo) > sitio:
            self.pos = max(0, min(max(self.pos, foco - sitio + 2), max(0, foco - 1), len(cuerpo) - sitio)); cuerpo = cuerpo[self.pos:self.pos + sitio]
        else: self.pos = 0
        fs = (cab + cuerpo + [self.fila()] * (sitio - len(cuerpo)) + pie)[:self.h]
        if self.boton: fs = self.hunde(fs)
        self.zonas = {i + 1: z for i, (_, z) in enumerate(fs) if z}; ls = [l for l, _ in fs]
        if len(self.antes) != len(ls): self.antes = [None] * len(ls)
        sal = "".join(f"\x1b[{i + 1};1H{l}" for i, l in enumerate(ls) if l != self.antes[i]); self.antes = ls
        if sal: sys.stdout.write("\x1b[?2026h" + sal + "\x1b[?2026l"); sys.stdout.flush()

    def mide(self):
        t = os.get_terminal_size(); self.w, self.h, self.antes = t.columns, t.lines, []
        vw, z, foco = map(int, tmux("display-message", "-p", "-t", "%0", "#{window_width} #{window_zoomed_flag} #{pane_active}").split())       # lo que se ha pulsado justo antes de cambiar el tamaño aún puede no haber llegado a self.foco
        if vw < ESTRECHO:
            if not z: tmux("resize-pane", "-Z", "-t", "%0" if foco or not self.hueco else self.hueco)
        elif z: tmux("resize-pane", "-Z", "-t", "%0")
        elif self.w != ANCHO: tmux("resize-pane", "-t", "%0", "-x", ANCHO)

    def corre(self):
        r, w = os.pipe(); os.set_blocking(w, False); os.set_blocking(r, False); signal.set_wakeup_fd(w); signal.signal(signal.SIGWINCH, lambda *_: None)
        ant = termios.tcgetattr(0); tty.setraw(0); sys.stdout.write("\x1b[?25l\x1b[?7l\x1b[?1000h\x1b[?1006h\x1b[?1004h\x1b[2J")
        try:
            tmux("set-option", "-pu", "-t", "%0", "window-style"); self.pide_color()              # con un estilo propio, tmux contestaría con ese color y no con el de la ventana
            if select.select([0], [], [], .3)[0]: self.entrada(os.read(0, 4096))
            if not self.color: self.viste([22, 24, 30])
            self.refresca(True); self.foco = tmux("display-message", "-p", "-t", "%0", "#{pane_active}").strip() == "1"; self.mide()
            if self.ents: self.sel = ("chat", self.ents[0]["clave"])
            while True:
                if self.miran: self.dibuja()
                l, _, _ = select.select([0, r, *self.tg.oreja(), *([self.busca.stdout] if self.busca else [])], [], [], .04 if self.boton else max(.1, min(2, self.msg_fin - time.time() + .05) if self.msg_fin > time.time() else 2) if self.miran else 30)
                try:
                    if r in l: os.read(r, 512); self.mide()
                    if any(x in l for x in self.tg.oreja()): self.tg.oido(self.aparte)
                    if 0 in l:
                        b = os.read(0, 4096)
                        if not b: return
                        self.entrada(b)
                    if self.busca and self.busca.stdout in l: self.elegida()
                    self.aprieta(); self.presta_teclado()
                    self.refresca()
                except RuntimeError as e: self.di(str(e)); self.t_p = 0
        finally:
            sys.stdout.write("\x1b[?25h\x1b[?7h\x1b[?1000l\x1b[?1006l\x1b[?1004l\x1b[0m"); sys.stdout.flush(); termios.tcsetattr(0, termios.TCSADRAIN, ant)


def main(mal=""):
    if os.environ.get("BLAZT_DEPURA"): import faulthandler; faulthandler.register(signal.SIGUSR1, open(f"{ESTADO}/pila.log", "a"))
    try:
        p = Panel()
        if mal: p.di(L(f"Tu extra.py falla y sigo sin él: {mal}", f"Your extra.py fails, so I go on without it: {mal}"), 60)
        p.corre()
    except Exception:
        with open(f"{ESTADO}/panel.log", "a") as f: f.write(time.strftime("%F %T\n") + traceback.format_exc() + "\n")
        time.sleep(1); raise                 # tmux lo vuelve a levantar
