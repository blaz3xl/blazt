"""El guardián de memoria. Hace lo de src/blaztd.c y src/blazt-sh.c, pero a la manera de Windows: en vez de envolver cada orden, la ve nacer,
la mete en su propio grupo (Job Object) y desde ahí la mide, la deja en cola, la pausa o la para. Así vale igual para Bash y para PowerShell, no
hay que tocar los ajustes de ningún agente y, si el guardián falla, las órdenes se ejecutan como siempre."""
import fcntl, json, os, select, signal, socket, subprocess, sys, threading, time, traceback
from . import windows as w
from .base import BLAZT, CASA, ESTADO, L, RUN, dura, escribe, lee, lee_json, relee_idioma, tam
from .clasifica import LIGERO, PESADO, SERVIDOR, clasifica, ensena, orden_de_powershell, orden_original

CONF = os.environ.get("BLAZT_CONF") or f"{CASA}/.config/blazt/blazt.conf"
SIMULA = os.environ.get("BLAZT_PROC") or ""                       # carpeta con una memoria de mentira, para las pruebas
YO = w._k.GetCurrentProcessId()
SOLO = int(os.environ.get("BLAZT_SOLO") or 0)                     # para las pruebas: solo mira lo que cuelgue de ese proceso
AGENTES, SHELLS = ("claude", "codex", "opencode"), ("bash", "sh", "cmd", "powershell", "pwsh")
DORMIDOS, APRENDIDO, EVENTOS = f"{RUN}/dormidos.json", f"{ESTADO}/aprendido.json", f"{ESTADO}/eventos.log"
SITIO, FALTA_TURNO, FALTA_MEMORIA = range(3)
GUION_PS = "CLAUDE_CODE_SHELL_LAUNCHER_SCRIPT"

CONSEJO = {
    "vitest": ("limita los procesos con «--maxWorkers=2» o pasa solo los archivos que has tocado", "limit the processes with “--maxWorkers=2” or pass only the files you touched"),
    "jest": ("usa «--maxWorkers=2» o pasa solo los archivos que has tocado", "use “--maxWorkers=2” or pass only the files you touched"),
    "pytest": ("lánzalo por carpetas o archivos, y si usas xdist baja a «-n 2»", "run it by folders or files, and if you use xdist go down to “-n 2”"),
    "playwright": ("usa «--workers=1» y un solo navegador, por ejemplo «--project=chromium»", "use “--workers=1” and a single browser, for example “--project=chromium”"),
    "pruebas": ("lanza solo los archivos afectados o limita los procesos en paralelo a 2", "run only the affected files or limit the parallel processes to 2"),
    "build": ("compila un solo paquete, o limita Node con NODE_OPTIONS=--max-old-space-size=2048", "build a single package, or limit Node with NODE_OPTIONS=--max-old-space-size=2048"),
    "tipos": ("comprueba un solo paquete, o limita Node con NODE_OPTIONS=--max-old-space-size=2048", "check a single package, or limit Node with NODE_OPTIONS=--max-old-space-size=2048"),
    "docker-build": ("construye un servicio cada vez, por ejemplo «docker compose build backend»", "build one service at a time, for example “docker compose build backend”"),
    "gradle": ("usa «--no-daemon --max-workers=2» y baja la memoria con -Dorg.gradle.jvmargs=-Xmx1536m", "use “--no-daemon --max-workers=2” and lower the memory with -Dorg.gradle.jvmargs=-Xmx1536m"),
    "cargo": ("usa «-j 2»", "use “-j 2”"),
    "emulador": ("usa un solo emulador a la vez y con menos memoria, por ejemplo «-memory 2048»", "use a single emulator at a time and with less memory, for example “-memory 2048”")}
CONSEJO["cypress"] = CONSEJO["playwright"]


def ajustes():
    c = dict(reserva_mb=2500, pausa_mb=1600, parada_mb=900, max_pesados=2, espera_max_min=25, pausa_max_min=15, tope_pruebas_pct=55, aviso_cmd="", reglas=[])
    for l in lee(CONF).splitlines():
        k, ig, v = l.split("#")[0].partition("="); k, v = k.strip(), v.strip()
        if k == "regla":
            t, mb, tipo = ([x.strip() for x in v.split("|")] + ["", ""])[:3]
            if t and mb.isdigit(): c["reglas"].append((t, int(mb), SERVIDOR if "servidor" in tipo else LIGERO if "ligero" in tipo else PESADO))
        elif k == "aviso_cmd": c[k] = v
        elif k in c and v.lstrip("-").isdigit(): c[k] = int(v)
    c["max_pesados"] = max(1, c["max_pesados"])
    if not 10 <= c["tope_pruebas_pct"] <= 90: c["tope_pruebas_pct"] = 55
    return c


def proyecto(cwd):
    """La carpeta con .git más cercana, o la propia."""
    p = cwd
    while len(p) > 3:
        if os.path.exists(p + "/.git"): return os.path.basename(p)
        p = os.path.dirname(p)
    return os.path.basename(cwd) or cwd


class Orden:
    def __init__(self, raiz, c, orden, cli="manual", pid_cli=0, ses="", cwd="", nace="", con=None):
        self.id = f"{int(time.time() * 1000):x}-{raiz}"; self.raiz, self.nace, self.con = raiz, nace, con
        self.cli, self.pid_cli, self.ses, self.proy = cli, pid_cli, ses, proyecto(cwd); self.tipo, self.mb, self.clase, self.firma, self.orden = c.tipo, c.mb, c.clase, c.firma, ensena(orden)
        self.est, self.grupo, self.asa, self.dormidos, self.err = "nuevo", None, None, [], 0
        self.llega = self.inicio = self.pico_en = time.monotonic(); self.pausa_desde = self.pausado = self.dicho_en = self.ocioso_desde = self.cpu_en = self.cpu = 0
        self.mem = self.pico = self.cpu_pct = 0; self.salida = None; self.matando = self.manual = self.anidado = False

    def corto(self):
        o = self.orden if len(self.orden) <= 60 else self.orden[:57] + "…"; quien = f" ({self.cli})" * bool(self.cli)
        return L(f"«{o}» de {self.proy}{quien}", f"“{o}” in {self.proy}{quien}")

    def di(self, txt):
        """Se lo escribe al agente entre lo que saca la orden. En otro hilo: si nadie vacía la tubería, el guardián no se queda esperando."""
        t = "".join(f"[blazt] {l}\n" for l in txt.split("\n"))
        if self.con: return self._manda(t)
        def f():
            v = w.Voz(self.raiz, self.err)
            try: v.di(t)
            finally: v.calla()                                      # no se queda abierta: el agente espera a que se cierre para dar la orden por acabada
        h = threading.Thread(target=f, daemon=True); h.start(); h.join(.4)

    def _manda(self, t):
        try: self.con.sendall(t.encode())
        except OSError: pass

    def pesa(self): return self.tipo == PESADO or self.mem >= 600
    def de_docker(self): return self.firma.startswith("docker")     # gasta fuera: aquí solo vive el cliente


class Guardian:
    def __init__(self):
        self.c, self.v, self.vistas, self.avisos, self.apr = ajustes(), [], {}, [], lee_json(APRENDIDO, {}); self.nivel = 0; self.nivel_desde = self.ult = self.ahogo = self.guardado = self.registrado = self.latido = 0.
        self.hora_conf = 0; self.sucio, self.fuera, self.ps, self.cons, self.primera = False, False, {}, {}, True; self.mira_maquina(); self.tope = self.total * self.c["tope_pruebas_pct"] // 100

    # ---------- lecturas ----------
    def mira_maquina(self):
        if SIMULA: d = lee_json(f"{SIMULA}/memoria.json", {}); self.total, self.disp, self.swap_t, self.swap_l = d.get("total", 16000), d.get("disp", 9000), 4000, 3900
        else: self.total, self.disp, self.swap_t, self.swap_l = w.memoria()

    def calcula_nivel(self):
        c, n = self.c, 0
        if self.disp < c["reserva_mb"]: n = 1
        if self.disp < c["pausa_mb"]: n = 2
        if self.disp < c["parada_mb"]: n = 3
        if n != self.nivel:
            if n >= 2 or self.nivel >= 2: self.evento("nivel", self.nivel_txt(n), L(f"{tam(self.disp)} libres", f"{tam(self.disp)} free"))
            self.nivel, self.nivel_desde = n, self.ya

    def nivel_txt(self, n): return (L("tranquilo", "fine"), L("justo", "tight"), L("lleno", "full"), L("límite", "critical"))[n]

    def evento(self, que, quien, por=""):
        l = "\t".join((time.strftime("%Y-%m-%d %H:%M:%S"), que, quien, por)) + "\n"
        for f in (f"{RUN}/eventos", EVENTOS):
            try:
                if os.path.exists(f) and os.path.getsize(f) > 1 << 20: os.replace(f, f + ".1")
                with open(f, "a", encoding="utf-8") as h: h.write(l)
            except OSError: pass

    # ---------- lo aprendido ----------
    def clave(self, t): return f"{t.proy}|{t.firma}"

    def aprende(self, t):
        s = self.ya - t.inicio - t.pausado; k = self.clave(t)
        if t.matando or t.anidado or t.de_docker() or t.firma == "orden" or t.salida and s < 20 and t.pico < self.esperado(t) or t.tipo == LIGERO and t.pico < 400 and k not in self.apr: return
        p1, _, d, n = self.apr.get(k, (t.pico, 0, s, 0)); self.apr[k] = [t.pico, p1, int((d * 2 + s) / 3), n + 1]; self.sucio = True
        while len(self.apr) > 512: self.apr.pop(next(iter(self.apr)))

    def esperado(self, t): a = self.apr.get(self.clave(t)); return max(a[:2]) * 9 // 8 if a else t.mb

    def pendiente(self, t):
        """Lo que aún puede crecer. Si lleva un minuto sin crecer, casi nada."""
        e = self.esperado(t); return e // 10 if self.ya - t.inicio > 90 and self.ya - t.pico_en > 60 else max(0, e - t.mem)

    # ---------- ver nacer las órdenes ----------
    def busca(self):
        ps = self.ps; ag = {p for p, x in ps.items() if x[1].lower() in AGENTES}
        if SOLO: ag &= set(w.arbol([SOLO], ps))
        self.agentes = ag
        for pid, (padre, nom, nace, _) in ps.items():
            if padre not in ag or nom.lower() not in SHELLS or (pid, nace) in self.vistas: continue
            try: self.vistas[pid, nace] = self.lee_orden(pid, padre, nom.lower(), nace)
            except Exception: self.vistas[pid, nace] = None; self.falla()
        for k in [k for k in self.vistas if ps.get(k[0], (0, 0, 0))[2] != k[1]]: del self.vistas[k]
        for k, t in self.vistas.items():                            # lo ligero solo se vigila si dura: «ls» ni se entera
            if t and t.est == "nuevo" and (t.tipo != LIGERO or self.edad(k[1]) > 2): self.acoge(t)

    def edad(self, nace): return time.time() - w.nacido(nace)

    def lee_orden(self, pid, padre, nom, nace):
        """Qué orden es, o None si no lo es: los agentes abren también así sus servidores MCP, sus hooks y su barra de estado."""
        f = w.ficha(pid, True); cli = self.ps[padre][1].lower(); e = f.get("env", {}); a = w.parte(f.get("linea", "")); ps = nom not in ("bash", "sh"); txt = None
        if not f or e.get("BLAZT_OFF"): return None
        if GUION_PS in e: txt = orden_de_powershell(e[GUION_PS])
        elif len(a) > 2:
            i = next((i for i, x in enumerate(a) if x.lower() in ("-c", "-lc", "-ic", "-command", "/c")), 0)
            if i and i + 1 < len(a) and (cli != "claude" or "shell-snapshots/" in a[i + 1] or "pwd -P" in a[i + 1]): txt = " ".join(a[i + 1:]) if ps else orden_original(a[i + 1])
        if not txt: return None
        c = clasifica(txt, ps); ses = e.get("CLAUDE_CODE_SESSION_ID") or e.get("CODEX_THREAD_ID") or ""
        t = Orden(pid, c, txt, cli, padre, ses, w.posix(f["cwd"]), nace); t.err = f["err"]
        for x in [x for x in self.avisos if x[0] in (ses, padre)]: t.di(x[1]); self.avisos.remove(x)
        for tx, mb, tipo in self.c["reglas"]:
            if tx in t.orden: t.tipo, t.mb = tipo, mb
        if c.agente and t.tipo != PESADO: return None               # otro agente no es una prueba: sus órdenes harán cola una a una
        self.experiencia(t); return t

    def experiencia(self, t):
        a = self.apr.get(self.clave(t))
        if a and a[3] >= 2:                                         # manda sobre la tabla
            if t.tipo == LIGERO and min(a[:2]) >= 1000 and a[2] >= 8: t.tipo = PESADO
            elif t.tipo == PESADO and max(a[:2]) < 350: t.tipo = LIGERO

    def acoge(self, t):
        """La mete en su grupo con todo lo que ya haya lanzado y, si tiene que esperar, la deja quieta."""
        t.grupo = w.Grupo(); t.asa = w._k.OpenProcess(w.u32(0x1000), 0, w.u32(t.raiz)); dentro = set()
        for _ in range(5):
            faltan = [p for p in w.arbol([t.raiz], self.ps, {YO}) if p not in dentro]         # si a este lo ha puesto en marcha la propia orden, que no se congele a sí mismo
            if not faltan: break
            for p in faltan: dentro.add(p); t.grupo.mete(p)
            self.ps = w.procesos()
        for o in self.v:
            if t.pid_cli and o.grupo and t.pid_cli in o.grupo.pids(): o.anidado = True
        if not t.grupo.pids(): t.est = "fuera"; return self.suelta(t)      # ya había acabado
        self.v.append(t); t.llega = self.ya
        if t.tipo != LIGERO: self.mira_maquina(); self.calcula_nivel()
        if not self.primera and self.debe_esperar(t): t.est = "cola"; self.reparte()
        else: self.arranca(t)
        if t.est == "cola": self.duerme(t)

    def debe_esperar(self, t): return t.tipo == PESADO or t.tipo == SERVIDOR and (self.esperado(t) >= 3000 or self.nivel >= 2)

    # ---------- acciones ----------
    def duerme(self, t):
        for _ in range(8):
            nuevos = [p for p in (t.grupo.pids() if t.grupo else []) if p not in t.dormidos]
            if not nuevos: break
            t.dormidos += w.congela(nuevos)
            if not set(nuevos) & set(t.dormidos): break
        self.apunta_dormidos()

    def despierta(self, t): w.congela(t.dormidos, False); t.dormidos = []; self.apunta_dormidos()

    def apunta_dormidos(self): escribe(DORMIDOS, json.dumps([[p, self.ps[p][2]] for t in self.v for p in t.dormidos if p in self.ps]))      # si el guardián muere, el siguiente los despierta

    def pausa(self, t, por, manual=False):
        t.est, t.pausa_desde, t.manual, self.ult = "pausa", self.ya, manual, self.ya; self.duerme(t)
        t.di(L(f"PAUSADO: {por} Se reanuda solo; no lo mates ni lo relances.", f"PAUSED: {por} It resumes by itself; do not kill it or run it again.")); self.evento("pausa", t.corto(), por)

    def sigue(self, t):
        d = dura(self.ya - t.pausa_desde); t.pausado += self.ya - t.pausa_desde; t.est, t.manual, self.ult = "corre", False, self.ya; self.despierta(t)
        t.di(L(f"REANUDADO: ha estado {d} en pausa por falta de memoria. Si ves errores de tiempo agotado, repite la orden antes de darlos por buenos.", f"RESUMED: it was paused for {d} because memory ran short. If you see timeout errors, repeat the command before trusting them."))
        self.evento("reanuda", t.corto(), L(f"tras {d}", f"after {d}"))

    def mata(self, t, por, manual=False):
        viva = t.raiz in self.ps or bool(t.con); c = CONSEJO.get(t.clase); c = L(*c) if c else L("divídelo en partes más pequeñas o baja el paralelismo", "split it into smaller parts or lower the parallelism")
        if viva:
            t.di(L("PARADO a propósito para que no se bloquee el ordenador. No es un fallo de tu código ni de la prueba.", "STOPPED on purpose so that the computer does not freeze. It is not a fault in your code or in the test.") + L("\nMotivo: ", "\nReason: ") + por +
                 L(f"\nQué hacer: no lo repitas igual, porque se pararía otra vez; {c}. Lánzalo así ahora mismo: si hay otra prueba en marcha, esperará su turno solo.", f"\nWhat to do: do not repeat it as it is, because it would be stopped again; {c}. Run it like that right now: if another test is running, it will wait its turn by itself."))
        else: self.avisos.append((t.ses or t.pid_cli, L(f"AVISO: he cerrado los procesos que seguían abiertos de {t.corto()} para que no se bloquee el ordenador. {por}", f"NOTICE: I closed the processes still open from {t.corto()} so that the computer does not freeze. {por}")))
        if t.grupo: t.grupo.mata(137)
        t.matando, t.dormidos, self.ult = True, [], self.ya; self.evento("para", t.corto(), por)
        if not manual: self.avisa_fuera(L(f"blazt ha parado una orden de {t.proy} ({t.cli}): {por}", f"blazt stopped a command in {t.proy} ({t.cli}): {por}"))

    def avisa_fuera(self, x):
        """Para tu programa («aviso_cmd»). Sale del ordenador: lleva el proyecto y el motivo, nunca la orden, que puede llevar claves."""
        if self.c["aviso_cmd"]:
            try: subprocess.Popen([self.c["aviso_cmd"], x], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError: self.falla()

    # ---------- turnos ----------
    def hay_sitio(self, t):
        pend = n = 0
        for j in self.v:
            if j is t or j.matando or j.est not in ("corre", "pausa") or not j.pesa(): continue
            parada = j.ocioso_desde and self.ya - j.ocioso_desde > 60 and not j.de_docker()                # un minuto sin usar CPU: ya no estorba
            if j.tipo == PESADO: pend += self.pendiente(j); n += not j.anidado and not parada and self.ya - j.inicio < 1800
        e, libre = max(0, self.esperado(t) - t.mem), self.disp - pend                 # lo que ya ocupa no hay que buscárselo
        if self.nivel >= 2: return FALTA_MEMORIA
        if t.tipo == PESADO and n >= self.c["max_pesados"]: return FALTA_TURNO
        if not n:                                                   # no hay a quién esperar: si cabe por encima del límite, o ya ha esperado, arranca vigilada
            if libre - e >= self.c["parada_mb"]: return SITIO
            return SITIO if self.ya - t.llega > 45 and self.disp > self.c["pausa_mb"] + 300 else FALTA_MEMORIA
        return SITIO if libre - e >= self.c["reserva_mb"] - 500 else FALTA_MEMORIA

    def explica(self, t, pos, por):
        if t.dicho_en and self.ya - t.dicho_en < 300 or not t.dicho_en and self.ya - t.llega < 1.2: return      # esperas cortas, en silencio
        t.dicho_en = self.ya; m = max((j for j in self.v if j.est in ("corre", "pausa") and not j.matando and j.pesa()), key=lambda j: j.mem, default=None); quien = falta = ""
        if m:
            a = self.apr.get(self.clave(m)); quien = L(f" Ahora trabaja {m.corto()}: {tam(m.mem)}, lleva {dura(self.ya - m.inicio)}", f" Now running: {m.corto()}: {tam(m.mem)}, {dura(self.ya - m.inicio)} so far") + (L(f" y suele tardar {dura(a[2])}", f", usually takes {dura(a[2])}") if a and a[2] > 20 else "") + "."
        if por == FALTA_MEMORIA: falta = L(f" Quedan {tam(self.disp)} libres y esta orden suele pedir {tam(self.esperado(t))}.", f" {tam(self.disp)} free and this command usually needs {tam(self.esperado(t))}.")
        t.di(L(f"EN COLA (puesto {pos}).{falta}{quien} Arranca sola en cuanto haya sitio: no la relances ni la mates. Mientras, puedes seguir con tareas ligeras.", f"QUEUED (position {pos}).{falta}{quien} It starts by itself as soon as there is room: do not run it again or kill it. Meanwhile you can go on with light tasks."))

    def arranca(self, t):
        if t.dicho_en: d = dura(self.ya - t.llega); t.di(L(f"EMPIEZA tras {d} en cola.", f"STARTING after {d} in the queue.")); self.evento("turno", t.corto(), L(f"tras {d} en cola", f"after {d} in the queue"))
        t.est, t.inicio, t.pico_en = "corre", self.ya, self.ya
        if t.dormidos: self.despierta(t)
        if t.con: t._manda("VIA\n")

    def reparte(self):
        pos = 0
        for t in sorted((t for t in self.v if t.est == "cola" and not t.matando), key=lambda t: t.llega):
            pos += 1; por = self.hay_sitio(t); lleva = self.ya - t.llega
            if por == SITIO: self.arranca(t); pos -= 1; continue
            if lleva > self.c["espera_max_min"] * 60:
                d = dura(lleva); t.di(L(f"SIN SITIO tras {d}. He quitado este comando de la cola sin que llegara a hacer su trabajo. Sigue con otra tarea ligera y vuelve a lanzarlo dentro de unos minutos.", f"NO ROOM after {d}. I took this command off the queue before it did its job. Go on with another light task and run it again in a few minutes."))
                self.evento("sin sitio", t.corto(), L(f"tras {d}", f"after {d}")); t.matando, t.dormidos = True, []
                if t.grupo: t.grupo.mata(75)
                if t.con: t._manda("NO\n")
                continue
            self.explica(t, pos, por)
            if lleva > 600: return                                  # la primera lleva mucho: que no se le cuele nadie

    # ---------- medir y decidir ----------
    def mide(self):
        cuentan = set()
        for t in sorted(self.v, key=lambda t: -t.llega):            # las de dentro primero: lo de un agente anidado no cuenta dos veces
            if not t.grupo: continue
            pids = t.grupo.pids(); suyos = [p for p in pids if p in self.ps and p not in cuentan]; cuentan |= set(pids); t.mem = sum(self.ps[p][3] for p in suyos); x = t.grupo.cpu()
            if t.mem > t.pico * 1.05 + 10: t.pico, t.pico_en = t.mem, self.ya
            if t.cpu_en and self.ya > t.cpu_en: t.cpu_pct = int((x - t.cpu) * 100 / (self.ya - t.cpu_en)); t.ocioso_desde = 0 if t.cpu_pct >= 3 else t.ocioso_desde or self.ya
            t.cpu, t.cpu_en = x, self.ya
            if not pids: self.suelta(t)
        self.v = [t for t in self.v if t.est != "fuera"]

    def despide(self):
        """Las que han acabado. Va antes de buscar las nuevas: si una se quedó sin memoria, la siguiente, que puede venir pegada, ya se lo cuenta al agente."""
        for t in self.v:
            if t.grupo and t.est != "resto" and (t.raiz not in self.ps or self.ps[t.raiz][2] != t.nace): self.acaba(t)

    def acaba(self, t):
        if t.asa: n = w.u32(); w._k.GetExitCodeProcess(w.ptr(t.asa), w.byref(n)); t.salida = n.value
        if t.grupo.topado() and not t.matando:                      # ha muerto ella sola al no poder pedir más: se cuenta en la siguiente orden
            t.matando = True; por = L(f"{t.corto()} se quedó sin memoria: usó {tam(t.pico)} y quedaban {tam(self.disp)} libres.", f"{t.corto()} ran out of memory: it used {tam(t.pico)} and {tam(self.disp)} were free."); c = CONSEJO.get(t.clase)
            self.avisos.append((t.ses or t.pid_cli, L("AVISO: ", "NOTICE: ") + por + L(" No es un fallo de tu código. No la repitas igual", " It is not a fault in your code. Do not repeat it as it is") + (": " + L(*c) if c else "") + ".")); self.evento("para", t.corto(), por)
        if t.est != "cola": self.aprende(t)
        if t.dormidos: self.despierta(t)
        t.est = "resto"                                             # la orden ha acabado, pero puede haber dejado algo abierto

    def suelta(self, t):
        if t.asa: w.cierra(t.asa); t.asa = None
        if t.grupo: t.grupo.suelta(); t.grupo = None
        t.est = "fuera"

    def techo(self):
        """Lo que puede llegar a pedir cada orden, que lo hace cumplir Windows: por deprisa que crezca entre dos miradas, no se come los últimos 600 MB."""
        v = [t for t in self.v if t.grupo and not t.matando and t.est in ("corre", "resto")]; uso = sum(t.mem for t in v); activas = max(1, sum(t.est == "corre" for t in v))
        hueco = max(64, min(self.tope - uso, max(64, self.disp - 600))) // activas
        for t in v:
            if t.grupo.topado() and t.mem >= 200:
                por = L(f"llegó al límite de memoria para pruebas (usaba {tam(t.mem)} y quedaban {tam(self.disp)} libres).", f"it hit the memory limit for tests (it was using {tam(t.mem)} and {tam(self.disp)} were free)."); self.mata(t, por); continue
            tope = t.mem + hueco
            if abs(tope - t.grupo.tope) > max(64, t.grupo.tope // 20): t.grupo.limita(tope)

    def actua(self):
        if self.ya - self.ult < (1.5 if self.nivel == 3 else 2.5) or any(t.matando for t in self.v) and self.ya - self.ult < 6: return      # aún está soltando memoria
        libre = tam(self.disp)
        if self.nivel >= 2:                                         # 1.º lo que quedó abierto de pruebas ya terminadas y no hace nada
            r = max((t for t in self.v if t.est == "resto" and not t.matando and t.tipo == PESADO and t.mem >= 200 and t.ocioso_desde and self.ya - t.ocioso_desde > 30), key=lambda t: t.mem, default=None)
            if r: return self.mata(r, L(f"Ocupaban {tam(r.mem)} sin hacer nada y solo quedaban {libre} libres.", f"They were using {tam(r.mem)} while idle and only {libre} were free."))
        corren = sorted((t for t in self.v if t.est == "corre" and not t.matando and t.pesa() and t.mem >= 100), key=lambda t: t.inicio)
        if self.nivel == 2 and len(corren) >= 2: return self.pausa(corren[-1], L(f"solo quedan {libre} libres y {corren[0].corto()} llegó antes.", f"only {libre} are free and {corren[0].corto()} came first."))      # 2.º pausar la última
        if self.nivel == 3:                                         # 3.º parar: la más reciente de las que más gastan
            v = [t for t in self.v if not t.matando and t.est in ("corre", "pausa", "resto")]; mayor = max((t.mem for t in v), default=0)
            if mayor >= 200:
                t = max((t for t in v if t.mem * 10 >= mayor * 4), key=lambda t: t.inicio)
                return self.mata(t, L(f"solo quedaban {libre} libres y este comando usaba {tam(t.mem)} tras {dura(self.ya - t.inicio)} en marcha.", f"only {libre} were free and this command was using {tam(t.mem)} after {dura(self.ya - t.inicio)} running."))
            if self.ya - self.nivel_desde > 2.5 and self.barre(): return
        p = min((t for t in self.v if t.est == "pausa" and not t.matando and not t.manual), key=lambda t: t.inicio, default=None)
        if not p: return
        lleva = self.ya - p.pausa_desde
        if lleva > self.c["pausa_max_min"] * 60: return self.mata(p, L(f"llevaba {dura(lleva)} en pausa y no se ha liberado memoria suficiente.", f"it had been paused for {dura(lleva)} and not enough memory was freed."))
        if self.nivel == 0 and self.ya - self.nivel_desde > 3 and self.disp - self.c["pausa_mb"] > self.pendiente(p) or not corren and self.nivel <= 1 and self.disp > self.c["pausa_mb"] + 200: self.sigue(p)

    def barre(self):
        """Último recurso: algo grande que cuelga de un agente y no es ninguna orden vigilada."""
        if SIMULA: return False
        dentro = {p for t in self.v if t.grupo for p in t.grupo.pids()}; mejor, mayor = None, 400
        for pid, p in self.ps.items():
            if p[0] in self.agentes and p[1].lower() not in AGENTES and pid not in dentro:
                a = w.arbol([pid], self.ps, dentro)
                if not any(self.ps[x][1].lower() in AGENTES for x in a) and (s := sum(self.ps[x][3] for x in a)) > mayor: mejor, mayor = (p[0], a), s
        if not mejor: return False
        com = self.ps[max(mejor[1], key=lambda x: self.ps[x][3])][1]; libre = tam(self.disp)
        for x in mejor[1]: w.mata(x)
        self.avisos.append((mejor[0], L(f"AVISO: he cerrado «{com}» ({tam(mayor)}), que colgaba de esta sesión, porque solo quedaban {libre} libres. Si lo necesitas, vuelve a abrirlo con menos carga.", f"NOTICE: I closed “{com}” ({tam(mayor)}), which hung from this session, because only {libre} were free. If you need it, open it again when there is less load.")))
        self.evento("para", L(f"proceso suelto «{com}»", f"stray process “{com}”"), L(f"{tam(mayor)}; quedaban {libre} libres", f"{tam(mayor)}; {libre} were free")); self.ult = self.ya; return True

    # ---------- lo que se publica y lo que se pide ----------
    def estado(self):
        v = [t for t in self.v if t.tipo != LIGERO or t.mem >= 100 or t.est in ("cola", "resto") or self.ya - t.inicio >= 5]
        return dict(v=1, hora=int(time.time()), total=self.total, disp=self.disp, swap_t=self.swap_t, swap_l=self.swap_l, tmp=0, nivel=self.nivel, psi=0, max_pesados=self.c["max_pesados"], nivel_txt=self.nivel_txt(self.nivel), contenedores=[], trabajos=[
            dict(id=t.id, cli=t.cli, ses=t.ses, proy=t.proy, clase=t.clase, orden=t.orden, est="parando" if t.matando else t.est, tipo=t.tipo, mem=t.mem, pico=t.pico, cpu=t.cpu_pct, raiz=t.raiz, pid_cli=t.pid_cli, suele=(self.apr.get(self.clave(t)) or [0] * 3)[2],
                 seg=int(self.ya - (t.llega if t.est == "cola" else t.pausa_desde if t.est == "pausa" else t.inicio))) for t in v])

    def publica(self):
        with open(f"{RUN}/estado.n", "w", encoding="utf-8") as f: json.dump(self.estado(), f, ensure_ascii=False)
        os.replace(f"{RUN}/estado.n", f"{RUN}/estado.json")

    def atiende(self, s, l):
        """Una línea que llega por el zócalo. «TURNO» lo pide «blazt run»: se queda conectado hasta que acaba."""
        o, _, r = l.partition(" "); t = next((t for t in self.v if t.id == r), None)
        if o == "TURNO":
            pid, mb, cwd, orden = r.split("\t", 3); pid = int(pid)
            if any(t.grupo and pid in t.grupo.pids() for t in self.v): s.sendall(b"VIA\n"); return           # ya está vigilada desde fuera
            c = clasifica(orden)
            if c.tipo != PESADO: c.tipo, c.mb = PESADO, max(c.mb, 1500)
            if c.firma == "orden": c.firma = "manual:" + orden.split(" ")[0][-40:]
            t = Orden(pid, c, orden, cwd=cwd, nace=self.ps.get(pid, (0, 0, ""))[2], con=s); t.mb = int(mb) or t.mb; t.est = "cola"; self.cons[s] = t; self.v.append(t); self.experiencia(t); self.reparte(); return
        if o == "PID" and self.cons.get(s): t = self.cons[s]; t.grupo = w.Grupo(); t.raiz = int(r); t.grupo.mete(t.raiz); self.ps = w.procesos(); t.nace = self.ps.get(t.raiz, (0, 0, ""))[2]; return
        if o == "SAL": self.fuera = True; r = "OK"
        elif o == "IDIOMA": relee_idioma(); r = "OK"
        elif o == "ESTADO": r = json.dumps(self.estado(), ensure_ascii=False)
        elif not t: r = L("no encuentro ese trabajo", "I can't find that job")
        elif o == "PARA": self.mata(t, L("lo has pedido tú desde el panel de Blazt.", "the computer's owner asked for it from the panel."), True); r = L("parado", "stopped")
        elif o == "PAUSAR" and t.est == "corre": self.pausa(t, L("lo ha pedido el dueño del ordenador desde el panel.", "the computer's owner asked for it from the panel."), True); r = L("en pausa", "paused")
        elif o == "SEGUIR" and t.est == "pausa": self.sigue(t); r = L("reanudado", "resumed")
        else: r = L("ahora no se puede", "not possible right now")
        s.sendall((r + "\n").encode()); s.shutdown(socket.SHUT_WR)

    def falla(self):
        with open(f"{ESTADO}/guardian.log", "a", encoding="utf-8") as f: f.write(time.strftime("%F %T\n") + traceback.format_exc() + "\n")

    def relee(self):
        """Los ajustes, si los has cambiado."""
        try: h = os.stat(CONF).st_mtime_ns
        except OSError: h = 0
        if h != self.hora_conf: self.hora_conf, self.c = h, ajustes(); self.tope = self.total * self.c["tope_pruebas_pct"] // 100

    def vuelta(self):
        self.ya = time.monotonic(); self.ps = w.procesos(); self.relee(); self.mira_maquina(); self.calcula_nivel(); self.despide(); self.busca(); self.mide(); self.techo(); self.actua(); self.reparte(); self.primera = False
        for t in self.v:
            if t.con and t.est == "cola" and self.ya - self.latido > 8: t._manda("ESPERA\n")
        if self.ya - self.latido > 8: self.latido = self.ya
        self.publica()
        if self.sucio and self.ya - self.guardado > 20: escribe(APRENDIDO, json.dumps(self.apr, ensure_ascii=False)); self.sucio, self.guardado = False, self.ya
        if self.agentes and not SIMULA and not SOLO and self.nivel <= 1 and self.ya - self.registrado > 60:       # así, tras un corte, se sabe qué chats había
            self.registrado = self.ya; subprocess.Popen([BLAZT, "registrar"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def corre(self):
        self.ya = time.monotonic(); self.agentes = set(); f = f"{RUN}/sock"
        if os.path.exists(f): os.remove(f)
        srv = socket.socket(socket.AF_UNIX); srv.bind(f); os.chmod(f, 0o600); srv.listen(32); bufs = {}; prox = 0
        ps = w.procesos(); w.congela([p for p, n in lee_json(DORMIDOS, []) if ps.get(p, (0, 0, ""))[2] == n], False); escribe(DORMIDOS, "[]")
        self.evento("inicio", L("guardián en marcha", "guardian running"), L(f"{self.total} MB de RAM, reserva {self.c['reserva_mb']}", f"{self.total} MB of RAM, reserve {self.c['reserva_mb']}"))
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "fuera", True)); signal.signal(signal.SIGCHLD, signal.SIG_IGN)
        try:
            while not self.fuera:
                r, _, _ = select.select([srv, *bufs], [], [], max(0, prox - time.monotonic()))
                for s in r:
                    try:
                        if s is srv: n, _ = srv.accept(); n.settimeout(2); bufs[n] = b""; continue
                        b = s.recv(65536)
                        if b:
                            *ls, bufs[s] = (bufs[s] + b).split(b"\n"); self.ya = time.monotonic()
                            for l in ls: self.atiende(s, l.decode("utf-8", "replace"))
                            continue
                    except Exception as e:
                        if not isinstance(e, OSError): self.falla()
                    bufs.pop(s, None); s.close(); t = self.cons.pop(s, None)
                    if t and not t.grupo: t.est = "fuera"
                    elif t: t.con = None
                if time.monotonic() >= prox:
                    try: self.vuelta()
                    except Exception: self.falla()
                    prox = time.monotonic() + (.25 if self.nivel >= 2 else .4 if self.agentes or self.v else 1)
        finally:
            for t in self.v:                                        # no dejar nada parado ni con límite sin quien lo vigile
                if t.dormidos: w.congela(t.dormidos, False)
                if t.grupo: t.grupo.limita(0)
            escribe(DORMIDOS, "[]"); self.evento("fin", L("guardián detenido", "guardian stopped")); escribe(APRENDIDO, json.dumps(self.apr, ensure_ascii=False))
            for x in (f, f"{RUN}/estado.json"):
                if os.path.exists(x): os.remove(x)


def main(espera=False):
    """Uno solo: el segundo que se abre ve que ya hay otro y se va."""
    for d in (RUN, ESTADO): os.makedirs(d, exist_ok=True)
    with open(f"{RUN}/guardian.cerrojo", "w") as f:
        for _ in range(80 if espera else 1):        # el de antes puede estar aún yéndose
            try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB); break
            except OSError: time.sleep(.1)
        else: return 0
        Guardian().corre()
    return 0


def turno(r):
    """blazt run [--mem MB] -- orden…"""
    mb = 0
    while r and r[0][:2] == "--":
        if r[0] == "--mem" and len(r) > 1: mb = int(r[1]); r = r[1:]
        elif r[0] == "--": r = r[1:]; break
        r = r[1:]
    if not r: print(L("Falta la orden: blazt run -- npm test", "The command is missing: blazt run -- npm test")); return 2
    s = socket.socket(socket.AF_UNIX); ok = False
    try:
        s.settimeout(3); s.connect(f"{RUN}/sock"); s.sendall(f"TURNO {w.de_msys(os.getpid())}\t{mb}\t{os.getcwd()}\t{' '.join(r)}\n".encode()); s.settimeout(40); b = b""
        while not ok:                                               # si el guardián no da señales de vida, se sigue sin él
            x = s.recv(4096)
            if not x: break
            *ls, b = (b + x).split(b"\n")
            for l in map(bytes.decode, ls):
                if l == "VIA": ok = True
                elif l == "NO": return 75
                elif l != "ESPERA": print(l, file=sys.stderr, flush=True)
    except OSError: pass
    p = subprocess.Popen(r); s.settimeout(None)
    if ok:
        try: s.sendall(f"PID {w.de_msys(p.pid)}\n".encode())
        except OSError: pass
        def oye():
            while x := s.recv(4096): sys.stderr.write(x.decode(errors="replace").replace("VIA\n", "")); sys.stderr.flush()
        threading.Thread(target=oye, daemon=True).start()
    try: c = p.wait()
    except KeyboardInterrupt: c = p.wait()
    time.sleep(.1); return c if c >= 0 else 128 - c
