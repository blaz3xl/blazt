// blazt-sh: envuelve cada orden de shell que lanza un agente (Claude Code, Codex, OpenCode).
//   · mete la orden en su propio cgroup, para poder medirla, pausarla o pararla sin tocar al agente
//   · si es pesada, espera turno
//   · si el guardián la pausa o la para, le explica al agente por qué y qué hacer
// Regla de oro: si algo de blazt falla, la orden se ejecuta igual.
#include "comun.h"
#include "clasifica.h"
#include <sys/prctl.h>
#include <sys/xattr.h>
#include <sys/statfs.h>
#include <sys/syscall.h>
#include <sys/wait.h>

static char cg[RUTA];            // raíz delegada: …/blazt.service
static char mi_cg[RUTA + 64];    // cgroup de este trabajo
static int sock = -1;
static pid_t hijo = -1;
static char lin[8192]; static size_t nlin;   // recibido y sin procesar
static char motivo[1024];        // por qué lo paró el guardián
static bool hubo_pausa;
static char id[48];

static void di(const char *fmt, ...) {
  char b[2048];
  int n = snprintf(b, sizeof b, "[blazt] ");
  va_list a; va_start(a, fmt); n += vsnprintf(b + n, sizeof b - (size_t)n - 1, fmt, a); va_end(a);
  if (n > (int)sizeof b - 2) n = (int)sizeof b - 2;
  b[n++] = '\n';
  ssize_t r = write(2, b, (size_t)n); (void)r;
}

static void busca_cgroup(void) {
  const char *v = getenv("BLAZT_CG");
  if (v && *v) { copia(cg, sizeof cg, v); return; }
  char r[RUTA], f[RUTA + 16];
  dir_run(r, sizeof r);
  snprintf(f, sizeof f, "%s/cgroup", r);
  if (lee(f, cg, sizeof cg) <= 0) { cg[0] = 0; return; }
  cg[strcspn(cg, "\n")] = 0;
  if (access(cg, W_OK)) cg[0] = 0;
}

static bool entra(const char *dir) {           // mueve este proceso a un cgroup
  char f[RUTA + 96];
  if (mkdir(dir, 0755) && errno != EEXIST) return false;
  snprintf(f, sizeof f, "%s/cgroup.procs", dir);
  return pon(f, "0");
}

static char **extra;                           // $0 y argumentos que acompañaban a «bash -c»
static _Noreturn void ejecuta(const char *orden) {
  const char *be = getenv("BASH_ENV");          // si no, ese bash volvería a llamarnos sin fin
  if (be && strstr(be, "/blazt/bashenv.sh")) unsetenv("BASH_ENV");
  int n = 0; while (extra && extra[n]) n++;
  char *av[n + 4]; av[0] = "bash"; av[1] = "-c"; av[2] = (char *)orden;
  for (int i = 0; i < n; i++) av[3 + i] = extra[i];
  av[3 + n] = NULL;
  execv("/bin/bash", av); execv("/bin/sh", av);
  _exit(127);
}

// Antepasado más cercano que sea una CLI de agentes.
static pid_t busca_cli(char *nombre, size_t n) {
  pid_t p = getppid();
  nombre[0] = 0;
  for (int i = 0; i < 12 && p > 1; i++) {
    char f[64], b[1024];
    snprintf(f, sizeof f, "/proc/%d/stat", (int)p);
    if (lee(f, b, sizeof b) <= 0) break;
    char *a = strchr(b, '('), *z = strrchr(b, ')');
    if (!a || !z) break;
    *z = 0;
    const char *c = a + 1;
    const char *quien = !strncmp(c, "claude", 6) ? "claude" : !strncmp(c, "codex", 5) ? "codex" : !strncmp(c, "opencode", 8) ? "opencode" : NULL;
    if (quien) { copia(nombre, n, quien); return p; }
    char est; int pp;
    if (sscanf(z + 2, "%c %d", &est, &pp) != 2) break;
    p = pp;
  }
  return 0;
}

// ¿Vive esa CLI dentro del trabajo «padre»? Entonces la ha lanzado otro agente y sus órdenes cuentan aparte.
static bool agente_anidado(pid_t cli, const char *padre) {
  char f[64], b[RUTA], k[80];
  snprintf(f, sizeof f, "/proc/%d/cgroup", (int)cli); snprintf(k, sizeof k, "/trabajos/t-%.47s\n", padre);
  return cli && lee(f, b, sizeof b) > 0 && strstr(b, k);
}

static bool conecta(void) {
  struct sockaddr_un a = {.sun_family = AF_UNIX};
  char r[RUTA];
  dir_run(r, sizeof r);
  if ((size_t)snprintf(a.sun_path, sizeof a.sun_path, "%s/sock", r) >= sizeof a.sun_path) return false;
  sock = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
  if (sock < 0) return false;
  if (connect(sock, (struct sockaddr *)&a, sizeof a)) { close(sock); sock = -1; return false; }
  return true;
}

static void envia(const char *s) {
  if (sock < 0) return;
  if (send(sock, s, strlen(s), MSG_NOSIGNAL) < 0 && errno != EAGAIN) { close(sock); sock = -1; }
}

// Lee del guardián. Devuelve la siguiente línea completa o NULL.
static char *mensaje(void) {
  static char out[8192];
  for (int vuelta = 0; vuelta < 2; vuelta++) {
    char *nl = memchr(lin, '\n', nlin);
    if (nl) {
      size_t l = (size_t)(nl - lin);
      memcpy(out, lin, l); out[l] = 0;
      nlin -= l + 1; memmove(lin, nl + 1, nlin);
      return out;
    }
    if (sock < 0 || vuelta) return NULL;
    if (nlin >= sizeof lin - 1) nlin = 0;
    ssize_t r = recv(sock, lin + nlin, sizeof lin - 1 - nlin, 0);
    if (r == 0 || (r < 0 && errno != EAGAIN && errno != EINTR)) { close(sock); sock = -1; return NULL; }
    if (r < 0) return NULL;
    nlin += (size_t)r;
  }
  return NULL;
}

// Consejo concreto para relanzar con menos carga.
static const char *consejo(const char *c) {
  if (!strcmp(c, "vitest")) return L("limita los procesos con «--maxWorkers=2» o pasa solo los archivos que has tocado", "limit the processes with “--maxWorkers=2” or pass only the files you touched");
  if (!strcmp(c, "jest")) return L("usa «--maxWorkers=2» o pasa solo los archivos que has tocado", "use “--maxWorkers=2” or pass only the files you touched");
  if (!strcmp(c, "pytest")) return L("lánzalo por carpetas o archivos, y si usas xdist baja a «-n 2»", "run it by folders or files, and if you use xdist go down to “-n 2”");
  if (!strcmp(c, "playwright") || !strcmp(c, "cypress")) return L("usa «--workers=1» y un solo navegador, por ejemplo «--project=chromium»", "use “--workers=1” and a single browser, for example “--project=chromium”");
  if (!strcmp(c, "pruebas")) return L("lanza solo los archivos afectados o limita los procesos en paralelo a 2", "run only the affected files or limit the parallel processes to 2");
  if (!strcmp(c, "build")) return L("compila un solo paquete, o limita Node con NODE_OPTIONS=--max-old-space-size=2048", "build a single package, or limit Node with NODE_OPTIONS=--max-old-space-size=2048");
  if (!strcmp(c, "tipos")) return L("comprueba un solo paquete, o limita Node con NODE_OPTIONS=--max-old-space-size=2048", "check a single package, or limit Node with NODE_OPTIONS=--max-old-space-size=2048");
  if (!strcmp(c, "docker-build")) return L("construye un servicio cada vez, por ejemplo «docker compose build backend»", "build one service at a time, for example “docker compose build backend”");
  if (!strcmp(c, "gradle")) return L("usa «--no-daemon --max-workers=2» y baja la memoria con -Dorg.gradle.jvmargs=-Xmx1536m", "use “--no-daemon --max-workers=2” and lower the memory with -Dorg.gradle.jvmargs=-Xmx1536m");
  if (!strcmp(c, "cargo")) return L("usa «-j 2»", "use “-j 2”");
  if (!strcmp(c, "emulador")) return L("usa un solo emulador a la vez y con menos memoria, por ejemplo «-memory 2048»", "use a single emulator at a time and with less memory, for example “-memory 2048”");
  return L("divídelo en partes más pequeñas o baja el paralelismo", "split it into smaller parts or lower the parallelism");
}

static void suelta_pausa(void) {   // para que las señales lleguen a un cgroup congelado
  char f[RUTA + 96];
  if (!mi_cg[0]) return;
  snprintf(f, sizeof f, "%s/cgroup.freeze", mi_cg);
  pon(f, "0");
}

static char *limpia(char *s) {        // el protocolo separa por tabuladores y líneas
  for (char *p = s; *p; p++) if ((unsigned char)*p < 32) *p = ' ';
  return s;
}

static int64_t ultimo;            // última señal de vida del guardián
static volatile sig_atomic_t corta;
static volatile sig_atomic_t del_teclado;     // Ctrl+C: el kernel ya se lo manda también a la orden
static void al_cortar(int s, siginfo_t *i, void *c) { (void)c; corta = s; del_teclado = i && i->si_code == SI_KERNEL; }
static void al_hijo(int s) { (void)s; }

// Atiende un mensaje del guardián. Devuelve 1 = adelante, -1 = no hay sitio.
static int atiende(char *m) {
  char *t = strchr(m, '\t');
  const char *x = t ? (*t = 0, t + 1) : "";
  ultimo = ahora_ms();
  if (!strcmp(m, "VIA")) return 1;
  if (!strcmp(m, "NO")) { di("%s", x); return -1; }
  if (!strcmp(m, "MATA")) copia(motivo, sizeof motivo, x);
  else if (!strcmp(m, "PAUSA")) { hubo_pausa = true; di(L("PAUSADO: %s", "PAUSED: %s"), x); }
  else if (!strcmp(m, "SIGUE")) di(L("REANUDADO: %s", "RESUMED: %s"), x);
  else if (!strcmp(m, "COLA") || !strcmp(m, "AVISO")) di("%s", x);
  return 0;
}

static long oom_en_cgroup(void) {
  char f[RUTA + 96], b[512];
  if (!mi_cg[0]) return 0;
  static const char *X[] = {"user.oomd_ooms", "user.oomd_kill"};      // marca que deja systemd-oomd
  for (int i = 0; i < 2; i++) { ssize_t r = getxattr(mi_cg, X[i], b, sizeof b - 1); if (r > 0) { b[r] = 0; if (atol(b) > 0) return 1; } }
  snprintf(f, sizeof f, "%s/memory.events", mi_cg);
  if (lee(f, b, sizeof b) <= 0) return 0;
  char *k = strstr(b, "oom_kill ");
  return k ? atol(k + 9) : 0;
}

static bool tmp_en_ram(void) {
  struct statfs s;
  return !statfs("/tmp", &s) && s.f_type == 0x01021994;
}

// ---------- lo que se enseña de una orden, en el panel y a los demás agentes: corto y sin secretos ----------
static bool suena_a_clave(const char *p, size_t n, bool dentro) {      // --db-password; con «dentro», también API_KEY_2
  static const char *S[] = {"key", "token", "secret", "password", "passwd", "passphrase", "pass", "pwd", "auth", "authorization", "credentials", "cookie", "dsn"};
  for (size_t i = 0; i < sizeof S / sizeof *S; i++) {
    size_t m = strlen(S[i]);
    for (size_t j = dentro ? 0 : n - m; n >= m && j + m <= n; j++) if (!strncasecmp(p + j, S[i], m)) return true;
  }
  return false;
}
static size_t comillas(const char *q) { return *q == '"' || *q == '\'' ? 1 : *q == '\\' && (q[1] == '"' || q[1] == '\'') ? 2 : 0; }
static void ensena(const char *q, char *s, size_t n) {
  size_t k = 0; char abre = 0; bool tapa = false, par = false;         // abre: comillas abiertas; tapa: viene el valor de algo secreto; par: viene usuario:clave
  if (!strncmp(q, "cd ", 3)) { const char *z = strstr(q, "&& "); if (z && z - q < 200) q = z + 3; }
  while (*q && k < n - 1) {
    if ((unsigned char)*q <= 32) { if (k && s[k - 1] != ' ') s[k++] = ' '; q++; continue; }
    size_t c = comillas(q);
    if (c) {
      const char *z = q + c, *fin; z += strspn(z, " "); fin = z + (*z == ':'); fin += strspn(fin, " \\\"'");
      bool json = *z == ':' && suena_a_clave(s, k, false);             // {"password": "…"}
      if (c == 1) abre = !abre ? *q : abre == *q ? 0 : abre;
      if (!json) fin = q + c;
      while (q < fin && k < n - 1) s[k++] = *q++;
      if (json) { if (k < n - 4) { memcpy(s + k, "…", 3); k += 3; } q += strcspn(q, "\"'\\,}"); }
      continue;
    }
    const char *p = q; while ((unsigned char)*q > 32 && !comillas(q)) q++;
    size_t l = (size_t)(q - p), ver = l, sigue = l;                    // se enseña p[0…ver) y, si algo se tapa, «…» y p[sigue…l)
    bool t = tapa, u = par; tapa = par = false;
    const char *dos = memchr(p, ':', l), *url = memmem(p, l, "://", 3), *arr = url ? memchr(url, '@', (size_t)(q - url)) : NULL, *ig = NULL;
    if (t && (abre || *p != '-')) { ver = 0; if (abre) while (*q && *q != abre) q++; }
    else {
      for (size_t i = 1; i < l && !ig; i++) if (p[i] == '=') {         // TOKEN=…, --api-key=…, a=1,password=…
        size_t a = i; while (a && (isalnum((unsigned char)p[a - 1]) || p[a - 1] == '_' || p[a - 1] == '-')) a--;
        if (suena_a_clave(p + a, i - a, true)) ig = p + i + 1;
      }
      size_t cab = 0; while (dos && p + cab < dos && (isalnum((unsigned char)p[cab]) || p[cab] == '-' || p[cab] == '_')) cab++;
      if (ig) { ver = (size_t)(ig - p); tapa = comillas(q) == 1 && *q != abre; }
      else if (arr && !memchr(url + 3, '/', (size_t)(arr - url - 3))) { ver = (size_t)(url - p) + 3; sigue = (size_t)(arr - p); }      // postgres://usuario:clave@…
      else if (u && dos) ver = (size_t)(dos - p) + 1;
      else if (abre && dos && p + cab == dos && suena_a_clave(p, cab, true)) { ver = cab + 1; if (ver == l) tapa = true; else while (*q && *q != abre) q++; }        // "Authorization: …"
      else if ((*p == '-' && suena_a_clave(p, l, false)) || (l == 6 && !strncasecmp(p, "bearer", 6))) tapa = true;
      else if ((l == 2 && !memcmp(p, "-u", 2)) || (l == 6 && !memcmp(p, "--user", 6))) par = true;
      else if (l > 1 && !memcmp(p, "-p", 2) && memmem(s, k, l > 2 ? "mysql" : "sshpass", l > 2 ? 5 : 7)) { if (l > 2) ver = 2; else tapa = true; }
    }
    for (size_t i = 0; i < ver && k < n - 1; i++) s[k++] = p[i];
    if (ver < l) { if (k < n - 4) { memcpy(s + k, "…", 3); k += 3; } for (size_t i = sigue; i < l && k < n - 1; i++) s[k++] = p[i]; }
  }
  size_t j = k; while (j && ((unsigned char)s[j - 1] & 0xC0) == 0x80) j--;                                        // no cortar a mitad de un carácter
  if (j && (unsigned char)s[j - 1] >= 0xC0 && k - j + 1 < ((unsigned char)s[j - 1] >= 0xF0 ? 4u : (unsigned char)s[j - 1] >= 0xE0 ? 3u : 2u)) k = j - 1;
  s[k] = 0;
}

int main(int argc, char **argv) {
  const char *cli = NULL, *orden = NULL, *chat = NULL;
  bool forzado = false;
  int mb = 0, i = 1;
  for (; i < argc; i++) {
    if (!strcmp(argv[i], "--cli") && i + 1 < argc) cli = argv[++i];
    else if (!strcmp(argv[i], "--chat") && i + 1 < argc) chat = argv[++i];
    else if (!strcmp(argv[i], "--pesado")) forzado = true;
    else if (!strcmp(argv[i], "--mem") && i + 1 < argc) mb = atoi(argv[++i]);
    else if (!strcmp(argv[i], "--clasifica") && i + 1 < argc) {   // para pruebas y diagnóstico
      char *o = orden_original(argv[i + 1]);
      Clase c = clasifica(o);
      char v[200]; ensena(o, v, sizeof v);
      printf("%s\t%s\t%d\t%s\t%s\t%s\n", c.tipo == PESADO ? "pesado" : c.tipo == SERVIDOR ? "servidor" : "ligero", c.clase, c.mb, c.firma, v, o);
      return 0;
    }
    else if (!strcmp(argv[i], "-c") && i + 1 < argc) { orden = argv[++i]; i++; break; }
    else if (!strcmp(argv[i], "--")) { i++; break; }
    else break;
  }
  busca_cgroup();

  if (chat) {                                   // lanza la propia CLI en su cgroup y desaparece
    char d[RUTA + 64];
    if (cg[0]) { snprintf(d, sizeof d, "%s/chats/c-%.40s", cg, chat); entra(d); }
    setenv("BLAZT_CHAT", chat, 1);
    if (i < argc) execvp(argv[i], argv + i);
    fprintf(stderr, L("blazt: no puedo ejecutar %s: %s\n", "blazt: cannot run %s: %s\n"), i < argc ? argv[i] : L("(nada)", "(nothing)"), strerror(errno));
    return 127;
  }
  char **directo = NULL;
  bool prefijo = false;                          // «blazt-sh '<línea>'», como lo llama Claude Code
  if (orden && i < argc) extra = argv + i;
  if (!orden) {
    if (i >= argc) { fprintf(stderr, "uso: blazt-sh [--cli nombre] '<orden>'\n"); return 2; }
    if (forzado && i + 1 < argc) directo = argv + i;
    orden = argv[i]; prefijo = !forzado;
  }

  // Ya estamos dentro de un trabajo vigilado: no se vigila dos veces.
  char nombre[24];
  pid_t pid_cli = busca_cli(nombre, sizeof nombre);
  const char *padre = env_o("BLAZT_JOB", "");
  if ((*padre && !agente_anidado(pid_cli, padre)) || getenv("BLAZT_OFF")) { if (directo) execvp(directo[0], directo); ejecuta(orden); }
  if (!cli) cli = nombre[0] ? nombre : "manual";

  // Claude pasa por aquí también sus hooks, su barra de estado y sus servidores MCP: eso no hace cola.
  bool de_claude = !strcmp(cli, "claude");
  if (de_claude && prefijo && !strstr(orden, "shell-snapshots/") && !strstr(orden, "pwd -P")) {
    if (cg[0] && pid_cli) { char d[RUTA + 64]; snprintf(d, sizeof d, "%s/chats/aux-%d", cg, (int)pid_cli); entra(d); }
    ejecuta(orden);
  }

  char *real = NULL, *leible = NULL;
  if (directo) {                                // argumentos sueltos: con comillas para clasificar, sin ellas para enseñar
    size_t n = 1; for (char **a = directo; *a; a++) n += strlen(*a) * 4 + 3;
    real = calloc(n, 1); leible = calloc(n, 1);
    if (real && leible) for (char **a = directo; *a; a++) {
      char *w = real + strlen(real);
      if (a != directo) { *w++ = ' '; strcat(leible, " "); }
      strcat(leible, *a); *w++ = '\'';
      for (const char *z = *a; *z; z++) if (*z == '\'') { memcpy(w, "'\\''", 4); w += 4; } else *w++ = *z;
      *w = '\'';
    }
  } else leible = real = orden_original(orden);
  if (!real || !leible) { if (directo) execvp(directo[0], directo); ejecuta(orden); }
  Clase c = clasifica(real);
  if (c.agente && c.tipo != PESADO && !forzado) {   // otro agente no es una prueba: va con los chats y sus órdenes harán cola una a una
    if (cg[0]) { char d[RUTA + 64]; snprintf(d, sizeof d, "%s/chats/aux-%d", cg, (int)getpid()); entra(d); }
    unsetenv("BLAZT_JOB"); unsetenv("BLAZT_CHAT");
    ejecuta(orden);
  }
  char corta_o[200]; ensena(leible, corta_o, sizeof corta_o);
  if (forzado) {
    if (c.tipo != PESADO) { c.tipo = PESADO; if (c.mb < 1500) c.mb = 1500; }
    if (mb > 0) c.mb = mb;
    if (!strcmp(c.firma, "orden")) snprintf(c.firma, sizeof c.firma, "manual:%.40s", base(directo ? directo[0] : corta_o));
  }

  char cwd[PATH_MAX];
  if (!getcwd(cwd, sizeof cwd)) copia(cwd, sizeof cwd, "?");
  struct timespec ts; clock_gettime(CLOCK_REALTIME, &ts);
  snprintf(id, sizeof id, "%lx-%d", (long)(ts.tv_sec * 1000 + ts.tv_nsec / 1000000), (int)getpid());
  const char *ses = env_o("CLAUDE_CODE_SESSION_ID", env_o("CODEX_THREAD_ID", env_o("BLAZT_SESION", "")));

  bool guardia = conecta();
  if (guardia) {
    char m[PATH_MAX + 1024];
    snprintf(m, sizeof m, "HOLA\t%s\t%d\t%s\t%d\t%s\t%s\t%s\t%s\t%d\t%d\t%s\t%s\t%s\n", id, (int)getpid(), cli, (int)pid_cli, ses, limpia(cwd),
             limpia(c.clase), limpia(c.firma), (int)c.tipo, c.mb, env_o("BLAZT_ESPERA_MAX", "0"), padre, corta_o);
    envia(m);
  }

  struct sigaction sa = {.sa_sigaction = al_cortar, .sa_flags = SA_SIGINFO};
  sigaction(SIGTERM, &sa, NULL); sigaction(SIGINT, &sa, NULL); sigaction(SIGHUP, &sa, NULL);
  struct sigaction sh = {.sa_handler = al_hijo};
  sigaction(SIGCHLD, &sh, NULL);
  sigset_t bloq, orig;                           // SIGCHLD solo entra durante ppoll: así no se pierde ninguno
  sigemptyset(&bloq); sigaddset(&bloq, SIGCHLD);
  sigprocmask(SIG_BLOCK, &bloq, &orig);

  // Turno. Una orden ligera recibe VIA al instante y una pesada, ESPERA (repetido cada pocos segundos).
  // Si el guardián no da señales de vida, se sigue sin él.
  ultimo = ahora_ms();
  bool en_cola = false;
  while (guardia && sock >= 0) {
    char *m = mensaje();
    if (m) {
      if (!strncmp(m, "ESPERA", 6)) en_cola = true;
      int r = atiende(m);
      if (r > 0) break;
      if (r < 0) return 75;                     // EX_TEMPFAIL: inténtalo más tarde
      continue;
    }
    if (corta) return 128 + corta;
    if (sock < 0) break;
    if (ahora_ms() - ultimo > (en_cola ? 40000 : 1500)) break;
    struct pollfd p = {.fd = sock, .events = POLLIN};
    poll(&p, 1, en_cola ? 5000 : 200);
  }

  bool fuera_de_ram = c.tipo == PESADO && !getenv("TMPDIR") && tmp_en_ram();
  hijo = fork();
  if (hijo < 0) { sigprocmask(SIG_SETMASK, &orig, NULL); if (directo) execvp(directo[0], directo); ejecuta(orden); }
  if (hijo == 0) {
    prctl(PR_SET_PDEATHSIG, SIGKILL);
    sigprocmask(SIG_SETMASK, &orig, NULL);
    signal(SIGTERM, SIG_DFL); signal(SIGINT, SIG_DFL); signal(SIGHUP, SIG_DFL); signal(SIGCHLD, SIG_DFL);
    if (cg[0]) {
      char d[RUTA + 64], f[RUTA + 96];
      snprintf(d, sizeof d, "%s/trabajos/t-%s", cg, id);
      if (entra(d)) { snprintf(f, sizeof f, "%s/memory.oom.group", d); pon(f, "1"); }
    }
    pon("/proc/self/oom_score_adj", "800");     // si falta memoria, el kernel elige esto antes que el escritorio
    if (c.tipo == PESADO) syscall(SYS_ioprio_set, 1, 0, 3 << 13);   // disco solo cuando nadie más lo pide
    setenv("BLAZT_JOB", id, 1);
    unsetenv("BASH_ENV"); unsetenv("BLAZT_CHAT");
    if (fuera_de_ram) {
      char d[64]; snprintf(d, sizeof d, "/var/tmp/blazt-%u", (unsigned)getuid());
      struct stat st;
      mkdir(d, 0700);
      if (!lstat(d, &st) && S_ISDIR(st.st_mode) && st.st_uid == getuid()) setenv("TMPDIR", d, 1);
    }
    if (directo) { execvp(directo[0], directo); fprintf(stderr, "blazt: %s: %s\n", directo[0], strerror(errno)); _exit(127); }
    ejecuta(orden);
  }
  if (cg[0]) snprintf(mi_cg, sizeof mi_cg, "%s/trabajos/t-%s", cg, id);
  if (guardia) envia("EMPIEZA\n");

  int est = 0;
  int64_t ini = ahora_ms();
  for (;;) {
    pid_t r = waitpid(hijo, &est, WNOHANG);
    if (r == hijo || (r < 0 && errno == ECHILD)) break;
    for (char *m; (m = mensaje());) atiende(m);
    if (corta) { int s = corta; corta = 0; suelta_pausa(); if (!del_teclado) kill(hijo, s); }
    struct pollfd p = {.fd = sock, .events = POLLIN};
    ppoll(&p, sock >= 0 ? 1 : 0, &(struct timespec){.tv_sec = 5}, &orig);
  }
  bool matado = WIFSIGNALED(est) && WTERMSIG(est) == SIGKILL;
  if (!matado && WIFEXITED(est) && WEXITSTATUS(est) == 137) matado = true;
  for (int v = 0; v < (matado && !motivo[0] ? 6 : 1); v++) {
    for (char *m; (m = mensaje());) atiende(m);
    if (matado && !motivo[0] && sock >= 0) { struct pollfd p = {.fd = sock, .events = POLLIN}; poll(&p, 1, 50); }
  }
  char d1[40];
  long s = (long)((ahora_ms() - ini) / 1000);
  if (motivo[0]) {
    di(L("PARADO a propósito para que no se bloquee el ordenador. No es un fallo de tu código ni de la prueba.", "STOPPED on purpose so that the computer does not freeze. It is not a fault in your code or in the test."));
    di(L("Motivo: %s", "Reason: %s"), motivo);
    di(L("Qué hacer: no lo repitas igual, porque se pararía otra vez; %s. Lánzalo así ahora mismo: si hay otra prueba en marcha, esperará su turno solo.", "What to do: do not repeat it as it is, because it would be stopped again; %s. Run it like that right now: if another test is running, it will wait its turn by itself."), consejo(c.clase));
  } else if (oom_en_cgroup() > 0) {
    di(L("PARADO por el límite de memoria de las pruebas tras %s. No es un fallo de tu código.", "STOPPED by the memory limit for tests after %s. It is not a fault in your code."), dura(d1, sizeof d1, s));
    di(L("Qué hacer: no lo repitas igual, porque se pararía otra vez; %s.", "What to do: do not repeat it as it is, because it would be stopped again; %s."), consejo(c.clase));
    char tope[64]; snprintf(tope, sizeof tope, "TOPE\t%s\n", d1); envia(tope);
    matado = true;
  } else if (hubo_pausa) {
    di(L("Aviso: esta ejecución estuvo pausada un rato por falta de memoria. Si ves errores de tiempo agotado, repítela antes de darlos por buenos.", "Notice: this run was paused for a while because memory ran short. If you see timeout errors, repeat it before trusting them."));
  }
  char fin[32]; snprintf(fin, sizeof fin, "FIN\t%d\n", WIFEXITED(est) ? WEXITSTATUS(est) : 128);
  envia(fin);                                   // el guardián aprende cuánto pide de verdad solo si acabó bien
  if (mi_cg[0]) rmdir(mi_cg);                   // si queda algo vivo dentro, falla y lo recoge el guardián
  if (WIFEXITED(est)) return WEXITSTATUS(est);
  int sg = WIFSIGNALED(est) ? WTERMSIG(est) : SIGKILL;
  if (!matado) {                                // murió por una señal: se termina igual, como si blazt no estuviera
    prctl(PR_SET_DUMPABLE, 0);
    signal(sg, SIG_DFL); sigset_t v; sigemptyset(&v); sigprocmask(SIG_SETMASK, &v, NULL); kill(getpid(), sg);
  }
  return 128 + sg;
}
