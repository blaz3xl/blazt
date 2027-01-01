"""Decide, leyendo una orden de shell, si es una prueba o compilación pesada, un servidor o algo ligero.
Solo mira la palabra que se ejecuta en cada orden simple: «grep vitest» no es una prueba. Es src/clasifica.h traducido a Python, más lo propio de
Windows: PowerShell, cmd, las barras al revés y los .exe, .cmd y .ps1."""
import re

LIGERO, SERVIDOR, PESADO = 0, 1, 2
TIPOS = ("ligero", "servidor", "pesado")


class Clase:
    def __init__(self): self.tipo, self.mb, self.clase, self.firma, self.agente = LIGERO, 0, "orden", "orden", False

    def apunta(self, tipo, mb, clase, ambito=""):
        if tipo < self.tipo or tipo == self.tipo and mb <= self.mb: return
        self.tipo, self.mb, self.clase = tipo, mb, clase[:23]; self.firma = (clase + (":" + ambito[:40] if ambito else ""))[:79]


def _s(t): return frozenset(t.split("|"))
def base(p): return p.rpartition("/")[2]
def _tiene(a, lista): return any(x in a for x in lista.split("|"))


PARCIAL = _s("-t|-k|-g|--grep|--testNamePattern|--testPathPattern|--tests|--changed|--lf|--last-failed|related")
def _ambito(o, i):
    """¿La prueba va dirigida a archivos o casos concretos, o a todo?"""
    for a in o[i:]:
        if a in PARCIAL or a[:1] != "-" and any(x in a for x in (".test.", ".spec.", "::", "test_", "_test.", "/")): return "parcial"
    return "todo"


GUION = _s("test|tests|testing|e2e|ci|build|bench|benchmark|benchmarks|verify|check|checks|coverage|spec|specs|smoke|qa|pytest|vitest|jest|"
           "playwright|cypress|integration|regression|stress|prueba|pruebas|ensayo|verifica|comprueba|compila")
CARPETA = _s("test|tests|__tests__|e2e|spec|specs|bench|benchmarks|pruebas")
def guion_pesado(ruta):
    """¿El nombre de un guion dice que prueba o compila? run_tests.py, test-all.mjs, runTests.js, tests/todo.sh… Palabra a palabra: «latest.py» no."""
    b = base(ruta)
    if any(p.rstrip("0123456789").lower() in GUION for p in re.split(r"[^A-Za-z0-9]+|(?<=[a-z])(?=[A-Z])", b)): return True
    return base(ruta[:-len(b) - 1]) in CARPETA if len(ruta) > len(b) + 1 else False


def _guion(c, ruta): p = guion_pesado(ruta); c.apunta(PESADO if p else LIGERO, 1500 if p else 1, "guion", base(ruta))      # es una suposición: si resulta ligero, el guardián lo aprende


NADA = _s("do|then|else|elif|if|while|until|!|{|}|time|nohup|setsid|exec|command|builtin|unbuffer|dbus-run-session|cross-env|cross-env-shell|bundle")
CON = {"sudo": "-u|-g|-p|-h|-C|-U", "doas": "-u|-g|-p|-h|-C|-U", "env": "-u|-C|-S", "nice": "-n", "ionice": "-c|-n|-p", "stdbuf": "-i|-o|-e", "xargs": "-n|-I|-P|-L|-s|-d|-a|-E", "xvfb-run": "-s|-n|-e|-f|-w",
       "taskset": "-w", "flock": "-w", "dotenv": "-e|-f|-c|-r|-v|-p", "env-cmd": "-e|-f|-c|-r|-v|-p"}
CON = {k: _s(v) for k, v in CON.items()}
AGENTES = _s("claude|codex|opencode|gemini|aider|cursor-agent|goose|crush|qwen|droid|amp")
SIN = _s("cd|echo|printf|export|set|unset|source|.|test|[|[[|true|false|mkdir|rm|cp|mv|ls|cat|head|tail|sleep|kill|pwd|for|case|esac|fi|done|function|local|return|exit|trap|wait|read|grep|rg|sed|awk|find|wc|sort|which|date")
DOCKER = _s("-e|--env|-v|--volume|-w|--workdir|-u|--user|-p|--publish|--name|--network|--net|--env-file|--entrypoint|-m|--memory|--mount|--cpus|-l|--label|--platform|-h|--hostname|--add-host|--shm-size|--pull|--index")


def _orden(o, i, c, nivel):
    n = len(o)
    def salta(i, con):                                   # las opciones que siguen; «con» son las que llevan valor
        while i < n and o[i][:1] == "-": i += 2 if o[i] in con else 1
        return i
    while True:                                          # prefijos que solo envuelven a otra orden
        while i < n and (re.match(r"(\$env:)?[A-Za-z_]\w*\+?=", o[i], re.A) or o[i][:1] == "$"): i += 2 if o[i][:1] == "$" and o[i + 1:i + 2] == ["="] else 1      # VAR=valor, $r = …
        if i >= n: return
        p = o[i]; z = p.find("@", 1)                     # vitest@latest → vitest
        if z > 0 and p[z - 1] != "/": p = p[:z]
        p = re.sub(r"\.(exe|cmd|bat|ps1)$", "", p, flags=re.I) if re.search(r"\.(exe|cmd|bat)$", p, re.I) else p
        a = base(p)
        if a[:1] == "-" or a in NADA: i += 1; continue
        if a in CON: i = salta(i + 1, CON[a]) + (a in ("taskset", "flock")); continue
        if a == "timeout": i = salta(i + 1, _s("-k|-s|--signal|--kill-after")) + 1; continue
        if a in ("npx", "bunx", "pnpx", "uvx", "pipx", "dotenvx"):
            i += 1
            while i < n and (o[i][:1] == "-" or o[i] == "run"): i += 2 if o[i] in ("-p", "--package", "--from", "--with", "--python", "-f", "--env-file") else 1
            continue
        if a in ("uv", "poetry", "pipenv", "hatch", "pdm", "rye") and i + 1 < n:
            j = salta(i + 1, ("--directory", "--project", "-C"))
            if j < n and o[j] == "run": i = salta(j + 1, _s("--with|--python|-p|--extra|--group|--env-file|--directory|--project|--package")); continue
            if j < n and o[j] in ("sync", "install", "add", "lock"): c.apunta(LIGERO, 500, "instalar", a)
            elif j < n and o[j] == "test": c.apunta(PESADO, 1800, "pytest", _ambito(o, j + 1))
            return
        break
    cmd, a1, resto = a, o[i + 1] if i + 1 < n else "", o[i + 1:]

    if cmd in AGENTES: c.agente = True; return
    if cmd == "blazt" and a1 == "run":                   # «blazt run -- orden»: pide turno a propósito
        j, mb = i + 2, 1500
        while j < n and o[j][:1] == "-":
            if o[j] == "--mem" and j + 1 < n: j += 1; mb = int(re.match(r"\d*", o[j])[0] or 0)
            j += 1
        if j < n: c.apunta(PESADO, mb if mb > 0 else 1500, "manual", base(o[j]))
        return
    if cmd.lower() in ("powershell", "pwsh"):
        for j, x in enumerate(resto):
            if x.lower() in ("-c", "-command"): return _texto(" ".join(resto[j + 1:]), c, nivel + 1, True)
            if x.lower() in ("-f", "-file"): return _guion(c, resto[j + 1]) if j + 1 < len(resto) else None
            if x[:1] != "-" and x.lower().endswith(".ps1"): return _guion(c, x)
        return
    if cmd.lower() == "cmd":
        for j, x in enumerate(resto):
            if x.lower().replace("//", "/") in ("/c", "/k"): return _texto(" ".join(resto[j + 1:]), c, nivel + 1, True)
        return
    if cmd in ("start", "Start-Process", "saps", "&", "Measure-Command", "Invoke-Expression", "iex"):
        while resto and (resto[0][:1] == "-" or not resto[0].strip("{ ")): resto = resto[1:]
        return _orden(resto, 0, c, nivel + 1) if resto and nivel < 4 else None
    if cmd in ("bash", "sh", "zsh", "dash") and resto:   # bash scripts/e2e.sh → cuenta el nombre del guion
        for j, x in enumerate(resto):
            if x[:1] != "-": return _guion(c, x)
            if "c" in x and x[1:2] != "-" and j + 1 < len(resto): return _texto(resto[j + 1], c, nivel + 1)
        return
    if cmd in ("python", "python3", "python2", "pypy3", "py") or cmd.startswith("python3."):
        for j, x in enumerate(resto):
            j += i + 1
            if x == "-c": return                         # código suelto: no sirve como firma
            if x == "-m" and j + 1 < n:
                m = o[j + 1]
                if m in ("pytest", "unittest", "tox", "nox"): c.apunta(PESADO, 1800, "pytest", _ambito(o, j + 2))
                elif m in ("mypy", "pyright"): c.apunta(PESADO, 1200, "tipos", "py")
                elif m in ("http.server", "uvicorn", "flask", "gunicorn"): c.apunta(SERVIDOR, 300, "servidor", m)
                elif m == "coverage": c.apunta(PESADO, 1800, "pytest", "cobertura")
                return
            if x[:1] != "-":
                if "manage.py" in base(x) and j + 1 < n:
                    if o[j + 1] == "test": c.apunta(PESADO, 1500, "pytest", "django")
                    elif o[j + 1] == "runserver": c.apunta(SERVIDOR, 400, "servidor", "django")
                else: _guion(c, x)
                return
        return
    if cmd in ("node", "bun", "deno", "tsx", "ts-node") and not (cmd in ("bun", "deno") and a1 in ("run", "install", "i", "add", "x", "build", "dev")):
        for j, x in enumerate(resto):
            j += i + 2
            if x == "--test" or cmd in ("bun", "deno") and x == "test": return c.apunta(PESADO, 1500, "node-test", _ambito(o, j))
            if x in ("-e", "-p", "--eval", "--print", "-pe"): return
            if x[:1] == "-": continue
            for q, mb in (("vitest", 2200), ("playwright", 2500), ("jest", 2000)):
                if q in x: return c.apunta(PESADO, mb, q, _ambito(o, j))
            return _guion(c, x)
        return
    if cmd in ("php", "ruby", "perl", "julia", "Rscript", "lua"):
        for j, x in enumerate(resto):
            if x in ("-e", "-r", "-E"): return
            if x[:1] == "-": continue
            g = base(x)
            if g in ("phpunit", "pest", "rspec") or g in ("artisan", "rails", "rake") and "".join(resto[j + 1:j + 2]).startswith("test"): c.apunta(PESADO, 1200, "pruebas", g)
            else: _guion(c, x)
            return
        return
    if cmd in ("phpunit", "pest", "rspec", "ctest", "bats", "behave", "Invoke-Pester"): return c.apunta(PESADO, 1200, "pruebas", cmd)
    if cmd in ("flutter", "dart", "swift", "rails", "rake", "mix", "zig", "stack", "cabal"):
        if _tiene(a1, "test|spec"): c.apunta(PESADO, 1800, "pruebas", cmd)
        elif _tiene(a1, "build|compile|release"): c.apunta(PESADO, 2500, "build", cmd)
        elif a1 in ("run", "server", "s", "serve", "phx.server"): c.apunta(SERVIDOR, 900, "servidor", cmd)
        return
    if cmd == "vitest": return c.apunta(SERVIDOR if a1 in ("watch", "dev", "--ui") else PESADO, 2200, "vitest", _ambito(o, i + 1))
    if cmd in ("jest", "mocha", "ava", "karma", "cypress", "wdio", "testcafe"): return c.apunta(PESADO, 2500 if cmd == "cypress" else 2000, cmd, _ambito(o, i + 1))
    if cmd == "playwright": return c.apunta(PESADO, 2500, "playwright", _ambito(o, i + 2)) if a1 in ("test", "") else None
    if cmd in ("pytest", "py.test", "tox", "nox", "nosetests"): return c.apunta(PESADO, 1800, "pytest", _ambito(o, i + 1))
    if cmd in ("tsc", "vue-tsc", "svelte-check", "pyright", "mypy"): return c.apunta(SERVIDOR if {"-w", "--watch", "--version", "-v"} & set(resto) else PESADO, 1300, "tipos", cmd)
    if cmd == "eslint": return c.apunta(PESADO, 1000, "eslint", _ambito(o, i + 1))
    if cmd in ("next", "vite", "nuxt", "astro", "remix", "ng", "gatsby", "expo", "react-native", "storybook", "webpack", "rollup", "parcel", "turbo", "nx", "lerna", "electron-builder"):
        if _tiene(a1, "build|export|bundle|compile|generate") or cmd in ("webpack", "rollup", "electron-builder", "turbo", "nx", "lerna"): c.apunta(PESADO, 2500, "build", cmd)
        elif a1 not in ("--version", "-v", "--help", "info", "telemetry"): c.apunta(SERVIDOR, 900, "servidor", cmd)
        return
    if cmd in ("gradle", "gradlew", "mvn", "mvnw", "sbt", "bazel", "buck2"): return c.apunta(PESADO, 3500, "gradle", "test" if "test" in a1 else "")
    if cmd == "cargo": return c.apunta(PESADO, 2500, "cargo", a1) if a1 in _s("build|b|test|t|clippy|check|run|r|bench|install|nextest|doc") else None
    if cmd == "go": return c.apunta(PESADO, 1200, "go", a1) if a1 in ("test", "build", "install", "vet", "run") else None
    if cmd in ("make", "gmake", "just", "mingw32-make", "nmake"):
        m, j = "", 0                                     # primer objetivo que no sea opción ni VAR=valor
        while j < len(resto) and not m:
            x = resto[j]; j += 1
            if x in ("-C", "-f", "--directory", "--file", "--makefile") or x in ("-j", "-l") and resto[j:j + 1] and resto[j][:1].isdigit(): j += 1; continue
            if x in _s("-n|--dry-run|--version|-v|--help|-h|-p|-l|--list"): return
            if x[:1] != "-" and "=" not in x: m = x
        if _tiene(m, "clean|help") or not m and cmd == "just": return
        if m in ("", "all") or guion_pesado(m) or _tiene(m, "test|build|lint|compil"): c.apunta(PESADO, 1500, "make", m)
        elif _tiene(m, "dev|serve|start|watch|run|logs") or m == "up": c.apunta(SERVIDOR, 400, "servidor", m)
        else: c.apunta(LIGERO, 1, "make", m)
        return
    if cmd in ("ninja", "cmake", "meson", "xcodebuild", "dotnet") or cmd.lower() == "msbuild":
        if _tiene(a1, "clean|help|--version") or cmd == "cmake" and a1 != "--build": return
        if cmd == "dotnet" and a1 in ("run", "watch"): return c.apunta(SERVIDOR, 900, "servidor", cmd)
        return c.apunta(PESADO, 1500, "make", "" if a1[:1] in "-/" else a1)
    if cmd == "emulator" or cmd.startswith("qemu-system"): return None if _tiene(a1, "list|version|help") else c.apunta(SERVIDOR, 5000, "emulador")
    if cmd in ("ffmpeg", "blender", "godot", "lighthouse", "remotion", "hyperfine", "k6", "locust"): return c.apunta(PESADO, 1200, cmd)
    if cmd in _s("chrome|google-chrome|google-chrome-stable|chromium|chromium-browser|brave-browser|firefox|microsoft-edge|msedge|brave"): return c.apunta(SERVIDOR, 900, "navegador", cmd)
    if cmd in _s("uvicorn|gunicorn|flask|hypercorn|nodemon|http-server|serve|live-server|wrangler|ngrok|cloudflared|celery"): return c.apunta(SERVIDOR, 400, "servidor", cmd)

    if cmd in ("docker", "podman", "docker-compose"):
        j, compose = i + 1, cmd == "docker-compose"
        while j < n:
            x = o[j]
            if x[:1] == "-": j += 2 if x in _s("-f|--file|-p|--project-name|--profile|--env-file|--project-directory|-H|--context|-c") else 1; continue
            if x in ("compose", "buildx", "image", "container"): compose |= x == "compose"; j += 1; continue
            break
        v = o[j] if j < n else ""
        if v in ("build", "bake"): return c.apunta(PESADO, 3000, "docker-build")
        if v in ("run", "exec"):                         # docker exec backend pytest: lo que pesa es lo de dentro
            k = salta(j + 1, DOCKER); d = Clase()
            if k + 1 < n: _orden(o, k + 1, d, nivel)
            if d.tipo == PESADO:
                gana = c.tipo < PESADO or d.mb > c.mb; c.apunta(PESADO, d.mb, d.clase)
                if gana: c.firma = f"docker:{d.firma[:70]}"
                return
            if v == "exec": return
        if compose and v in ("up", "run", "start", "restart", "create"): return c.apunta(PESADO, 3000, "docker-build", "up") if "--build" in o[j + 1:] else c.apunta(SERVIDOR, 900, "contenedor", "compose")
        if v in ("run", "start"): return c.apunta(SERVIDOR, 5000, "emulador", "docker") if any(_tiene(x, "android|emulator|redroid|qemu") for x in o[j + 1:]) else c.apunta(SERVIDOR, 700, "contenedor")
        return

    if cmd in ("npm", "pnpm", "yarn", "bun", "deno", "corepack"):
        j, corre = i + 1, False
        while j < n:
            x = o[j]
            if x[:1] == "-": j += 2 if x in _s("-C|--dir|--prefix|--filter|-F|-w|--workspace|--cwd|--loglevel") else 1; continue
            if not corre and x in ("npm", "pnpm", "yarn", "workspace", "workspaces", "recursive", "m"): j += 2 if x == "workspace" else 1; continue
            if not corre and x in ("run", "run-script", "task"): corre = True; j += 1; continue
            break
        if j >= n: return c.apunta(LIGERO, 800, "instalar", cmd) if cmd == "yarn" and not corre else None
        s = o[j]
        if not corre:
            if s in ("exec", "dlx", "x"): return _orden(o, j + 1 + (o[j + 1:j + 2] == ["--"]), c, nivel)
            if s in ("install", "i", "ci", "add", "update", "up", "upgrade", "dedupe", "rebuild"): return c.apunta(PESADO, 1000, "instalar", cmd)
            if s in ("t", "tst"): s = "test"
            if cmd == "npm" and s not in ("test", "start", "stop", "restart"): return                                   # npm view, npm ls…
            if s in _s("why|list|ls|outdated|view|info|config|store|cache|pack|publish|login|whoami|audit|init|create|link|remove|rm|pm"): return
        if _tiene(s, "dev|start|serve|preview|watch|storybook"): c.apunta(SERVIDOR, 1200, "servidor", s)
        elif _tiene(s, "e2e|playwright|cypress"): c.apunta(PESADO, 2500, "playwright", s)
        elif _tiene(s, "typecheck|type-check|types|tsc|lint"): c.apunta(PESADO, 1200, "tipos", s)
        elif _tiene(s, "test|cover|validate") or guion_pesado(s) and "build" not in s: c.apunta(PESADO, 2000, "pruebas", s)
        elif _tiene(s, "build|bundle|compile|dist|release|export"): c.apunta(PESADO, 2500, "build", s)
        else: c.apunta(LIGERO, 1, "guion", s)
        return
    if "/" in p or cmd.lower().endswith(".ps1"): return _guion(c, p)      # guion propio: ./scripts/run-tests.sh, .\e2e.ps1…
    if cmd in SIN: return
    c.apunta(LIGERO, 1, "orden", (f"{cmd} {a1}" if a1[:1].isalpha() and len(a1) < 14 and len(cmd) < 20 else cmd)[:39])


def _texto(s, c, nivel=0, ps=False):
    """Trocea el texto en órdenes simples y clasifica cada una; se queda con la más pesada."""
    if nivel > 3: return
    if ps: s = re.sub(r"`\r?\n", " ", s).replace("\\", "/").replace("`", "")            # en PowerShell y cmd la barra al revés es una ruta
    o, pal, pila, dq, salta, fin, p, n = [], None, [], False, False, "", 0, len(s)
    def cierra():
        nonlocal pal, salta
        if pal is not None:
            if salta: salta = False
            elif len(o) < 48: o.append(pal)
            pal = None
    def ejecuta():
        nonlocal salta
        cierra()
        if o: _orden(o[:], 0, c, nivel)
        o.clear(); salta = False
    while p < n:
        ch, sig = s[p], s[p + 1:p + 2]
        if dq:
            if ch == '"': dq = False
            elif ch == "\\" and sig and sig in '"\\$`\n': p += 1; pal = (pal or "") + (sig if sig != "\n" else "")
            elif ch == "$" and sig == "(" and s[p + 2:p + 3] != "(" and len(pila) < 32: ejecuta(); pila.append(True); dq = False; p += 1
            else: pal = (pal or "") + ch
        elif ch == "\\":
            if sig == "\n": p += 1
            elif sig: p += 1; pal = (pal or "") + sig
        elif ch == "'":
            z = s.find("'", p + 1); pal = (pal or "") + s[p + 1:z if z >= 0 else n]
            if z < 0: break
            p = z
        elif ch == '"': pal = pal or ""; dq = True
        elif ch == "#" and pal is None:
            z = s.find("\n", p); p = (z if z >= 0 else n) - 1
        elif ch == "<" and sig == "<" and s[p + 2:p + 3] != "<":                         # here-doc: su cuerpo no son órdenes
            p += 2 + (s[p + 2:p + 3] == "-")
            while s[p:p + 1] == " ": p += 1
            m = re.compile(r"[^ \n;|&)<>]*").match(s, p); fin = re.sub(r"['\"\\]", "", m[0]); p = m.end() - 1
        elif ch in "<>":
            if pal is not None and pal.isdigit(): pal = None
            cierra()
            if ch == "<" and sig == "(": ejecuta(); p += 1; pila.append(False)
            else:
                while s[p + 1:p + 2] and s[p + 1] in "<>&|": p += 1
                salta = True
        elif ch == "&" and sig == ">":
            cierra()
            while s[p + 1:p + 2] == ">": p += 1
            salta = True
        elif ch == "$" and sig == "(":
            ejecuta()
            while s[p + 1:p + 2] == "(": pila.append(False); p += 1
        elif ch == "(": ejecuta(); pila.append(False)
        elif ch == ")":
            ejecuta(); dq = pila.pop() if pila else False
            if dq: pal = ""
        elif ch in ";|&`": ejecuta()
        elif ch == "\n":
            ejecuta()
            if fin:
                q = p + 1
                while True:
                    z = s.find("\n", q); e = z if z >= 0 else n
                    if s[q:e].lstrip("\t") == fin or z < 0: p = e - 1; break
                    q = e + 1
                fin = ""
        elif ch in " \t\r": cierra()
        else: pal = (pal or "") + ch
        p += 1
    ejecuta()


def clasifica(s, ps=False): c = Clase(); _texto(s, c, 0, ps); return c


# ---------- la orden de verdad, sin lo que le pone la CLI alrededor ----------
def _palabras(s):
    """Palabras de shell, sin comillas."""
    i, n = 0, len(s)
    while True:
        while i < n and s[i] in " \t\n": i += 1
        if i >= n: return
        r, dq = [], False
        while i < n:
            ch = s[i]
            if dq:
                if ch == '"': dq = False
                elif ch == "\\" and s[i + 1:i + 2] and s[i + 1] in '"\\$`\n': i += 1; r.append(s[i] if s[i] != "\n" else "")
                else: r.append(ch)
            elif ch == "'":
                z = s.find("'", i + 1); r.append(s[i + 1:z if z >= 0 else n]); i = z if z >= 0 else n
            elif ch == '"': dq = True
            elif ch == "\\" and i + 1 < n: i += 1; r.append(s[i])
            elif ch in " \t\n": break
            else: r.append(ch)
            i += 1
        yield "".join(r)


def orden_original(crudo):
    guion, w = None, _palabras(crudo)
    if base(next(w, "").replace("\\", "/")).removesuffix(".exe") in ("bash", "sh", "zsh", "dash") and next(w, "") in ("-c", "-lc", "-ic"): guion = next(w, None)      # /bin/bash -c '…'
    ant, orden = "", None
    for x in _palabras(crudo if guion is None else guion):                                # … && eval 'orden' && pwd -P …
        if ant == "eval": orden = x
        ant = x
    return orden if orden is not None else crudo if guion is None else guion


def orden_de_powershell(guion):
    """Lo que Claude Code ha pedido a PowerShell, sin los ajustes de antes ni el código de salida de después."""
    s = re.split(r"\r?\n; ?\$_ec = ", guion)[0]; marca = "$PSStyle.OutputRendering = 'PlainText' } catch {} } }; "
    return s.partition(marca)[2] if s.startswith("try {") and marca in s else s


# ---------- lo que se enseña de una orden, en el panel y a los demás agentes: corto y sin secretos ----------
CLAVES = ("key", "token", "secret", "password", "passwd", "passphrase", "pass", "pwd", "auth", "authorization", "credentials", "cookie", "dsn")
def _clave(p, dentro=False): p = p.lower(); return any(x in p for x in CLAVES) if dentro else p.endswith(CLAVES)            # --db-password; con «dentro», también API_KEY_2
def _comillas(q, i): return 1 if q[i:i + 1] in ('"', "'") else 2 if q[i:i + 1] == "\\" and q[i + 1:i + 2] in ('"', "'") else 0


def ensena(q, tope=199):
    s, abre, tapa, par, i, n = "", "", False, False, 0, len(q)       # abre: comillas abiertas; tapa: viene el valor de algo secreto; par: viene usuario:clave
    if q.startswith("cd ") and 0 <= (z := q.find("&& ")) < 200: i = z + 3
    while i < n and len(s) < tope:
        if ord(q[i]) <= 32:
            if s and s[-1] != " ": s += " "
            i += 1; continue
        if c := _comillas(q, i):
            z = i + c
            while q[z:z + 1] == " ": z += 1
            json = q[z:z + 1] == ":" and _clave(s)                   # {"password": "…"}
            if c == 1: abre = q[i] if not abre else "" if abre == q[i] else abre
            if json:
                z += 1
                while q[z:z + 1] and q[z] in " \\\"'": z += 1
            else: z = i + c
            s += q[i:z]; i = z
            if json:
                s += "…"
                while i < n and q[i] not in "\"'\\,}": i += 1
            continue
        a = i
        while i < n and ord(q[i]) > 32 and not _comillas(q, i): i += 1
        p = q[a:i]; ver, sigue = len(p), len(p); t, u, tapa, par = tapa, par, False, False      # se enseña p[:ver] y, si algo se tapa, «…» y p[sigue:]
        def hasta_cerrar():
            nonlocal i
            while i < n and q[i] != abre: i += 1
        dos, url = p.find(":"), p.find("://"); arr = p.find("@", url) if url >= 0 else -1; ig = -1
        if t and (abre or p[0] != "-"):
            ver = 0
            if abre: hasta_cerrar()
        else:
            for k in range(1, len(p)):                               # TOKEN=…, --api-key=…, a=1,password=…
                if p[k] == "=" and _clave(re.search(r"[\w-]*$", p[:k], re.A)[0], True): ig = k + 1; break
            cab = re.match(r"[\w-]*", p, re.A).end()
            if ig >= 0: ver = ig; tapa = _comillas(q, i) == 1 and q[i] != abre
            elif arr >= 0 and "/" not in p[url + 3:arr]: ver, sigue = url + 3, arr      # postgres://usuario:clave@…
            elif u and dos >= 0: ver = dos + 1
            elif abre and dos >= 0 and cab == dos and _clave(p[:cab], True):            # "Authorization: …"
                ver = cab + 1
                if ver == len(p): tapa = True
                else: hasta_cerrar()
            elif p[0] == "-" and _clave(p) or p.lower() == "bearer": tapa = True
            elif p in ("-u", "--user"): par = True
            elif p[:2] == "-p" and ("mysql" if len(p) > 2 else "sshpass") in s: ver, tapa = (2, False) if len(p) > 2 else (ver, True)
        s += p[:ver] + ("…" + p[sigue:] if ver < len(p) else "")
    return s[:tope]
