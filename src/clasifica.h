// Decide, leyendo una orden de shell, si es una prueba o compilación pesada, un servidor o algo ligero.
// Solo mira la palabra que se ejecuta en cada orden simple: «grep vitest» no es una prueba.
#ifndef BLAZT_CLASIFICA_H
#define BLAZT_CLASIFICA_H
#include "comun.h"

enum Tipo { LIGERO = 0, SERVIDOR = 1, PESADO = 2 };

typedef struct {
  enum Tipo tipo;
  int mb;            // memoria que suele pedir si no se ha aprendido otra cosa
  char clase[24];    // vitest, pytest, docker-build…
  char firma[80];    // clase + ámbito, para aprender su consumo real
  bool agente;       // lanza a otro agente (codex exec, claude -p…): cada orden de ese agente hará su propia cola
} Clase;

#define MAXPAL 48
typedef struct { char *p[MAXPAL]; int n; } Orden;

static char *zona;           // memoria de trabajo del analizador (una sola pasada)
static size_t zona_n, zona_tope;
static void zona_ini(size_t n) { zona = malloc(n); zona_tope = zona ? n : 0; zona_n = 0; }
static bool zona_c(char c) { if (zona_n + 1 >= zona_tope) return false; zona[zona_n++] = c; return true; }

static bool es(const char *a, const char *lista) {   // ¿está a en «x|y|z»?
  size_t l = strlen(a);
  if (!l) return false;
  for (const char *p = lista; *p;) {
    const char *f = strchrnul(p, '|');
    if ((size_t)(f - p) == l && !memcmp(p, a, l)) return true;
    p = *f ? f + 1 : f;
  }
  return false;
}
static bool tiene(const char *a, const char *lista) { // ¿contiene a alguno de «x|y|z»?
  char t[48];
  for (const char *p = lista; *p;) {
    const char *f = strchrnul(p, '|');
    size_t l = (size_t)(f - p);
    if (l < sizeof t) { memcpy(t, p, l); t[l] = 0; if (strstr(a, t)) return true; }
    p = *f ? f + 1 : f;
  }
  return false;
}
static const char *base(const char *p) { const char *b = strrchr(p, '/'); return b ? b + 1 : p; }

static void apunta(Clase *c, enum Tipo t, int mb, const char *clase, const char *ambito) {
  if (t < c->tipo || (t == c->tipo && mb <= c->mb)) return;
  c->tipo = t; c->mb = mb;
  copia(c->clase, sizeof c->clase, clase);
  snprintf(c->firma, sizeof c->firma, "%s%s%.40s", clase, ambito && *ambito ? ":" : "", ambito ? ambito : "");
}

// ¿La prueba va dirigida a archivos o casos concretos, o a todo?
static const char *ambito(Orden *o, int i) {
  for (; i < o->n; i++) {
    const char *a = o->p[i];
    if (es(a, "-t|-k|-g|--grep|--testNamePattern|--testPathPattern|--tests|--changed|--lf|--last-failed|related")) return "parcial";
    if (a[0] != '-' && (strstr(a, ".test.") || strstr(a, ".spec.") || strstr(a, "::") || strstr(a, "test_") || strstr(a, "_test.") || strchr(a, '/'))) return "parcial";
  }
  return "todo";
}

// ¿El nombre de un guion dice que prueba o compila? run_tests.py, test-all.mjs, runTests.js, tests/todo.sh…
static bool guion_pesado(const char *ruta) {
  static const char *P = "test|tests|testing|e2e|ci|build|bench|benchmark|benchmarks|verify|check|checks|coverage|spec|specs|smoke|qa|pytest|vitest|jest|"
                         "playwright|cypress|integration|regression|stress|prueba|pruebas|ensayo|verifica|comprueba|compila";
  const char *b = base(ruta); char t[32]; size_t n = 0;
  for (const char *p = b;; p++) {                 // palabra a palabra: «latest.py» no es una prueba
    bool letra = isalnum((unsigned char)*p), salto = letra && n && isupper((unsigned char)*p) && islower((unsigned char)p[-1]);
    if (!letra || salto) {
      while (n && isdigit((unsigned char)t[n - 1])) n--;
      t[n] = 0; n = 0;
      if (es(t, P)) return true;
      if (!*p) break;
    }
    if (letra && n < sizeof t - 1) t[n++] = (char)tolower((unsigned char)*p);
  }
  if (b < ruta + 2) return false;
  const char *f = b - 1, *i = f;                  // y si no, la carpeta de la que cuelga
  while (i > ruta && i[-1] != '/') i--;
  snprintf(t, sizeof t, "%.*s", (int)(f - i), i);
  return es(t, "test|tests|__tests__|e2e|spec|specs|bench|benchmarks|pruebas");
}
// Es una suposición por el nombre: si resulta ser ligero, el guardián lo aprende y deja de hacerle esperar.
static void apunta_guion(Clase *c, const char *ruta) {
  bool p = guion_pesado(ruta); apunta(c, p ? PESADO : LIGERO, p ? 1500 : 1, "guion", base(ruta));
}

static void clasifica_texto(const char *s, Clase *c, int nivel);

static void clasifica_orden(Orden *o, int i, Clase *c, int nivel) {
  // Prefijos que solo envuelven a otra orden.
  for (;;) {
    while (i < o->n) {   // asignaciones VAR=valor
      const char *a = o->p[i], *q = a;
      while (isalnum((unsigned char)*q) || *q == '_') q++;
      if (q > a && (*q == '=' || (*q == '+' && q[1] == '=')) && !isdigit((unsigned char)*a)) i++; else break;
    }
    if (i >= o->n) return;
    char *ver = *o->p[i] ? strchr(o->p[i] + 1, '@') : NULL;     // vitest@latest → vitest
    if (ver && ver[-1] != '/') *ver = 0;
    const char *a = base(o->p[i]);
    if (a[0] == '-' || es(a, "do|then|else|elif|if|while|until|!|{|}|time|nohup|setsid|exec|command|builtin|unbuffer|dbus-run-session|cross-env|cross-env-shell|bundle")) { i++; continue; }
    const char *con = es(a, "sudo|doas") ? "-u|-g|-p|-h|-C|-U" : !strcmp(a, "env") ? "-u|-C|-S" : !strcmp(a, "nice") ? "-n"
      : !strcmp(a, "ionice") ? "-c|-n|-p" : !strcmp(a, "stdbuf") ? "-i|-o|-e" : !strcmp(a, "xargs") ? "-n|-I|-P|-L|-s|-d|-a|-E"
      : !strcmp(a, "xvfb-run") ? "-s|-n|-e|-f|-w" : es(a, "taskset|flock") ? "-w" : es(a, "dotenv|env-cmd") ? "-e|-f|-c|-r|-v|-p" : NULL;
    if (con) {                                   // envoltorio con opciones; con = las que llevan valor
      for (i++; i < o->n && o->p[i][0] == '-'; i++) if (es(o->p[i], con)) i++;
      if (es(a, "taskset|flock")) i++;           // máscara de CPU o archivo de bloqueo
      continue;
    }
    if (!strcmp(a, "timeout")) {
      i++;
      while (i < o->n && o->p[i][0] == '-') i += es(o->p[i], "-k|-s|--signal|--kill-after") ? 2 : 1;
      i++;
      continue;
    }
    if (es(a, "npx|bunx|pnpx|uvx|pipx|dotenvx")) {
      i++;
      while (i < o->n && (o->p[i][0] == '-' || !strcmp(o->p[i], "run"))) i += es(o->p[i], "-p|--package|--from|--with|--python|-f|--env-file") ? 2 : 1;
      continue;
    }
    if (es(a, "uv|poetry|pipenv|hatch|pdm|rye") && i + 1 < o->n) {
      int j = i + 1;
      while (j < o->n && o->p[j][0] == '-') j += es(o->p[j], "--directory|--project|-C") ? 2 : 1;
      if (j < o->n && !strcmp(o->p[j], "run")) {
        j++;
        while (j < o->n && o->p[j][0] == '-') j += es(o->p[j], "--with|--python|-p|--extra|--group|--env-file|--directory|--project|--package") ? 2 : 1;
        i = j; continue;
      }
      if (j < o->n && es(o->p[j], "sync|install|add|lock")) apunta(c, LIGERO, 500, "instalar", a);
      else if (j < o->n && !strcmp(o->p[j], "test")) apunta(c, PESADO, 1800, "pytest", ambito(o, j + 1));
      return;
    }
    break;
  }
  const char *cmd = base(o->p[i]);
  const char *a1 = i + 1 < o->n ? o->p[i + 1] : "";

  if (es(cmd, "claude|codex|opencode|gemini|aider|cursor-agent|goose|crush|qwen|droid|amp")) { c->agente = true; return; }
  if (!strcmp(cmd, "blazt") && !strcmp(a1, "run")) {               // «blazt run -- orden»: pide turno a propósito
    int j = i + 2, mb = 1500;
    for (; j < o->n && o->p[j][0] == '-'; j++) if (!strcmp(o->p[j], "--mem") && j + 1 < o->n) mb = atoi(o->p[++j]);
    if (j < o->n) apunta(c, PESADO, mb > 0 ? mb : 1500, "manual", base(o->p[j]));
    return;
  }

  if (es(cmd, "bash|sh|zsh|dash") && i + 1 < o->n) {
    for (int j = i + 1; j < o->n; j++) {
      if (o->p[j][0] == '-') {
        if (strchr(o->p[j], 'c') && o->p[j][1] != '-' && j + 1 < o->n) { clasifica_texto(o->p[j + 1], c, nivel + 1); return; }
        continue;
      }
      apunta_guion(c, o->p[j]);   // bash scripts/e2e.sh → cuenta el nombre del guion
      return;
    }
    return;
  }
  if (es(cmd, "python|python3|python2|pypy3") || !strncmp(cmd, "python3.", 8)) {
    for (int j = i + 1; j < o->n; j++) {
      if (!strcmp(o->p[j], "-c")) return;        // código suelto: no sirve como firma
      if (!strcmp(o->p[j], "-m") && j + 1 < o->n) {
        const char *m = o->p[j + 1];
        if (es(m, "pytest|unittest|tox|nox")) apunta(c, PESADO, 1800, "pytest", ambito(o, j + 2));
        else if (es(m, "mypy|pyright")) apunta(c, PESADO, 1200, "tipos", "py");
        else if (es(m, "http.server|uvicorn|flask|gunicorn")) apunta(c, SERVIDOR, 300, "servidor", m);
        else if (!strcmp(m, "coverage")) apunta(c, PESADO, 1800, "pytest", "cobertura");
        return;
      }
      if (o->p[j][0] != '-') {
        const char *g = base(o->p[j]);
        if (strstr(g, "manage.py") && j + 1 < o->n) {
          if (!strcmp(o->p[j + 1], "test")) apunta(c, PESADO, 1500, "pytest", "django");
          else if (!strcmp(o->p[j + 1], "runserver")) apunta(c, SERVIDOR, 400, "servidor", "django");
        } else apunta_guion(c, o->p[j]);
        return;
      }
    }
    return;
  }
  if (es(cmd, "node|bun|deno|tsx|ts-node") && !(es(cmd, "bun|deno") && es(a1, "run|install|i|add|x|build|dev"))) {
    for (int j = i + 1; j < o->n; j++) {
      const char *a = o->p[j];
      if (!strcmp(a, "--test") || (es(cmd, "bun|deno") && !strcmp(a, "test"))) { apunta(c, PESADO, 1500, "node-test", ambito(o, j + 1)); return; }
      if (es(a, "-e|-p|--eval|--print|-pe")) return;
      if (a[0] == '-') continue;
      if (tiene(a, "vitest")) apunta(c, PESADO, 2200, "vitest", ambito(o, j + 1));
      else if (tiene(a, "playwright")) apunta(c, PESADO, 2500, "playwright", ambito(o, j + 1));
      else if (tiene(a, "jest")) apunta(c, PESADO, 2000, "jest", ambito(o, j + 1));
      else apunta_guion(c, a);
      return;
    }
    return;
  }
  if (es(cmd, "php|ruby|perl|julia|Rscript|lua")) {
    for (int j = i + 1; j < o->n; j++) {
      const char *a = o->p[j], *g = base(a);
      if (es(a, "-e|-r|-E")) return;
      if (a[0] == '-') continue;
      if (es(g, "phpunit|pest|rspec") || (es(g, "artisan|rails|rake") && j + 1 < o->n && !strncmp(o->p[j + 1], "test", 4))) apunta(c, PESADO, 1200, "pruebas", g);
      else apunta_guion(c, a);
      return;
    }
    return;
  }
  if (es(cmd, "phpunit|pest|rspec|ctest|bats|behave")) { apunta(c, PESADO, 1200, "pruebas", cmd); return; }
  if (es(cmd, "flutter|dart|swift|rails|rake|mix|zig|stack|cabal")) {
    if (tiene(a1, "test|spec")) apunta(c, PESADO, 1800, "pruebas", cmd);
    else if (tiene(a1, "build|compile|release")) apunta(c, PESADO, 2500, "build", cmd);
    else if (es(a1, "run|server|s|serve|phx.server")) apunta(c, SERVIDOR, 900, "servidor", cmd);
    return;
  }
  if (!strcmp(cmd, "vitest")) { apunta(c, es(a1, "watch|dev|--ui") ? SERVIDOR : PESADO, 2200, "vitest", ambito(o, i + 1)); return; }
  if (es(cmd, "jest|mocha|ava|karma|cypress|wdio|testcafe")) { apunta(c, PESADO, strcmp(cmd, "cypress") ? 2000 : 2500, cmd, ambito(o, i + 1)); return; }
  if (!strcmp(cmd, "playwright")) { if (es(a1, "test") || !*a1) apunta(c, PESADO, 2500, "playwright", ambito(o, i + 2)); return; }
  if (es(cmd, "pytest|py.test|tox|nox|nosetests")) { apunta(c, PESADO, 1800, "pytest", ambito(o, i + 1)); return; }
  if (es(cmd, "tsc|vue-tsc|svelte-check|pyright|mypy")) {
    bool vigila = false;
    for (int j = i + 1; j < o->n; j++) if (es(o->p[j], "-w|--watch|--version|-v")) vigila = true;
    apunta(c, vigila ? SERVIDOR : PESADO, 1300, "tipos", cmd); return;
  }
  if (!strcmp(cmd, "eslint")) { apunta(c, PESADO, 1000, "eslint", ambito(o, i + 1)); return; }
  if (es(cmd, "next|vite|nuxt|astro|remix|ng|gatsby|expo|react-native|storybook|webpack|rollup|parcel|turbo|nx|lerna|electron-builder")) {
    if (tiene(a1, "build|export|bundle|compile|generate") || es(cmd, "webpack|rollup|electron-builder")) apunta(c, PESADO, 2500, "build", cmd);
    else if (es(cmd, "turbo|nx|lerna")) apunta(c, PESADO, 2500, "build", cmd);
    else if (!es(a1, "--version|-v|--help|info|telemetry")) apunta(c, SERVIDOR, 900, "servidor", cmd);
    return;
  }
  if (es(cmd, "gradle|gradlew|mvn|mvnw|sbt|bazel|buck2")) { apunta(c, PESADO, 3500, "gradle", tiene(a1, "test") ? "test" : ""); return; }
  if (!strcmp(cmd, "cargo")) { if (es(a1, "build|b|test|t|clippy|check|run|r|bench|install|nextest|doc")) apunta(c, PESADO, 2500, "cargo", a1); return; }
  if (!strcmp(cmd, "go")) { if (es(a1, "test|build|install|vet|run")) apunta(c, PESADO, 1200, "go", a1); return; }
  if (es(cmd, "make|gmake|just")) {
    const char *m = "";                            // primer objetivo que no sea opción ni VAR=valor
    for (int j = i + 1; j < o->n && !*m; j++) {
      const char *a = o->p[j];
      if (es(a, "-C|-f|--directory|--file|--makefile") || (es(a, "-j|-l") && j + 1 < o->n && isdigit((unsigned char)o->p[j + 1][0]))) { j++; continue; }
      if (es(a, "-n|--dry-run|--version|-v|--help|-h|-p|-l|--list")) return;
      if (a[0] != '-' && !strchr(a, '=')) m = a;
    }
    if (tiene(m, "clean|help") || (!*m && !strcmp(cmd, "just"))) return;
    if (!*m || !strcmp(m, "all") || guion_pesado(m) || tiene(m, "test|build|lint|compil")) apunta(c, PESADO, 1500, "make", m);
    else if (tiene(m, "dev|serve|start|watch|run|logs") || !strcmp(m, "up")) apunta(c, SERVIDOR, 400, "servidor", m);
    else apunta(c, LIGERO, 1, "make", m);
    return;
  }
  if (es(cmd, "ninja|cmake|meson|xcodebuild|dotnet")) {
    if (tiene(a1, "clean|help|--version") || (!strcmp(cmd, "cmake") && strcmp(a1, "--build"))) return;
    if (!strcmp(cmd, "dotnet") && es(a1, "run|watch")) { apunta(c, SERVIDOR, 900, "servidor", cmd); return; }
    apunta(c, PESADO, 1500, "make", a1[0] == '-' ? "" : a1); return;
  }
  if (es(cmd, "emulator") || !strncmp(cmd, "qemu-system", 11)) { if (!tiene(a1, "list|version|help")) apunta(c, SERVIDOR, 5000, "emulador", ""); return; }
  if (es(cmd, "ffmpeg|blender|godot|lighthouse|remotion|hyperfine|k6|locust")) { apunta(c, PESADO, 1200, cmd, ""); return; }
  if (es(cmd, "chrome|google-chrome|google-chrome-stable|chromium|chromium-browser|brave-browser|firefox|microsoft-edge")) { apunta(c, SERVIDOR, 900, "navegador", cmd); return; }
  if (es(cmd, "uvicorn|gunicorn|flask|hypercorn|nodemon|http-server|serve|live-server|wrangler|ngrok|cloudflared|celery")) { apunta(c, SERVIDOR, 400, "servidor", cmd); return; }

  if (es(cmd, "docker|podman|docker-compose")) {
    int j = i + 1;
    bool compose = !strcmp(cmd, "docker-compose");
    for (; j < o->n; j++) {
      const char *a = o->p[j];
      if (a[0] == '-') { if (es(a, "-f|--file|-p|--project-name|--profile|--env-file|--project-directory|-H|--context|-c")) j++; continue; }
      if (es(a, "compose|buildx|image|container")) { compose |= !strcmp(a, "compose"); continue; }
      break;
    }
    const char *v = j < o->n ? o->p[j] : "";
    if (es(v, "build|bake")) { apunta(c, PESADO, 3000, "docker-build", ""); return; }
    if (es(v, "run|exec")) {                       // docker exec backend pytest: lo que pesa es lo de dentro
      int k = j + 1;
      while (k < o->n && o->p[k][0] == '-') k += es(o->p[k], "-e|--env|-v|--volume|-w|--workdir|-u|--user|-p|--publish|--name|--network|--net|--env-file|--entrypoint|-m|--memory|"
                                                             "--mount|--cpus|-l|--label|--platform|-h|--hostname|--add-host|--shm-size|--pull|--index") ? 2 : 1;
      Clase d = {.tipo = LIGERO};
      if (k + 1 < o->n) clasifica_orden(o, k + 1, &d, nivel);
      if (d.tipo == PESADO) {
        bool gana = c->tipo < PESADO || d.mb > c->mb;
        apunta(c, PESADO, d.mb, d.clase, "");
        if (gana) snprintf(c->firma, sizeof c->firma, "docker:%.70s", d.firma);
        return;
      }
      if (!strcmp(v, "exec")) return;
    }
    if (compose && es(v, "up|run|start|restart|create")) {
      for (int k = j + 1; k < o->n; k++) if (!strcmp(o->p[k], "--build")) { apunta(c, PESADO, 3000, "docker-build", "up"); return; }
      apunta(c, SERVIDOR, 900, "contenedor", "compose"); return;
    }
    if (es(v, "run|start")) {
      for (int k = j + 1; k < o->n; k++) if (tiene(o->p[k], "android|emulator|redroid|qemu")) { apunta(c, SERVIDOR, 5000, "emulador", "docker"); return; }
      apunta(c, SERVIDOR, 700, "contenedor", ""); return;
    }
    return;
  }

  if (es(cmd, "npm|pnpm|yarn|bun|deno|corepack")) {
    int j = i + 1;
    bool corre = false;
    for (; j < o->n; j++) {
      const char *a = o->p[j];
      if (a[0] == '-') { if (es(a, "-C|--dir|--prefix|--filter|-F|-w|--workspace|--cwd|--loglevel")) j++; continue; }
      if (es(a, "npm|pnpm|yarn|workspace|workspaces|recursive|m") && !corre) { if (!strcmp(a, "workspace")) j++; continue; }
      if (es(a, "run|run-script|task") && !corre) { corre = true; continue; }
      break;
    }
    if (j >= o->n) { if (!strcmp(cmd, "yarn") && !corre) apunta(c, LIGERO, 800, "instalar", cmd); return; }
    const char *s = o->p[j];
    if (!corre) {
      if (es(s, "exec|dlx|x")) { clasifica_orden(o, j + 1 + (j + 1 < o->n && !strcmp(o->p[j + 1], "--")), c, nivel); return; }
      if (es(s, "install|i|ci|add|update|up|upgrade|dedupe|rebuild")) { apunta(c, PESADO, 1000, "instalar", cmd); return; }
      if (es(s, "t|tst")) s = "test";
      if (!strcmp(cmd, "npm") && !es(s, "test|start|stop|restart")) return;   // npm view, npm ls…
      if (es(s, "why|list|ls|outdated|view|info|config|store|cache|pack|publish|login|whoami|audit|init|create|link|remove|rm|pm")) return;
    }
    if (tiene(s, "dev|start|serve|preview|watch|storybook")) apunta(c, SERVIDOR, 1200, "servidor", s);
    else if (tiene(s, "e2e|playwright|cypress")) apunta(c, PESADO, 2500, "playwright", s);
    else if (tiene(s, "typecheck|type-check|types|tsc|lint")) apunta(c, PESADO, 1200, "tipos", s);
    else if (tiene(s, "test|cover|validate") || (guion_pesado(s) && !tiene(s, "build"))) apunta(c, PESADO, 2000, "pruebas", s);
    else if (tiene(s, "build|bundle|compile|dist|release|export")) apunta(c, PESADO, 2500, "build", s);
    else apunta(c, LIGERO, 1, "guion", s);
    return;
  }
  // Guion propio: ./scripts/run-tests.sh, ./e2e.sh…
  if (strchr(o->p[i], '/')) { apunta_guion(c, o->p[i]); return; }
  if (es(cmd, "cd|echo|printf|export|set|unset|source|.|test|[|[[|true|false|mkdir|rm|cp|mv|ls|cat|head|tail|sleep|kill|pwd|for|case|esac|fi|done|function|local|return|exit|trap|wait|read|grep|rg|sed|awk|find|wc|sort|which|date")) return;
  char f[40];
  if (isalpha((unsigned char)a1[0]) && strlen(a1) < 14 && strlen(cmd) < 20) snprintf(f, sizeof f, "%s %s", cmd, a1); else copia(f, sizeof f, cmd);
  apunta(c, LIGERO, 1, "orden", f);
}

// Trocea el texto en órdenes simples y clasifica cada una; se queda con la más pesada.
static void clasifica_texto(const char *s, Clase *c, int nivel) {
  if (nivel > 3) return;
  Orden o = {.n = 0};
  char *pal = NULL;                 // palabra en curso (dentro de la zona)
  char pila[32]; int np = 0;        // comillas dobles suspendidas por $( … )
  bool dq = false, salta = false;   // salta: la siguiente palabra es destino de una redirección
  char fin[64] = ""; bool hay_doc = false;

#define CIERRA() do { if (pal) { zona_c(0); if (salta) salta = false; else if (o.n < MAXPAL) o.p[o.n++] = pal; pal = NULL; } } while (0)
#define EJECUTA() do { CIERRA(); if (o.n) { Orden t = o; clasifica_orden(&t, 0, c, nivel); } o.n = 0; salta = false; } while (0)
#define LETRA(ch) do { if (!pal) pal = zona + zona_n; if (!zona_c(ch)) return; } while (0)

  for (const char *p = s; *p; p++) {
    char ch = *p;
    if (dq) {
      if (ch == '"') { dq = false; continue; }
      if (ch == '\\' && p[1] && strchr("\"\\$`\n", p[1])) { p++; if (*p != '\n') LETRA(*p); continue; }
      if (ch == '$' && p[1] == '(' && p[2] != '(' && np < 32) { EJECUTA(); pila[np++] = 1; dq = false; p++; continue; }
      LETRA(ch); continue;
    }
    if (ch == '\\') { if (p[1] == '\n') { p++; continue; } if (p[1]) { p++; LETRA(*p); } continue; }
    if (ch == '\'') { if (!pal) pal = zona + zona_n; for (p++; *p && *p != '\''; p++) if (!zona_c(*p)) return; if (!*p) break; continue; }
    if (ch == '"') { if (!pal) pal = zona + zona_n; dq = true; continue; }
    if (ch == '#' && !pal) { while (p[1] && p[1] != '\n') p++; continue; }
    if (ch == '<' && p[1] == '<' && p[2] != '<') {   // here-doc: su cuerpo no son órdenes
      p += 2; if (*p == '-') p++;
      while (*p == ' ') p++;
      size_t k = 0;
      for (; *p && !strchr(" \n;|&)<>", *p); p++) if (*p != '\'' && *p != '"' && *p != '\\' && k < sizeof fin - 1) fin[k++] = *p;
      fin[k] = 0; hay_doc = k > 0; p--; continue;
    }
    if (ch == '>' || ch == '<') {
      if (pal) { *(zona + zona_n) = 0; bool num = true; for (char *q = pal; q < zona + zona_n; q++) if (!isdigit((unsigned char)*q)) num = false; if (num) { zona_n = (size_t)(pal - zona); pal = NULL; } }
      CIERRA();
      if (ch == '<' && p[1] == '(') { EJECUTA(); p++; if (np < 32) pila[np++] = 0; continue; }
      while (p[1] == '>' || p[1] == '<' || p[1] == '&' || p[1] == '|') p++;
      salta = true; continue;
    }
    if (ch == '&' && p[1] == '>') { CIERRA(); while (p[1] == '>') p++; salta = true; continue; }
    if (ch == '$' && p[1] == '(') { EJECUTA(); do { if (np < 32) pila[np++] = 0; p++; } while (p[1] == '('); continue; }
    if (ch == '(') { EJECUTA(); if (np < 32) pila[np++] = 0; continue; }
    if (ch == ')') { EJECUTA(); if (np) dq = pila[--np]; if (dq) pal = zona + zona_n; continue; }
    if (ch == ';' || ch == '|' || ch == '&' || ch == '`') { EJECUTA(); continue; }
    if (ch == '\n') {
      EJECUTA();
      if (hay_doc) {
        size_t k = strlen(fin);
        const char *q = p + 1;
        for (;;) {
          const char *e = strchrnul(q, '\n'), *b = q;
          while (*b == '\t') b++;
          if ((size_t)(e - b) == k && !memcmp(b, fin, k)) { p = *e ? e - 1 : e - 1; break; }
          if (!*e) { p = e - 1; break; }
          q = e + 1;
        }
        hay_doc = false;
      }
      continue;
    }
    if (ch == ' ' || ch == '\t' || ch == '\r') { CIERRA(); continue; }
    LETRA(ch);
  }
  EJECUTA();
#undef CIERRA
#undef EJECUTA
#undef LETRA
}

static Clase clasifica(const char *s) {
  Clase c = {.tipo = LIGERO, .mb = 0};
  copia(c.clase, sizeof c.clase, "orden");
  copia(c.firma, sizeof c.firma, "orden");
  zona_ini(strlen(s) * 4 + 4096);
  if (zona) { clasifica_texto(s, &c, 0); free(zona); zona = NULL; }
  return c;
}

// Saca una palabra de shell de *p (sin comillas). Devuelve memoria nueva o NULL al acabar.
static char *palabra(const char **p) {
  const char *s = *p;
  while (*s == ' ' || *s == '\t' || *s == '\n') s++;
  if (!*s) { *p = s; return NULL; }
  char *r = malloc(strlen(s) + 1);
  if (!r) return NULL;
  size_t n = 0;
  bool dq = false;
  for (; *s; s++) {
    if (dq) {
      if (*s == '"') { dq = false; continue; }
      if (*s == '\\' && s[1] && strchr("\"\\$`\n", s[1])) { s++; if (*s != '\n') r[n++] = *s; continue; }
      r[n++] = *s; continue;
    }
    if (*s == '\'') { for (s++; *s && *s != '\''; s++) r[n++] = *s; if (!*s) break; continue; }
    if (*s == '"') { dq = true; continue; }
    if (*s == '\\' && s[1]) { s++; r[n++] = *s; continue; }
    if (*s == ' ' || *s == '\t' || *s == '\n') break;
    r[n++] = *s;
  }
  r[n] = 0;
  *p = s;
  return r;
}

// Las CLI envuelven la orden del agente en su propio preámbulo. Devuelve la orden original (memoria nueva).
static char *orden_original(const char *crudo) {
  char *guion = NULL, *orden = NULL, *w, *ant = NULL;
  const char *p = crudo;
  if ((w = palabra(&p)) && es(base(w), "bash|sh|zsh|dash")) {   // /bin/bash -c '…'
    ant = palabra(&p);
    if (ant && es(ant, "-c|-lc|-ic")) guion = palabra(&p);
  }
  free(w); free(ant); ant = NULL;
  p = guion ? guion : crudo;
  while ((w = palabra(&p))) {                                   // … && eval 'orden' && pwd -P …
    if (ant && !strcmp(ant, "eval")) { free(orden); orden = strdup(w); }
    free(ant); ant = w;
  }
  free(ant);
  if (!orden) orden = strdup(guion ? guion : crudo);
  free(guion);
  return orden;
}
#endif
