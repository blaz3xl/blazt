// blaztd: guardián de memoria. Un solo proceso, sin dependencias y fijado en RAM (mlockall):
// tiene que seguir respondiendo justo cuando la máquina se queda sin memoria.
//   blaztd --ancla   prepara el árbol de cgroups y se queda sosteniéndolo (servicio blazt)
//   blaztd           vigila, da turnos, pausa y para (servicio blaztd)
#include "comun.h"
#include <dirent.h>
#include <spawn.h>
#include <sys/mman.h>
#include <sys/statfs.h>

#define MAXT 128
#define MAXC 64
#define MAXA 512
#define MAXV 32
extern char **environ;

enum Est { NUEVO, COLA, CORRE, PAUSA, RESTO };   // RESTO: la orden acabó pero dejó procesos vivos
static const char *EST[] = {"nuevo", "cola", "corre", "pausa", "resto"};
enum { LIGERO = 0, SERVIDOR = 1, PESADO = 2 };

typedef struct {
  bool usado;
  char id[48], cli[16], ses[48], proy[48], clase[24], firma[80], orden[200];
  int pid, pid_cli, tipo, mb, espera_max;
  int fd; char buf[5632]; size_t nb;
  enum Est est;
  int64_t llega, inicio, pausa_desde, pausado, fin, pico_en, cpu_en, ocioso_desde, dicho_en;
  long mem, pico, shm;
  uint64_t cpu; int cpu_pct;
  bool matando, pausa_manual, anidado;     // anidado: dentro corre otro agente, cuyas órdenes son trabajos aparte
  int salida;                              // código con el que acabó; -1 si no se sabe
} Trabajo;
static Trabajo T[MAXT];

typedef struct {
  bool usado, visto, matado, sabido;       // sabido: Docker ya ha dicho cómo se llama y qué límite tiene
  char id[65], nombre[48], serv[32], ses[48], proy[48], dir[RUTA];
  int pid_cli; long mem, limite; int64_t desde, pregunta;
} Cont;
static Cont K[MAXC];

typedef struct { char firma[132]; int p1, p2, dur, n; } Aprendido;
static Aprendido A[MAXA]; static int nA; static bool A_sucio; static int64_t A_guardado;

typedef struct { char clave[48]; char txt[900]; } Aviso;
static Aviso V[MAXV]; static int iV;

static struct {
  long reserva, pausa, parada;      // MB libres: por debajo de cada uno se deja de admitir, se pausa y se para
  int max_pesados, espera_max, pausa_max, tope_pct;
  char registrar[RUTA], aviso_cmd[RUTA], proteger[RUTA];
  struct { char txt[64]; int mb, tipo; } regla[24]; int nreglas;
} C;

static char cg[RUTA], run[RUTA], estado[RUTA], proc[RUTA];
static long total, disp, swap_t, swap_l, shmem, tmp_mb, tope_base;
static int psi_s10, psi_f10, psi_f60, psi_trab;    // centésimas de %
static int nivel; static int64_t nivel_desde, ult_accion, ahora;
static int srv = -1;
static bool simulado;                    // con BLAZT_PROC falso no se toca nada real fuera del cgroup de pruebas
static bool cambio;
static int64_t sig_tick;                 // próxima medición; un trabajo nuevo la adelanta

static void nivel_txt(char *b, size_t n) {
  const char *t[] = {L("tranquilo", "fine"), L("justo", "tight"), L("lleno", "full"), L("límite", "critical")};
  copia(b, n, t[nivel]);
}

// ---------- registro de lo que hace ----------
static char pend[16384]; static size_t npend;      // se vuelca a disco solo en calma: escribir puede bloquear
static void evento(const char *fmt, ...) {
  char b[1400]; time_t t = time(NULL); struct tm tm; localtime_r(&t, &tm);
  size_t n = strftime(b, sizeof b, "%Y-%m-%d %H:%M:%S\t", &tm);
  va_list a; va_start(a, fmt); int r = vsnprintf(b + n, sizeof b - n - 1, fmt, a); va_end(a);
  n += (size_t)r < sizeof b - n - 1 ? (size_t)r : sizeof b - n - 2;
  b[n++] = '\n'; b[n] = 0;
  char f[RUTA + 32]; snprintf(f, sizeof f, "%s/eventos", run);
  int fd = open(f, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
  if (fd >= 0) { ssize_t w = write(fd, b, n); (void)w; close(fd); }
  if (npend + n < sizeof pend) { memcpy(pend + npend, b, n); npend += n; }
  cambio = true;
}
static void vuelca_eventos(void) {
  if (!npend || nivel > 1) return;
  char f[RUTA + 32], g[RUTA + 32]; struct stat st;
  snprintf(f, sizeof f, "%s/eventos.log", estado);
  if (!stat(f, &st) && st.st_size > 1 << 20) { snprintf(g, sizeof g, "%s/eventos.1.log", estado); rename(f, g); }
  int fd = open(f, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
  if (fd < 0) return;
  ssize_t w = write(fd, pend, npend); (void)w; close(fd); npend = 0;
}

// ---------- configuración ----------
static void conf_lee(void) {
  C.reserva = 2500; C.pausa = 1600; C.parada = 900;
  C.max_pesados = 2; C.espera_max = 25 * 60; C.pausa_max = 15 * 60; C.tope_pct = 55;
  char f[RUTA], b[8192];
  const char *v = getenv("BLAZT_CONF");
  if (v && *v) copia(f, sizeof f, v); else snprintf(f, sizeof f, "%s/.config/blazt/blazt.conf", env_o("HOME", "/tmp"));
  if (lee(f, b, sizeof b) <= 0) return;
  for (char *l = b, *sig; l && *l; l = sig) {
    sig = strchr(l, '\n'); if (sig) *sig++ = 0;
    l[strcspn(l, "#")] = 0;
    char *e = strchr(l, '='); if (!e) continue;
    *e++ = 0;
    while (isspace((unsigned char)*l)) l++;
    for (char *z = l + strlen(l); z > l && isspace((unsigned char)z[-1]);) *--z = 0;
    while (isspace((unsigned char)*e)) e++;
    for (char *z = e + strlen(e); z > e && isspace((unsigned char)z[-1]);) *--z = 0;
    if (!strcmp(l, "reserva_mb")) C.reserva = atol(e);
    else if (!strcmp(l, "pausa_mb")) C.pausa = atol(e);
    else if (!strcmp(l, "parada_mb")) C.parada = atol(e);
    else if (!strcmp(l, "max_pesados")) C.max_pesados = atoi(e) > 0 ? atoi(e) : 1;
    else if (!strcmp(l, "espera_max_min")) C.espera_max = atoi(e) * 60;
    else if (!strcmp(l, "pausa_max_min")) C.pausa_max = atoi(e) * 60;
    else if (!strcmp(l, "tope_pruebas_pct")) C.tope_pct = atoi(e) >= 10 && atoi(e) <= 90 ? atoi(e) : 55;
    else if (!strcmp(l, "registrar")) copia(C.registrar, sizeof C.registrar, e);
    else if (!strcmp(l, "aviso_cmd")) copia(C.aviso_cmd, sizeof C.aviso_cmd, e);
    else if (!strcmp(l, "proteger")) copia(C.proteger, sizeof C.proteger, e);
    else if (!strcmp(l, "regla") && C.nreglas < 24) {        // regla = texto | MB | pesado|servidor|ligero
      char *a = strchr(e, '|'); if (!a) continue; *a++ = 0;
      char *t = strchr(a, '|'); if (t) *t++ = 0;
      for (char *z = e + strlen(e); z > e && z[-1] == ' ';) *--z = 0;
      copia(C.regla[C.nreglas].txt, 64, e); C.regla[C.nreglas].mb = atoi(a);
      C.regla[C.nreglas].tipo = !t || strstr(t, "pesado") ? PESADO : strstr(t, "servidor") ? SERVIDOR : LIGERO;
      C.nreglas++;
    }
  }
}

// ---------- lecturas ----------
static long campo(const char *b, const char *k) { const char *p = strstr(b, k); return p ? atol(p + strlen(k)) : 0; }
static int psi(const char *b, const char *linea, const char *k) {
  const char *p = strstr(b, linea); if (!p) return 0;
  p = strstr(p, k); return p ? (int)(atof(p + strlen(k)) * 100) : 0;
}
static void lee_maquina(void) {
  char f[RUTA + 32], b[4096];
  snprintf(f, sizeof f, "%s/meminfo", proc);
  if (lee(f, b, sizeof b) > 0) {
    total = campo(b, "MemTotal:") / 1024; disp = campo(b, "MemAvailable:") / 1024;
    swap_t = campo(b, "SwapTotal:") / 1024; swap_l = campo(b, "SwapFree:") / 1024; shmem = campo(b, "Shmem:") / 1024;
  }
  snprintf(f, sizeof f, "%s/pressure/memory", proc);
  if (lee(f, b, sizeof b) > 0) { psi_s10 = psi(b, "some", "avg10="); psi_f10 = psi(b, "full", "avg10="); psi_f60 = psi(b, "full", "avg60="); }
  snprintf(f, sizeof f, "%s/trabajos/memory.pressure", cg);
  psi_trab = lee(f, b, sizeof b) > 0 ? psi(b, "full", "avg10=") : 0;
  struct statfs s;
  tmp_mb = !statfs("/tmp", &s) && s.f_type == 0x01021994 ? (long)((s.f_blocks - s.f_bfree) * (unsigned long)s.f_bsize >> 20) : 0;
}
// Memoria que solo se recupera cerrando: anónima + compartida + swap (la caché de disco no cuenta).
static long mem_cgroup(const char *dir, long *shm, long *swp) {
  char f[RUTA + 96], b[8192];
  snprintf(f, sizeof f, "%s/memory.stat", dir);
  if (lee(f, b, sizeof b) <= 0) return -1;
  long an = !strncmp(b, "anon ", 5) ? atol(b + 5) : campo(b, "\nanon "), sh = campo(b, "\nshmem ");
  if (shm) *shm = sh >> 20;
  snprintf(f, sizeof f, "%s/memory.swap.current", dir);
  long sw = lee(f, b, sizeof b) > 0 ? atol(b) : 0;
  if (swp) *swp = sw >> 20;
  return (an + sh + sw) >> 20;
}
static void dir_de(const Trabajo *t, char *d, size_t n) { snprintf(d, n, "%s/trabajos/t-%s", cg, t->id); }
static bool poblado(const char *dir) {
  char f[RUTA + 96], b[256];
  snprintf(f, sizeof f, "%s/cgroup.events", dir);
  return lee(f, b, sizeof b) > 0 && strstr(b, "populated 1");
}

// ---------- lo aprendido ----------
static Aprendido *aprendido(const Trabajo *t, bool crea) {
  char k[132]; snprintf(k, sizeof k, "%s|%s", t->proy, t->firma);
  for (int i = 0; i < nA; i++) if (!strcmp(A[i].firma, k)) return &A[i];
  if (!crea) return NULL;
  int i = nA < MAXA ? nA++ : (int)(ahora % MAXA);
  memset(&A[i], 0, sizeof A[i]); copia(A[i].firma, sizeof A[i].firma, k);
  return &A[i];
}
static long esperado(const Trabajo *t);
static bool de_docker(const Trabajo *t) { return !strncmp(t->firma, "docker", 6); }   // gasta fuera: aquí solo vive el cliente
static void aprende(Trabajo *t) {
  long s = (ahora - t->inicio - t->pausado) / 1000;
  if (!t->inicio || t->matando || t->anidado || de_docker(t) || !strcmp(t->firma, "orden")) return;
  if (t->salida && s < 20 && t->pico < esperado(t)) return;                 // falló enseguida: no dice cuánto pide de verdad
  if (t->tipo == LIGERO && t->pico < 400 && !aprendido(t, false)) return;   // lo ligero no se apunta
  Aprendido *a = aprendido(t, true);
  a->p2 = a->n ? a->p1 : (int)t->pico; a->p1 = (int)t->pico;
  a->dur = a->n ? (int)((a->dur * 2 + s) / 3) : (int)s;
  a->n++; A_sucio = true;
}
static void apr_ruta(char *f, size_t n) { snprintf(f, n, "%s/aprendido.tsv", estado); }
static void apr_lee(void) {
  static char b[MAXA * 170]; char f[RUTA + 32]; apr_ruta(f, sizeof f);
  if (lee(f, b, sizeof b) <= 0) return;
  for (char *l = b, *sig; l && *l && nA < MAXA; l = sig) {
    sig = strchr(l, '\n'); if (sig) *sig++ = 0;
    Aprendido a = {0};
    if (sscanf(l, "%d\t%d\t%d\t%d\t%131[^\n]", &a.p1, &a.p2, &a.dur, &a.n, a.firma) == 5) A[nA++] = a;
  }
}
static void apr_guarda(void) {
  if (!A_sucio || nivel > 0 || ahora - A_guardado < 20000) return;
  char f[RUTA + 32], g[RUTA + 40]; apr_ruta(f, sizeof f); snprintf(g, sizeof g, "%s.n", f);
  int fd = open(g, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
  if (fd < 0) return;
  for (int i = 0; i < nA; i++) dprintf(fd, "%d\t%d\t%d\t%d\t%s\n", A[i].p1, A[i].p2, A[i].dur, A[i].n, A[i].firma);
  close(fd); rename(g, f); A_sucio = false; A_guardado = ahora;
}
static long esperado(const Trabajo *t) {
  const Aprendido *a = aprendido(t, false);
  if (!a) return t->mb;
  long m = a->p1 > a->p2 ? a->p1 : a->p2;
  return m + m / 8;
}
// Lo que aún puede crecer un trabajo en marcha. Si lleva un minuto sin crecer, casi nada.
static long pendiente(const Trabajo *t) {
  long e = esperado(t);
  if (ahora - t->inicio > 90000 && ahora - t->pico_en > 60000) return e / 10;
  return e > t->mem ? e - t->mem : 0;
}

// ---------- mensajes ----------
static void manda(Trabajo *t, const char *fmt, ...) {
  if (t->fd < 0) return;
  char b[1600]; va_list a; va_start(a, fmt); int n = vsnprintf(b, sizeof b - 1, fmt, a); va_end(a);
  if (n > (int)sizeof b - 2) n = (int)sizeof b - 2;
  b[n++] = '\n';
  ssize_t r = send(t->fd, b, (size_t)n, MSG_NOSIGNAL | MSG_DONTWAIT); (void)r;
}
static void avisa_luego(const char *ses, int pid_cli, const char *txt) {   // se entrega con la próxima orden de ese agente
  Aviso *v = &V[iV++ % MAXV];
  if (ses && *ses) copia(v->clave, sizeof v->clave, ses); else snprintf(v->clave, sizeof v->clave, "pid:%d", pid_cli);
  copia(v->txt, sizeof v->txt, txt);
}
static void lanza(const char *prog, const char *arg) {
  char *av[] = {(char *)prog, (char *)arg, NULL}; pid_t p;
  posix_spawnattr_t at; sigset_t s;
  sigemptyset(&s); sigaddset(&s, SIGCHLD); sigaddset(&s, SIGPIPE);
  posix_spawnattr_init(&at); posix_spawnattr_setsigdefault(&at, &s); posix_spawnattr_setflags(&at, POSIX_SPAWN_SETSIGDEF);
  posix_spawn(&p, prog, NULL, &at, av, environ);
  posix_spawnattr_destroy(&at);
}
// El aviso para tu programa («aviso_cmd») sale del ordenador: lleva el proyecto y el motivo, nunca la orden, que puede llevar claves.
__attribute__((format(printf, 1, 2))) static void avisa_fuera(const char *fmt, ...) {
  if (!C.aviso_cmd[0]) return;
  char x[900]; va_list a; va_start(a, fmt); vsnprintf(x, sizeof x, fmt, a); va_end(a);
  lanza(C.aviso_cmd, x);
}
static void avisa_prueba(const Trabajo *t, const char *que, const char *por, const char *fin) {
  avisa_fuera(L("blazt ha %s de %s%s%s%s: %c%s%s", "blazt %s in %s%s%s%s: %c%s%s"), que, t->proy, *t->cli ? " (" : "", t->cli, *t->cli ? ")" : "", tolower((unsigned char)*por), por + 1, fin);
}
#define YA_LO_SABE L(" El agente ya sabe por qué y cómo seguir.", " The agent already knows why and how to go on.")
static void nombre_corto(const Trabajo *t, char *b, size_t n) {
  char o[64]; copia(o, sizeof o, t->orden);
  if (strlen(t->orden) > 60) { size_t l = 57; while (l && ((unsigned char)o[l] & 0xC0) == 0x80) l--; strcpy(o + l, "…"); }
  snprintf(b, n, L("«%s» de %s%s%s%s", "“%s” in %s%s%s%s"), o, t->proy, *t->cli ? " (" : "", t->cli, *t->cli ? ")" : "");
}

// ---------- acciones ----------
static void congela(Trabajo *t, bool si) {
  char d[RUTA + 64], f[RUTA + 96]; dir_de(t, d, sizeof d); snprintf(f, sizeof f, "%s/cgroup.freeze", d);
  pon(f, si ? "1" : "0");
}
static void pausa(Trabajo *t, const char *por, bool manual) {
  char n[200]; nombre_corto(t, n, sizeof n);
  congela(t, true); t->est = PAUSA; t->pausa_desde = ahora; t->pausa_manual = manual; ult_accion = ahora;
  manda(t, L("PAUSA\t%s Se reanuda solo; no lo mates ni lo relances.", "PAUSA\t%s It resumes by itself; do not kill it or run it again."), por);
  evento("pausa\t%s\t%s", n, por);
}
static void sigue(Trabajo *t) {
  char n[200], d[40]; nombre_corto(t, n, sizeof n);
  long s = (long)((ahora - t->pausa_desde) / 1000);
  congela(t, false); t->est = t->fd < 0 && t->fin ? RESTO : CORRE; t->pausado += ahora - t->pausa_desde; t->pausa_manual = false; ult_accion = ahora;
  manda(t, L("SIGUE\tha estado %s en pausa por falta de memoria.", "SIGUE\tit was paused for %s because memory ran short."), dura(d, sizeof d, s));
  evento("reanuda\t%s\ttras %s", n, d);
}
static void mata(Trabajo *t, const char *por, bool manual) {
  char n[200], d[RUTA + 64], f[RUTA + 96]; nombre_corto(t, n, sizeof n); dir_de(t, d, sizeof d);
  bool sigue_ahi = t->fd >= 0;
  manda(t, "MATA\t%s", por);
  snprintf(f, sizeof f, "%s/cgroup.kill", d);
  if (!pon(f, "1") && t->pid > 1 && sigue_ahi) kill(t->pid, SIGTERM);
  t->matando = true; ult_accion = ahora;
  if (!sigue_ahi) {
    char x[900]; snprintf(x, sizeof x, L("AVISO: he cerrado los procesos que seguían abiertos de %s para que no se bloquee el ordenador. %s", "NOTICE: I closed the processes still open from %s so that the computer does not freeze. %s"), n, por);
    avisa_luego(t->ses, t->pid_cli, x);
  }
  evento("para\t%s\t%s", n, por);
  if (!manual) avisa_prueba(t, sigue_ahi ? L("parado una prueba", "stopped a test") : L("cerrado lo que dejó abierto una prueba", "closed what a test left open"), por, sigue_ahi ? YA_LO_SABE : "");
}

static bool pesa(const Trabajo *t) { return t->tipo == PESADO || t->mem >= 600; }

// ---------- turnos ----------
enum { SITIO, FALTA_TURNO, FALTA_MEMORIA };
static int hay_sitio(const Trabajo *t) {
  long pend_mb = 0; int n = 0;
  for (int i = 0; i < MAXT; i++) {
    const Trabajo *j = &T[i];
    if (!j->usado || j == t || j->matando || (j->est != CORRE && j->est != PAUSA) || !pesa(j)) continue;
    bool parada = j->ocioso_desde && ahora - j->ocioso_desde > 60000 && !de_docker(j);     // un minuto sin usar CPU: ya no estorba
    if (j->tipo == PESADO && !j->anidado && !parada && ahora - j->inicio < 30 * 60000) n++;
    pend_mb += j->tipo == PESADO ? pendiente(j) : 0;
  }
  long e = esperado(t), libre = disp - pend_mb;
  if (nivel >= 2) return FALTA_MEMORIA;
  if (t->tipo == PESADO && n >= C.max_pesados) return FALTA_TURNO;
  if (!n) {     // no hay a quién esperar: si cabe por encima del límite, o ya ha esperado, arranca vigilado
    if (libre - e >= C.parada) return SITIO;
    return ahora - t->llega > 45000 && disp > C.pausa + 300 ? SITIO : FALTA_MEMORIA;
  }
  return libre - e >= C.reserva - 500 ? SITIO : FALTA_MEMORIA;
}
static void explica_cola(Trabajo *t, int pos, int por) {
  if (t->dicho_en && ahora - t->dicho_en < 5 * 60000) return;
  if (!t->dicho_en && ahora - t->llega < 1200) return;           // esperas cortas, en silencio
  t->dicho_en = ahora;
  char a[40], b[40], c[40], n[200], quien[400] = "";
  Trabajo *m = NULL;
  for (int i = 0; i < MAXT; i++) if (T[i].usado && (T[i].est == CORRE || T[i].est == PAUSA) && !T[i].matando && pesa(&T[i]) && (!m || T[i].mem > m->mem)) m = &T[i];
  if (m) {
    const Aprendido *ap = aprendido(m, false); nombre_corto(m, n, sizeof n);
    snprintf(quien, sizeof quien, L(" Ahora trabaja %s: %s, lleva %s%s%s.", " Now running: %s: %s, %s so far%s%s."), n, megas(a, sizeof a, m->mem), dura(b, sizeof b, (long)((ahora - m->inicio) / 1000)),
             ap && ap->dur > 20 ? L(" y suele tardar ", ", usually takes ") : "", ap && ap->dur > 20 ? dura(c, sizeof c, ap->dur) : "");
  }
  char falta[200] = "";
  if (por == FALTA_MEMORIA) { char l[40]; snprintf(falta, sizeof falta, L(" Quedan %s libres y esta orden suele pedir %s.", " %s free and this command usually needs %s."), megas(l, sizeof l, disp), megas(a, sizeof a, esperado(t))); }
  manda(t, L("COLA\tEN COLA (puesto %d).%s%s Arranca sola en cuanto haya sitio: no la relances ni la mates. Mientras, puedes seguir con tareas ligeras.", "COLA\tQUEUED (position %d).%s%s It starts by itself as soon as there is room: do not run it again or kill it. Meanwhile you can go on with light tasks."), pos, falta, quien);
}
static void arranca(Trabajo *t) {
  if (t->dicho_en) {
    char d[40]; manda(t, L("COLA\tEMPIEZA tras %s en cola.", "COLA\tSTARTING after %s in the queue."), dura(d, sizeof d, (long)((ahora - t->llega) / 1000)));
    char n[200]; nombre_corto(t, n, sizeof n); evento(L("turno\t%s\ttras %s en cola", "turno\t%s\tafter %s in the queue"), n, d);
  }
  t->est = CORRE; t->inicio = t->pico_en = ahora;
  if (sig_tick > ahora + 400) sig_tick = ahora + 400;
  manda(t, "VIA\t0"); cambio = true;
}
static void late(void) {                        // señal de vida para quien espera turno
  static int64_t ult; if (ahora - ult < 8000) return;
  ult = ahora; for (int i = 0; i < MAXT; i++) if (T[i].usado && T[i].est == COLA) manda(&T[i], "ESPERA\t");
}
static void reparte(void) {
  late();
  int pos = 0; int64_t desde = 0; int ult = -1;
  for (;;) {        // por orden de llegada
    Trabajo *t = NULL; int it = -1;
    for (int i = 0; i < MAXT; i++) if (T[i].usado && T[i].est == COLA && (T[i].llega > desde || (T[i].llega == desde && i > ult)) && (!t || T[i].llega < t->llega)) { t = &T[i]; it = i; }
    if (!t) return;
    desde = t->llega; ult = it; pos++;
    int por = hay_sitio(t);
    if (por == SITIO) { arranca(t); pos--; continue; }
    int tope = t->espera_max > 0 ? t->espera_max : C.espera_max;
    if (ahora - t->llega > (int64_t)tope * 1000) {
      char d[40], n[200]; nombre_corto(t, n, sizeof n);
      manda(t, L("NO\tSIN SITIO tras %s. Este comando NO se ha ejecutado. Sigue con otra tarea ligera y vuelve a lanzarlo dentro de unos minutos.", "NO\tNO ROOM after %s. This command was NOT run. Go on with another light task and run it again in a few minutes."), dura(d, sizeof d, (long)((ahora - t->llega) / 1000)));
      evento(L("sin sitio\t%s\ttras %s", "sin sitio\t%s\tafter %s"), n, d);
      shutdown(t->fd, SHUT_WR); t->est = NUEVO; continue;
    }
    explica_cola(t, pos, por);
    if (ahora - t->llega > 10 * 60000) return;    // el primero lleva mucho: que no se le cuele nadie
  }
}

// ---------- Docker (los contenedores viven fuera de nuestro cgroup) ----------
static int docker_pide(const char *metodo, const char *ruta, char *b, size_t n, int ms) {
  struct sockaddr_un a = {.sun_family = AF_UNIX};
  copia(a.sun_path, sizeof a.sun_path, env_o("BLAZT_DOCKER", "/var/run/docker.sock"));
  int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
  if (fd < 0) return -1;
  if (connect(fd, (struct sockaddr *)&a, sizeof a)) { close(fd); return -1; }
  char q[256]; int l = snprintf(q, sizeof q, "%s %s HTTP/1.0\r\nHost: d\r\nContent-Length: 0\r\n\r\n", metodo, ruta);
  size_t t = 0; int64_t fin = ahora_ms() + ms;
  if (send(fd, q, (size_t)l, MSG_NOSIGNAL) != l) { close(fd); return -1; }
  while (t < n - 1) {
    struct pollfd p = {.fd = fd, .events = POLLIN}; int queda = (int)(fin - ahora_ms());
    if (queda <= 0 || poll(&p, 1, queda) <= 0) break;
    ssize_t r = recv(fd, b + t, n - 1 - t, 0); if (r <= 0) break;
    t += (size_t)r;
  }
  close(fd); b[t] = 0;
  return !strncmp(b, "HTTP/1.", 7) ? atoi(b + 9) : -1;
}
static void cont_nombre(Cont *k, int ms) {     // nombre y límite
  static char b[32768]; char r[128];
  k->pregunta = ahora;
  snprintf(r, sizeof r, "/containers/%s/json", k->id);
  if (docker_pide("GET", r, b, sizeof b, ms) != 200) return;
  char *p = strstr(b, "\"Name\":\"/");
  if (p) { p += 9; size_t l = strcspn(p, "\""); if (l >= sizeof k->nombre) l = sizeof k->nombre - 1; memcpy(k->nombre, p, l); k->nombre[l] = 0; }
  k->limite = campo(b, "\"Memory\":") >> 20; k->sabido = p && strstr(b, "\"Memory\":");
  if ((p = strstr(b, "\"com.docker.compose.service\":\""))) { p += 30; size_t l = strcspn(p, "\""); if (l >= sizeof k->serv) l = sizeof k->serv - 1; memcpy(k->serv, p, l); k->serv[l] = 0; }
  if (!k->proy[0] && (p = strstr(b, "\"com.docker.compose.project\":\""))) { p += 30; size_t l = strcspn(p, "\""); if (l >= sizeof k->proy) l = sizeof k->proy - 1; memcpy(k->proy, p, l); k->proy[l] = 0; }
}
static bool cont_libre(const Cont *k) {      // ¿se puede parar? Solo los que no tienen un límite propio razonable, y sabiendo que no es de los protegidos
  return k->usado && !k->matado && k->sabido && (!k->limite || k->limite > 3000) && !(C.proteger[0] && strstr(C.proteger, k->nombre));
}
static void mira_contenedores(bool primera) {
  const char *D[] = {"/sys/fs/cgroup/system.slice", "/sys/fs/cgroup/docker.slice"};
  if (simulado) { D[0] = D[1] = getenv("BLAZT_DOCKER_CG"); if (!D[0]) return; }
  int preguntas = 0;
  for (int i = 0; i < MAXC; i++) K[i].visto = false;
  for (int k = 0; k < 2; k++) {
    DIR *d = opendir(D[k]); if (!d) continue;
    for (struct dirent *e; (e = readdir(d));) {
      if (strncmp(e->d_name, "docker-", 7) || !strstr(e->d_name, ".scope")) continue;
      char id[65]; copia(id, sizeof id, e->d_name + 7);
      Cont *c = NULL, *libre = NULL;
      for (int i = 0; i < MAXC; i++) { if (K[i].usado && !strcmp(K[i].id, id)) c = &K[i]; else if (!K[i].usado && !libre) libre = &K[i]; }
      if (!c) {
        if (!(c = libre)) continue;
        memset(c, 0, sizeof *c); c->usado = true; copia(c->id, sizeof c->id, id); copia(c->nombre, 13, id);
        snprintf(c->dir, sizeof c->dir, "%s/%.200s", D[k], e->d_name); c->desde = primera ? 0 : ahora;
        // ¿quién lo ha arrancado? la última orden con «docker» en marcha o recién terminada
        Trabajo *q = NULL;
        if (!primera) for (int i = 0; i < MAXT; i++) if (T[i].usado && strstr(T[i].orden, "docker") && (!q || T[i].inicio > q->inicio)) q = &T[i];
        if (q) { copia(c->ses, sizeof c->ses, q->ses); copia(c->proy, sizeof c->proy, q->proy); c->pid_cli = q->pid_cli; }
      }
      c->visto = true; long m = mem_cgroup(c->dir, NULL, NULL); if (m >= 0) c->mem = m;
      if (!c->sabido && nivel == 0 && (!c->pregunta || ahora - c->pregunta > 15000) && preguntas++ < 2) cont_nombre(c, 250);
    }
    closedir(d);
  }
  for (int i = 0; i < MAXC; i++) if (K[i].usado && !K[i].visto) K[i].usado = false;
}
// ¿Es esta la orden que está usando ese contenedor? (docker exec tienda-backend-1 …, docker compose exec backend …)
static bool usa_cont(const Trabajo *t, const Cont *k) {
  if (!t->usado || t->fd < 0 || t->est < CORRE || !strstr(t->orden, "docker")) return false;
  return strstr(t->orden, k->nombre) || (k->serv[0] && strstr(t->orden, k->serv) && !strcasecmp(t->proy, k->proy));
}
static void mata_cont(Cont *c, const char *por) {
  char r[128], b[512], x[900]; bool dicho = false;
  for (int i = 0; i < MAXT; i++) if (usa_cont(&T[i], c)) { manda(&T[i], L("MATA\tEl contenedor «%s» se ha parado. %s", "MATA\tThe container “%s” was stopped. %s"), c->nombre, por); dicho = true; }
  snprintf(r, sizeof r, "/containers/%s/kill", c->id);
  int h = docker_pide("POST", r, b, sizeof b, 1500);
  c->matado = true; ult_accion = ahora;
  snprintf(x, sizeof x, L("AVISO: he parado el contenedor «%s» para que no se bloquee el ordenador. %s Si lo necesitas, arráncalo cuando no haya otras pruebas en marcha.", "NOTICE: I stopped the container “%s” so that the computer does not freeze. %s If you need it, start it when no other tests are running."), c->nombre, por);
  if (!dicho) avisa_luego(c->ses, c->pid_cli, x);
  evento(L("para\tcontenedor «%s»%s%s\t%s%s", "para\tcontainer “%s”%s%s\t%s%s"), c->nombre, c->proy[0] ? " de " : "", c->proy, por, h == 204 ? "" : L(" (Docker no ha contestado)", " (Docker did not answer)"));
  avisa_fuera(L("blazt ha parado el contenedor «%s»: %c%s", "blazt stopped the container “%s”: %c%s"), c->nombre, tolower((unsigned char)*por), por + 1);
}

// ---------- último recurso: procesos de agentes que no pasaron por el envoltorio ----------
typedef struct { int pid, ppid, raiz, cli; long mb; char com[17]; } Pr;
static Pr R[4096];
static bool es_cli(const char *c) { return !strncmp(c, "claude", 6) || !strncmp(c, "codex", 5) || !strncmp(c, "opencode", 8); }
static bool barre_sueltos(void) {
  if (simulado) return false;
  int n = 0; DIR *d = opendir("/proc"); if (!d) return false;
  for (struct dirent *e; (e = readdir(d)) && n < 4096;) {
    if (!isdigit((unsigned char)e->d_name[0])) continue;
    char f[64], b[1024]; snprintf(f, sizeof f, "/proc/%.12s/stat", e->d_name);
    if (lee(f, b, sizeof b) <= 0) continue;
    char *a = strchr(b, '('), *z = strrchr(b, ')'); if (!a || !z) continue;
    *z = 0; Pr *p = &R[n]; p->pid = atoi(b); copia(p->com, sizeof p->com, a + 1); p->raiz = p->cli = 0;
    char est; long rss = 0; int pp = 0;
    if (sscanf(z + 2, "%c %d %*d %*d %*d %*d %*u %*u %*u %*u %*u %*u %*u %*d %*d %*d %*d %*d %*d %*u %*u %ld", &est, &pp, &rss) != 3) continue;
    p->ppid = pp; p->mb = rss * 4 / 1024; n++;
  }
  closedir(d);
  for (int i = 0; i < n; i++) {
    int q = i, hijo = R[i].pid;
    if (es_cli(R[i].com)) continue;
    for (int v = 0; v < 24; v++) {
      int pp = R[q].ppid, k = -1;
      for (int j = 0; j < n; j++) if (R[j].pid == pp) { k = j; break; }
      if (k < 0) break;
      if (es_cli(R[k].com)) { R[i].raiz = hijo; R[i].cli = R[k].pid; break; }
      hijo = R[k].pid; q = k;
    }
  }
  int mejor = 0, cli = 0; long mayor = 400; char com[17] = "";
  for (int i = 0; i < n; i++) if (R[i].raiz == R[i].pid) {
    long s = 0, g = 0; const char *c = R[i].com;
    for (int j = 0; j < n; j++) if (R[j].raiz == R[i].pid) { s += R[j].mb; if (R[j].mb > g) { g = R[j].mb; c = R[j].com; } }
    if (s > mayor) { mayor = s; mejor = R[i].pid; cli = R[i].cli; copia(com, sizeof com, c); }
  }
  if (!mejor) return false;
  for (int j = 0; j < n; j++) if (R[j].raiz == mejor) kill(R[j].pid, SIGKILL);
  char a[40], b[40], x[900];
  snprintf(x, sizeof x, L("AVISO: he cerrado «%s» (%s), que colgaba de esta sesión, porque solo quedaban %s libres. Si lo necesitas, vuelve a abrirlo con menos carga.", "NOTICE: I closed “%s” (%s), which hung from this session, because only %s were free. If you need it, open it again when there is less load."), com, megas(a, sizeof a, mayor), megas(b, sizeof b, disp));
  avisa_luego(NULL, cli, x); evento(L("para\tproceso suelto «%s»\t%s; quedaban %s libres", "para\tstray process “%s”\t%s; %s were free"), com, a, b); avisa_fuera(L("blazt ha cerrado «%s» (%s), abierto desde un chat: solo quedaban %s libres.", "blazt closed “%s” (%s), opened from a chat: only %s were free."), com, a, b);
  ult_accion = ahora; return true;
}

static void actua(void) {
  if (ahora - ult_accion < (nivel == 3 ? 1500 : 2500)) return;
  for (int i = 0; i < MAXT; i++) if (T[i].usado && T[i].matando && ahora - ult_accion < 6000) return;   // aún está soltando memoria
  char a[40], b[40], c[40], por[400];
  if (nivel >= 2) {                      // 1.º lo que quedó abierto de pruebas ya terminadas y no hace nada
    Trabajo *r = NULL;
    for (int i = 0; i < MAXT; i++) if (T[i].usado && T[i].est == RESTO && !T[i].matando && T[i].tipo == PESADO && T[i].mem >= 200 && T[i].ocioso_desde && ahora - T[i].ocioso_desde > 30000 && (!r || T[i].mem > r->mem)) r = &T[i];
    if (r) { snprintf(por, sizeof por, L("Ocupaban %s sin hacer nada y solo quedaban %s libres.", "They were using %s while idle and only %s were free."), megas(a, sizeof a, r->mem), megas(b, sizeof b, disp)); mata(r, por, false); return; }
  }
  int corriendo = 0; Trabajo *nuevo = NULL, *viejo = NULL;
  for (int i = 0; i < MAXT; i++) {
    Trabajo *t = &T[i];
    if (!t->usado || t->est != CORRE || t->matando || !pesa(t) || t->mem < 100) continue;
    corriendo++;
    if (!nuevo || t->inicio > nuevo->inicio) nuevo = t;
    if (!viejo || t->inicio < viejo->inicio) viejo = t;
  }
  static int64_t ahogo;                  // una sola prueba que no cabe en el cupo: no terminará nunca
  if (psi_trab <= 3000) ahogo = 0; else if (!ahogo) ahogo = ahora;
  if (ahogo && corriendo == 1 && nuevo->mem > 1500 && ahora - ahogo > 12000) {
    snprintf(por, sizeof por, L("necesita más memoria de la que hay para pruebas (usaba %s y el tope es %s).", "it needs more memory than tests are allowed (it was using %s and the cap is %s)."), megas(a, sizeof a, nuevo->mem), megas(b, sizeof b, tope_base));
    ahogo = 0; mata(nuevo, por, false); return;
  }
  if (nivel == 2 && corriendo >= 2) {    // 2.º pausar la última que llegó
    char n[200]; nombre_corto(viejo, n, sizeof n);
    snprintf(por, sizeof por, L("solo quedan %s libres y %s llegó antes.", "only %s are free and %s came first."), megas(a, sizeof a, disp), n);
    pausa(nuevo, por, false); return;
  }
  if (nivel == 3) {                      // 3.º parar: la más reciente de las que más gastan
    // De un contenedor recién llegado aún no se sabe el nombre. Se pregunta ahora y, mientras Docker no conteste, no se para: puede ser de los protegidos.
    for (int i = 0, n = 0; i < MAXC && n < 2; i++) if (K[i].usado && !K[i].sabido && K[i].mem >= 600 && (!K[i].pregunta || ahora - K[i].pregunta > 3000)) { cont_nombre(&K[i], 600); n++; }
    long mayor = 0; Trabajo *v = NULL; Cont *kv = NULL; int64_t cuando = -1;
    for (int i = 0; i < MAXT; i++) if (T[i].usado && !T[i].matando && T[i].est >= CORRE && T[i].mem > mayor) mayor = T[i].mem;
    for (int i = 0; i < MAXC; i++) if (cont_libre(&K[i]) && K[i].mem > mayor) mayor = K[i].mem;
    if (mayor >= 200) {
      for (int i = 0; i < MAXT; i++) { Trabajo *t = &T[i]; if (t->usado && !t->matando && t->est >= CORRE && t->mem * 10 >= mayor * 4 && t->inicio > cuando) { cuando = t->inicio; v = t; kv = NULL; } }
      for (int i = 0; i < MAXC; i++) { Cont *k = &K[i]; if (cont_libre(k) && k->mem >= 600 && k->mem * 10 >= mayor * 4 && k->desde > cuando) { cuando = k->desde; kv = k; v = NULL; } }
    }
    if (v) {
      snprintf(por, sizeof por, L("solo quedaban %s libres y este comando usaba %s tras %s en marcha.", "only %s were free and this command was using %s after %s running."), megas(a, sizeof a, disp), megas(b, sizeof b, v->mem), dura(c, sizeof c, (long)((ahora - v->inicio) / 1000)));
      mata(v, por, false); return;
    }
    if (kv) { snprintf(por, sizeof por, L("Usaba %s y solo quedaban %s libres.", "It was using %s and only %s were free."), megas(a, sizeof a, kv->mem), megas(b, sizeof b, disp)); mata_cont(kv, por); return; }
    if (ahora - nivel_desde > 2500 && barre_sueltos()) return;
  }
  // Reanudar o rendirse con las pausadas.
  Trabajo *p = NULL;
  for (int i = 0; i < MAXT; i++) if (T[i].usado && T[i].est == PAUSA && !T[i].matando && !T[i].pausa_manual && (!p || T[i].inicio < p->inicio)) p = &T[i];
  if (!p) return;
  if (ahora - p->pausa_desde > (int64_t)C.pausa_max * 1000) { snprintf(por, sizeof por, L("llevaba %s en pausa y no se ha liberado memoria suficiente.", "it had been paused for %s and not enough memory was freed."), dura(a, sizeof a, (long)((ahora - p->pausa_desde) / 1000))); mata(p, por, false); return; }
  bool calma = nivel == 0 && ahora - nivel_desde > 3000 && disp - C.pausa > pendiente(p);
  bool solo = !corriendo && nivel <= 1 && disp > C.pausa + 200;
  if (calma || solo) sigue(p);
}

// ---------- ciclo ----------
static void quita(Trabajo *t) {
  if (t->fd >= 0) close(t->fd);
  char d[RUTA + 64]; if (t->id[0]) { dir_de(t, d, sizeof d); rmdir(d); }
  memset(t, 0, sizeof *t); t->fd = -1; cambio = true;
}
static void pon_mb(const char *arch, long mb) {
  char f[RUTA + 64], v[32]; snprintf(f, sizeof f, "%s/trabajos/%s", cg, arch); snprintf(v, sizeof v, "%ld", mb << 20); pon(f, v);
}
// Techo de todas las pruebas juntas, que hace cumplir el kernel. Se mueve con la memoria libre: por muy deprisa que
// crezca una prueba entre dos mediciones, no puede comerse los últimos 600 MB de la máquina.
static void techo(long sh_vivos) {
  static long p_max, p_high; char d[RUTA + 32]; long s = 0, sw = 0;
  snprintf(d, sizeof d, "%s/trabajos", cg);
  long uso = mem_cgroup(d, &s, &sw); if (uso < 0) return;
  uso -= sw;
  long extra = s > sh_vivos ? s - sh_vivos : 0;    // archivos que una prueba ya acabada dejó en /tmp (RAM): no gastan cupo
  if (extra > 4096) extra = 4096;
  long max = tope_base + extra, high = max - tope_base / 12, vivo = uso + (disp > 664 ? disp - 600 : 64);
  if (vivo < max) max = vivo;
  if (labs(max - p_max) > 64) { pon_mb("memory.max", max); p_max = max; }
  if (labs(high - p_high) > 64) { pon_mb("memory.high", high); p_high = high; }
}
static void mide(void) {
  long sh = 0;
  for (int i = 0; i < MAXT; i++) {
    Trabajo *t = &T[i];
    if (!t->usado || t->est < CORRE) continue;
    char d[RUTA + 64], f[RUTA + 96], b[1024]; dir_de(t, d, sizeof d);
    long m = mem_cgroup(d, &t->shm, NULL);
    if (m >= 0) {
      t->mem = m; sh += t->shm;
      if (m > t->pico + t->pico / 20 + 10) { t->pico = m; t->pico_en = ahora; }
      snprintf(f, sizeof f, "%s/cpu.stat", d);
      if (lee(f, b, sizeof b) > 0) {
        uint64_t u = (uint64_t)strtoull(b + (strncmp(b, "usage_usec ", 11) ? 0 : 11), NULL, 10);
        if (t->cpu_en && ahora > t->cpu_en) t->cpu_pct = (int)((u - t->cpu) / 10 / (uint64_t)(ahora - t->cpu_en));
        t->cpu = u; t->cpu_en = ahora;
        if (t->cpu_pct >= 3) t->ocioso_desde = 0; else if (!t->ocioso_desde) t->ocioso_desde = ahora;
      }
    }
    if (t->fd < 0 && (m < 0 || !poblado(d))) quita(t);
  }
  if (tope_base) techo(sh);
}
static void calcula_nivel(void) {
  int n = 0;
  if (disp < C.reserva || psi_f10 > 500) n = 1;
  if (disp < C.pausa || (psi_f10 > 1000 && disp < C.reserva * 3 / 2)) n = 2;
  if (disp < C.parada || (disp < C.pausa && psi_f10 > 2000)) n = 3;
  if (n < 2 && psi_trab > 3000) n = 2;          // las pruebas se ahogan dentro de su propio cupo
  if (n != nivel) {
    if (n >= 2 || nivel >= 2) { char x[32]; int v = nivel; nivel = n; nivel_txt(x, sizeof x); char a[40]; evento(L("nivel\t%s\t%s libres, presión %d %%", "nivel\t%s\t%s free, pressure %d%%"), x, megas(a, sizeof a, disp), psi_f10 / 100); nivel = v; }
    nivel = n; nivel_desde = ahora; cambio = true;
  }
}

static void js(FILE *f, const char *k, const char *v, bool coma) {
  fprintf(f, "\"%s\":\"", k);
  for (; *v; v++) { unsigned char c = (unsigned char)*v; if (c == '"' || c == '\\') fprintf(f, "\\%c", c); else if (c < 32) fprintf(f, " "); else fputc(c, f); }
  fprintf(f, "\"%s", coma ? "," : "");
}
static char salida[65536]; static size_t nsalida;
static void pinta_estado(void) {
  FILE *f = fmemopen(salida, sizeof salida - 1, "w"); if (!f) return;
  char x[32]; nivel_txt(x, sizeof x); bool pr = true;
  fprintf(f, "{\"v\":1,\"hora\":%ld,\"total\":%ld,\"disp\":%ld,\"swap_t\":%ld,\"swap_l\":%ld,\"tmp\":%ld,\"nivel\":%d,\"psi\":%d,\"max_pesados\":%d,", (long)time(NULL), total, disp, swap_t, swap_l, tmp_mb, nivel, psi_f10 / 100, C.max_pesados);
  js(f, "nivel_txt", x, true); fprintf(f, "\"trabajos\":[");
  for (int i = 0; i < MAXT; i++) {
    Trabajo *t = &T[i];
    if (!t->usado || t->est == NUEVO || (t->tipo == LIGERO && t->est != COLA && t->mem < 100 && t->est != RESTO && ahora - t->inicio < 5000)) continue;
    if (ftell(f) > (long)sizeof salida - 6000) break;
    fprintf(f, "%s{", pr ? "" : ","); pr = false;
    js(f, "id", t->id, true); js(f, "cli", t->cli, true); js(f, "ses", t->ses, true); js(f, "proy", t->proy, true); js(f, "clase", t->clase, true); js(f, "orden", t->orden, true); js(f, "est", t->matando ? "parando" : EST[t->est], true);
    const Aprendido *a = aprendido(t, false);
    fprintf(f, "\"tipo\":%d,\"mem\":%ld,\"pico\":%ld,\"cpu\":%d,\"seg\":%ld,\"suele\":%d,\"pid_cli\":%d}", t->tipo, t->mem, t->pico, t->cpu_pct, (long)((ahora - (t->est == COLA ? t->llega : t->est == PAUSA ? t->pausa_desde : t->inicio)) / 1000), a ? a->dur : 0, t->pid_cli);
  }
  fprintf(f, "],\"contenedores\":["); pr = true;
  for (int i = 0; i < MAXC; i++) if (K[i].usado && ftell(f) < (long)sizeof salida - 1000) { fprintf(f, "%s{", pr ? "" : ","); pr = false; js(f, "nombre", K[i].nombre, true); js(f, "proy", K[i].proy, true); fprintf(f, "\"mem\":%ld,\"limite\":%ld}", K[i].mem, K[i].limite); }
  fprintf(f, "]}\n"); nsalida = (size_t)ftell(f); fclose(f);
}
static void publica(void) {
  char f[RUTA + 32], g[RUTA + 32]; snprintf(f, sizeof f, "%s/estado.json", run); snprintf(g, sizeof g, "%s/estado.n", run);
  int fd = open(g, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600); if (fd < 0) return;
  ssize_t w = write(fd, salida, nsalida); close(fd); if (w == (ssize_t)nsalida) rename(g, f);
}

static Trabajo *hueco(void) { for (int i = 0; i < MAXT; i++) if (!T[i].usado) { memset(&T[i], 0, sizeof T[i]); T[i].fd = -1; T[i].usado = true; return &T[i]; } return NULL; }

static void proyecto(const char *cwd, char *b, size_t n) {    // carpeta con .git más cercana, o la propia
  char p[PATH_MAX], g[PATH_MAX + 8]; copia(p, sizeof p, cwd);
  for (int i = 0; i < 12 && strlen(p) > 1; i++) {
    snprintf(g, sizeof g, "%s/.git", p); if (!access(g, F_OK)) { copia(b, n, strrchr(p, '/') + 1); return; }
    char *s = strrchr(p, '/'); if (!s || s == p) break; *s = 0;
  }
  const char *s = strrchr(cwd, '/'); copia(b, n, s && s[1] ? s + 1 : cwd);
}
static void saluda(Trabajo *t, char *l) {
  enum { N = 14 }; char *c[N]; int n = 0;
  for (char *p = l; n < N; ) { c[n++] = p; char *s = n < N ? strchr(p, '\t') : NULL; if (!s) break; *s = 0; p = s + 1; }
  if (n < N || strchr(c[1], '/')) return;
  if (*c[12]) for (int i = 0; i < MAXT; i++) if (T[i].usado && !strcmp(T[i].id, c[12])) T[i].anidado = true;
  copia(t->id, sizeof t->id, c[1]); t->pid = atoi(c[2]); copia(t->cli, sizeof t->cli, c[3]); t->pid_cli = atoi(c[4]); copia(t->ses, sizeof t->ses, c[5]);
  proyecto(c[6], t->proy, sizeof t->proy); copia(t->clase, sizeof t->clase, c[7]); copia(t->firma, sizeof t->firma, c[8]);
  t->tipo = atoi(c[9]); t->mb = atoi(c[10]); t->espera_max = atoi(c[11]); copia(t->orden, sizeof t->orden, c[13]);
  t->llega = ahora; t->salida = -1;
  for (int i = 0; i < C.nreglas; i++) if (strstr(t->orden, C.regla[i].txt)) { t->tipo = C.regla[i].tipo; t->mb = C.regla[i].mb; }
  const Aprendido *a = aprendido(t, false);
  if (a && a->n >= 2) {                          // la experiencia manda sobre la tabla
    int menor = a->p1 < a->p2 ? a->p1 : a->p2, mayor = a->p1 > a->p2 ? a->p1 : a->p2;
    if (t->tipo == LIGERO && menor >= 1000 && a->dur >= 8) t->tipo = PESADO;
    else if (t->tipo == PESADO && mayor < 350) t->tipo = LIGERO;
  }
  char k[24]; snprintf(k, sizeof k, "pid:%d", t->pid_cli);
  for (int i = 0; i < MAXV; i++) if (V[i].clave[0] && ((t->ses[0] && !strcmp(V[i].clave, t->ses)) || !strcmp(V[i].clave, k))) { manda(t, "AVISO\t%s", V[i].txt); V[i].clave[0] = 0; }
  if (t->tipo != LIGERO) { lee_maquina(); calcula_nivel(); }   // decidir con datos frescos
  if (t->tipo == PESADO || (t->tipo == SERVIDOR && (esperado(t) >= 3000 || nivel >= 2))) { t->est = COLA; reparte(); if (t->est == COLA) manda(t, "ESPERA\t"); }
  else arranca(t);
}
static Trabajo *busca(const char *id) { for (int i = 0; i < MAXT; i++) if (T[i].usado && T[i].est >= CORRE && !strcmp(T[i].id, id)) return &T[i]; return NULL; }
static void linea(Trabajo *t, char *l) {
  if (!strncmp(l, "HOLA\t", 5) && t->est == NUEVO && !t->id[0]) { saluda(t, l); return; }
  if (!strcmp(l, "EMPIEZA")) { t->inicio = t->pico_en = ahora; return; }
  if (!strncmp(l, "FIN\t", 4)) { t->salida = atoi(l + 4); return; }
  if (!strncmp(l, "TOPE\t", 5)) {                 // la cortó el kernel, no el guardián
    char n[200], por[160]; nombre_corto(t, n, sizeof n); snprintf(por, sizeof por, L("llegó a su tope de memoria tras %.40s.", "it hit its memory cap after %.40s."), l + 5);
    evento("para\t%s\t%s", n, por); avisa_prueba(t, L("visto cortarse una prueba", "saw a test get cut off"), por, YA_LO_SABE); return;
  }
  if (!strcmp(l, "IDIOMA")) { lee_idioma(); cambio = true; shutdown(t->fd, SHUT_WR); return; }    // lo acaban de cambiar en el panel
  if (!strcmp(l, "ESTADO")) { pinta_estado(); ssize_t w = send(t->fd, salida, nsalida, MSG_NOSIGNAL | MSG_DONTWAIT); (void)w; shutdown(t->fd, SHUT_WR); return; }
  char *a = strchr(l, ' '); if (!a) return; *a++ = 0;
  Trabajo *o = busca(a); const char *r = L("no encuentro ese trabajo", "I can't find that job");
  if (o && !strcmp(l, "PARA")) { mata(o, L("lo has pedido tú desde el panel de Blazt.", "the computer's owner asked for it from the panel."), true); r = L("parado", "stopped"); }
  else if (o && !strcmp(l, "PAUSAR") && o->est == CORRE) { pausa(o, L("lo ha pedido el dueño del ordenador desde el panel.", "the computer's owner asked for it from the panel."), true); r = L("en pausa", "paused"); }
  else if (o && !strcmp(l, "SEGUIR") && o->est == PAUSA) { sigue(o); r = L("reanudado", "resumed"); }
  dprintf(t->fd, "%s\n", r); shutdown(t->fd, SHUT_WR);
}
static void recibe(Trabajo *t) {
  ssize_t r = recv(t->fd, t->buf + t->nb, sizeof t->buf - 1 - t->nb, MSG_DONTWAIT);
  if (r < 0 && (errno == EAGAIN || errno == EINTR)) return;
  if (r <= 0) {                                   // el envoltorio ha terminado (o lo han cortado)
    close(t->fd); t->fd = -1; cambio = true;
    if (t->est < CORRE) { quita(t); return; }
    aprende(t); t->fin = ahora;
    if (t->est == PAUSA) congela(t, false);
    t->est = RESTO; mide(); return;                // mide() lo borra si ya no queda nada dentro
  }
  t->nb += (size_t)r;
  for (char *nl; t->usado && t->fd >= 0 && (nl = memchr(t->buf, '\n', t->nb));) {
    *nl = 0; char l[sizeof t->buf]; copia(l, sizeof l, t->buf);
    size_t u = (size_t)(nl - t->buf) + 1; t->nb -= u; memmove(t->buf, nl + 1, t->nb);
    linea(t, l);
  }
  if (t->nb >= sizeof t->buf - 1) t->nb = 0;
}
// Tras reiniciarse, el guardián recupera los trabajos que ya estaban en marcha.
static void adopta(void) {
  char d[RUTA + 32]; snprintf(d, sizeof d, "%s/trabajos", cg);
  DIR *x = opendir(d); if (!x) return;
  for (struct dirent *e; (e = readdir(x));) {
    if (strncmp(e->d_name, "t-", 2)) continue;
    char s[RUTA + 320]; snprintf(s, sizeof s, "%s/%s", d, e->d_name);
    if (!poblado(s)) { rmdir(s); continue; }
    Trabajo *t = hueco(); if (!t) break;
    copia(t->id, sizeof t->id, e->d_name + 2); copia(t->proy, sizeof t->proy, "?"); copia(t->orden, sizeof t->orden, L("(en marcha desde antes de reiniciar el guardián)", "(running since before the guardian restarted)")); copia(t->firma, sizeof t->firma, "orden"); copia(t->clase, sizeof t->clase, "orden");
    t->est = RESTO; t->tipo = SERVIDOR; t->llega = t->inicio = t->pico_en = ahora; congela(t, false);
  }
  closedir(x);
}

static void barre_vacios(void) {                  // grupos de chats y servidores MCP que ya no tienen a nadie dentro
  static int64_t sig; if (ahora < sig) return;
  sig = ahora + 60000;
  char d[RUTA + 32]; snprintf(d, sizeof d, "%s/chats", cg);
  DIR *x = opendir(d); if (!x) return;
  for (struct dirent *e; (e = readdir(x));) if (!strncmp(e->d_name, "aux-", 4) || !strncmp(e->d_name, "c-", 2)) { char s[RUTA + 320]; snprintf(s, sizeof s, "%s/%s", d, e->d_name); rmdir(s); }
  closedir(x);
}

static void systemd(const char *s) {              // sd_notify sin biblioteca
  const char *p = getenv("NOTIFY_SOCKET"); if (!p) return;
  static int fd = -1; static struct sockaddr_un a = {.sun_family = AF_UNIX};
  if (fd < 0) { fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0); copia(a.sun_path, sizeof a.sun_path, p); if (a.sun_path[0] == '@') a.sun_path[0] = 0; }
  sendto(fd, s, strlen(s), MSG_NOSIGNAL, (struct sockaddr *)&a, (socklen_t)(offsetof(struct sockaddr_un, sun_path) + strlen(p)));
}

static int ancla(void) {
  char b[RUTA], f[RUTA + 64], v[64];
  if (lee("/proc/self/cgroup", b, sizeof b) <= 0) return 1;
  char *p = strstr(b, "0::"); if (!p) return 1;
  p += 3; p[strcspn(p, "\n")] = 0;
  snprintf(cg, sizeof cg, "/sys/fs/cgroup%.480s", p);
  char *z = strrchr(cg, '/');
  if (z && !strcmp(z, "/ancla")) *z = 0;
  else { snprintf(f, sizeof f, "%s/ancla", cg); mkdir(f, 0755); snprintf(f, sizeof f, "%s/ancla/cgroup.procs", cg); if (!pon(f, "0")) { perror("blaztd: ancla"); return 1; } }
  static const char *S[] = {"", "/trabajos", "/chats"};
  for (int i = 0; i < 3; i++) {
    if (*S[i]) { snprintf(f, sizeof f, "%s%s", cg, S[i]); mkdir(f, 0755); }
    snprintf(f, sizeof f, "%s%s/cgroup.subtree_control", cg, S[i]);
    if (!pon(f, "+memory +pids") ) { perror("blaztd: controladores"); return 1; }
    pon(f, "+cpu");
  }
  lee_maquina(); tope_base = total * C.tope_pct / 100;
  struct { const char *k; long n; } L[] = {{"memory.max", tope_base << 20}, {"memory.high", (tope_base - tope_base / 12) << 20}, {"memory.swap.max", 1536L << 20}, {"cpu.weight", 25}};
  for (size_t i = 0; i < sizeof L / sizeof *L; i++) { snprintf(f, sizeof f, "%s/trabajos/%s", cg, L[i].k); snprintf(v, sizeof v, "%ld", L[i].n); if (!pon(f, v)) fprintf(stderr, L("blaztd: no puedo poner %s: %s\n", "blaztd: cannot set %s: %s\n"), L[i].k, strerror(errno)); }
  snprintf(f, sizeof f, "%s/cgroup", run);
  int fd = open(f, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
  if (fd < 0) { perror(f); return 1; }
  dprintf(fd, "%s\n", cg); close(fd);
  systemd(L("READY=1\nSTATUS=Sostiene los cgroups de chats y pruebas", "READY=1\nSTATUS=Holds the cgroups of chats and tests"));
  for (;;) pause();
}

static volatile sig_atomic_t fuera;
static void al_salir(int s) { (void)s; fuera = 1; }

int main(int argc, char **argv) {
  dir_run(run, sizeof run); dir_estado(estado, sizeof estado); copia(proc, sizeof proc, env_o("BLAZT_PROC", "/proc")); simulado = strcmp(proc, "/proc") != 0 || getenv("BLAZT_SOLO_PROPIO");
  mkdir(run, 0700);
  char f[RUTA + 32];
  for (char *p = estado + 1; (p = strchr(p, '/')); p++) { *p = 0; mkdir(estado, 0755); *p = '/'; }
  mkdir(estado, 0700);
  conf_lee(); lee_idioma();
  if (argc > 1 && !strcmp(argv[1], "--ancla")) return ancla();

  const char *v = getenv("BLAZT_CG");
  if (v && *v) copia(cg, sizeof cg, v);
  else for (int i = 0; i < 50 && !cg[0]; i++) { snprintf(f, sizeof f, "%s/cgroup", run); if (lee(f, cg, sizeof cg) > 0) cg[strcspn(cg, "\n")] = 0; else usleep(100000); }
  if (!cg[0]) { fprintf(stderr, L("blaztd: no está preparado el cgroup (¿servicio blazt parado?)\n", "blaztd: the cgroup is not ready (is the blazt service stopped?)\n")); return 1; }

  struct sockaddr_un a = {.sun_family = AF_UNIX};
  snprintf(a.sun_path, sizeof a.sun_path, "%.90s/sock", run); unlink(a.sun_path);
  srv = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
  if (srv < 0 || bind(srv, (struct sockaddr *)&a, sizeof a) || chmod(a.sun_path, 0600) || listen(srv, 64)) { perror("blaztd: socket"); return 1; }

  signal(SIGPIPE, SIG_IGN); signal(SIGCHLD, SIG_IGN);
  struct sigaction sa = {.sa_handler = al_salir}; sigaction(SIGTERM, &sa, NULL); sigaction(SIGINT, &sa, NULL);
  for (int i = 0; i < MAXT; i++) T[i].fd = -1;
  apr_lee();
  if (mlockall(MCL_CURRENT | MCL_FUTURE)) fprintf(stderr, L("blaztd: aviso, no puedo fijarme en RAM: %s\n", "blaztd: warning, cannot lock myself in RAM: %s\n"), strerror(errno));
  ahora = ahora_ms(); lee_maquina(); tope_base = strcmp(proc, "/proc") ? 0 : total * C.tope_pct / 100;
  adopta(); mira_contenedores(true);
  systemd("READY=1"); evento(L("inicio\tguardián en marcha\t%ld MB de RAM, reserva %ld", "inicio\tguardian running\t%ld MB of RAM, reserve %ld"), total, C.reserva);

  int64_t sig_cont = 0, sig_reg = 0, sig_pub = 0;
  while (!fuera) {
    struct pollfd p[MAXT + 1]; int idx[MAXT + 1], n = 0;
    p[n++] = (struct pollfd){.fd = srv, .events = POLLIN};
    bool vivos = false;
    for (int i = 0; i < MAXT; i++) if (T[i].usado) { vivos |= T[i].est >= COLA; if (T[i].fd >= 0) { idx[n] = i; p[n++] = (struct pollfd){.fd = T[i].fd, .events = POLLIN}; } }
    ahora = ahora_ms();
    int espera = (int)(sig_tick > ahora ? sig_tick - ahora : 0);
    poll(p, (nfds_t)n, espera);
    ahora = ahora_ms();
    if (p[0].revents & POLLIN) for (;;) {
      int c = accept4(srv, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK); if (c < 0) break;
      struct ucred u; socklen_t ul = sizeof u; Trabajo *t;
      if (getsockopt(c, SOL_SOCKET, SO_PEERCRED, &u, &ul) || u.uid != getuid() || !(t = hueco())) { close(c); continue; }
      t->fd = c; t->est = NUEVO; t->llega = ahora; recibe(t);
    }
    for (int k = 1; k < n; k++) if (p[k].revents && T[idx[k]].fd == p[k].fd) recibe(&T[idx[k]]);
    if (ahora < sig_tick) { if (cambio && ahora >= sig_pub) { reparte(); pinta_estado(); publica(); cambio = false; sig_pub = ahora + 200; } continue; }

    lee_maquina(); mide(); calcula_nivel();
    if (ahora >= sig_cont) { mira_contenedores(false); sig_cont = ahora + (nivel >= 2 ? 1000 : 4000); }
    actua(); reparte(); barre_vacios();
    pinta_estado(); publica(); cambio = false; sig_pub = ahora + 200;
    vuelca_eventos(); apr_guarda(); systemd("WATCHDOG=1");
    if (C.registrar[0] && ahora >= sig_reg && nivel <= 1) {
      lanza(C.registrar, "registrar"); sig_reg = ahora + 30000;
    }
    sig_tick = ahora + (nivel >= 2 ? 250 : nivel == 1 || vivos ? 700 : 2000);
  }
  for (int i = 0; i < MAXT; i++) if (T[i].usado && T[i].est == PAUSA) congela(&T[i], false);   // no dejar nada congelado sin vigilante
  if (tope_base) { pon_mb("memory.max", tope_base); pon_mb("memory.high", tope_base - tope_base / 12); }
  nivel = 0; evento(L("fin\tguardián detenido\t", "fin\tguardian stopped\t")); vuelca_eventos(); A_guardado = -1000000; apr_guarda();
  snprintf(f, sizeof f, "%s/sock", run); unlink(f); snprintf(f, sizeof f, "%s/estado.json", run); unlink(f);
  return 0;
}
