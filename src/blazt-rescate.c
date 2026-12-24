// blazt-rescate: último recurso, para cuando todo lo demás no ha bastado. Lo instala sistema/fortaleza.sh y corre como root.
// Un solo proceso estático, fijado en RAM y con prioridad de tiempo real: sigue respondiendo aunque el ordenador esté ahogado.
//   · protege el escritorio remoto: el kernel no lo mata ni lo manda al disco
//   · tras 30 s ahogado pide al kernel que cierre lo que más memoria gasta (las pruebas van las primeras), y repite cada 20 s
//   · nunca reinicia el ordenador: uno encendido y lento es mejor que uno que no vuelve a arrancar
#include "comun.h"
#include <dirent.h>
#include <spawn.h>
#include <sys/mman.h>

#define CRD "/opt/google/chrome-remote-desktop/chrome-remote-desktop-host"
extern char **environ;
static const char *proc, *seco;                    // seco: solo apunta lo que haría (para probarlo sin ser root)
static int prisa = 1, diario = -1, tecla_fd = -1;
static long total, disp; static int psi;           // MB, MB y centésimas de %

static void apunta(const char *fmt, ...) {
  char b[512]; time_t t = time(NULL); struct tm tm; localtime_r(&t, &tm);
  size_t n = strftime(b, sizeof b, "%Y-%m-%d %H:%M:%S\t", &tm);
  va_list a; va_start(a, fmt); int r = vsnprintf(b + n, sizeof b - n - 1, fmt, a); va_end(a);
  n += (size_t)r < sizeof b - n - 1 ? (size_t)r : sizeof b - n - 2; b[n++] = '\n';
  ssize_t w = write(diario >= 0 ? diario : 2, b, n); if (diario >= 0) w = write(2, b, n); (void)w;
}
static void tecla(char c) { if (!seco && tecla_fd >= 0) { ssize_t w = write(tecla_fd, &c, 1); (void)w; } }

static bool mira(void) {
  char f[RUTA], b[4096]; const char *p;
  snprintf(f, sizeof f, "%s/meminfo", proc); if (lee(f, b, sizeof b) <= 0) return false;
  total = (p = strstr(b, "MemTotal:")) ? atol(p + 9) / 1024 : 0; disp = (p = strstr(b, "MemAvailable:")) ? atol(p + 13) / 1024 : total;
  snprintf(f, sizeof f, "%s/pressure/memory", proc); if (lee(f, b, sizeof b) <= 0) return false;
  psi = (p = strstr(b, "full avg10=")) ? (int)(atof(p + 11) * 100) : 0;
  return total > 0;
}

static void reserva(const char *unidad) {           // memoria que el kernel no le quitará nunca
  if (seco) { apunta("reserva\t%s", unidad); return; }
  char *av[] = {"systemctl", "set-property", "--runtime", (char *)unidad, "MemoryMin=1G", NULL}; pid_t p;
  posix_spawn(&p, "/usr/bin/systemctl", NULL, NULL, av, environ);
}
static bool cgroup_de(const char *pid, char *b, size_t n) {
  char f[RUTA]; snprintf(f, sizeof f, "%s/%.12s/cgroup", proc, pid);
  if (lee(f, b, n) <= 0) return false;
  b[strcspn(b, "\n")] = 0; return !strncmp(b, "0::/", 4);
}
static void protege(void) {
  static char hecho[RUTA]; char suyo[RUTA] = "", f[RUTA + 64], b[RUTA];
  for (int vuelta = 0; vuelta < 2; vuelta++) {     // primero el servidor de escritorio remoto; luego, la pantalla de su misma sesión
    DIR *d = opendir(proc); if (!d) return;
    for (struct dirent *e; (e = readdir(d));) {
      if (!isdigit((unsigned char)e->d_name[0])) continue;
      snprintf(f, sizeof f, "%s/%.12s/comm", proc, e->d_name); if (lee(f, b, sizeof b) <= 0) continue;
      if (!vuelta) {
        if (strncmp(b, "chrome-remote-d", 15)) continue;
        snprintf(f, sizeof f, "%s/%.12s/exe", proc, e->d_name); ssize_t r = readlink(f, b, sizeof b - 1); if (r <= 0) continue;
        b[r] = 0; if (strncmp(b, CRD, sizeof CRD - 1) || !cgroup_de(e->d_name, suyo, sizeof suyo)) continue;
      } else if (strncmp(b, "Xorg", 4) && strncmp(b, "Xvfb", 4)) continue;
      else if (!cgroup_de(e->d_name, b, sizeof b) || strcmp(b, suyo)) continue;
      snprintf(f, sizeof f, "%s/%.12s/oom_score_adj", proc, e->d_name); if (lee(f, b, sizeof b) > 0 && atoi(b) > -900) pon(f, "-900");
    }
    closedir(d); if (!suyo[0]) return;
  }
  if (!strcmp(suyo, hecho)) return;
  copia(hecho, sizeof hecho, suyo); apunta(L("protejo el escritorio remoto\t%s", "protecting the remote desktop\t%s"), suyo + 3);
  for (char *p = suyo + 4, *z; p && *p; p = z) {    // la reserva tiene que estar en cada nivel del árbol
    z = strchr(p, '/'); if (z) *z++ = 0;
    reserva(p); if (strstr(p, ".scope") || strstr(p, ".service")) break;
  }
}

int main(void) {
  lee_idioma(); proc = env_o("BLAZT_PROC", "/proc"); seco = getenv("BLAZT_SECO"); prisa = atoi(env_o("BLAZT_PRISA", "1")); if (prisa < 1) prisa = 1;
  diario = open(seco ? seco : "/var/lib/blazt/rescate.log", O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
  if (!seco && (tecla_fd = open("/proc/sysrq-trigger", O_WRONLY | O_CLOEXEC)) < 0) { perror(L("blazt-rescate: necesita ser root", "blazt-rescate: it must be root")); return 1; }
  if (mlockall(MCL_CURRENT | MCL_FUTURE)) perror("blazt-rescate: mlockall");
  signal(SIGCHLD, SIG_IGN);
  int64_t ant = ahora_ms(), tiro = 0, prot = 0; long deuda = 0;      // deuda: ms ahogado, descontando los ratos buenos
  for (;;) {
    usleep(2000000 / (useconds_t)prisa);
    int64_t t = ahora_ms(); long dt = (long)(t - ant) * prisa; ant = t; if (dt > 10000) dt = 10000;    // una suspensión no cuenta
    if (!mira()) continue;
    if (disp * 100 >= total * 6 || psi < 2000) {   // ahogado: menos del 6 % libre y más del 20 % del tiempo esperando memoria
      deuda = deuda > dt ? deuda - dt : 0;
      if (t >= prot) { protege(); prot = t + 15000 / prisa; }
      continue;
    }
    if ((deuda += dt) < 30000) continue;
    deuda = 30000;                                  // si se vuelve a ahogar enseguida, no espera otros 30 s
    if (t - tiro >= 20000 / prisa) { tiro = t; tecla('f'); apunta(L("cierro lo que más gasta\t%ld MB libres y %d %% de presión", "closing what uses the most\t%ld MB free and %d%% pressure"), disp, psi / 100); }
  }
}
