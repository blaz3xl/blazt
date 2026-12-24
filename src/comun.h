// Rutas y utilidades compartidas por blaztd (guardián) y blazt-sh (envoltorio).
// Todo se puede redirigir por entorno para probarlo sin tocar la máquina real.
#ifndef BLAZT_COMUN_H
#define BLAZT_COMUN_H
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#define RUTA 512

static inline const char *env_o(const char *k, const char *d) {
  const char *v = getenv(k);
  return v && *v ? v : d;
}

// Copia acotada que siempre termina en cero.
static inline void copia(char *dst, size_t n, const char *src) {
  if (!n) return;
  size_t l = strlen(src);
  if (l >= n) l = n - 1;
  memcpy(dst, src, l);
  dst[l] = 0;
}

static inline void dir_run(char *b, size_t n) {
  const char *v = getenv("BLAZT_RUN");
  if (v && *v) { copia(b, n, v); return; }
  snprintf(b, n, "/run/user/%u/blazt", (unsigned)getuid());
}

static inline void dir_estado(char *b, size_t n) {
  const char *v = getenv("BLAZT_STATE");
  if (v && *v) { copia(b, n, v); return; }
  snprintf(b, n, "%s/.local/state/blazt", env_o("HOME", "/tmp"));
}

// Lee un archivo pequeño entero; devuelve los bytes leídos o -1.
static inline ssize_t lee(const char *ruta, char *b, size_t n) {
  int fd = open(ruta, O_RDONLY | O_CLOEXEC);
  if (fd < 0) return -1;
  size_t t = 0;
  while (t < n - 1) {
    ssize_t r = read(fd, b + t, n - 1 - t);
    if (r < 0 && errno == EINTR) continue;
    if (r <= 0) break;
    t += (size_t)r;
  }
  close(fd);
  b[t] = 0;
  return (ssize_t)t;
}

static inline bool pon(const char *ruta, const char *txt) {
  int fd = open(ruta, O_WRONLY | O_CLOEXEC);
  if (fd < 0) return false;
  ssize_t r = write(fd, txt, strlen(txt));
  int e = errno;
  close(fd);
  errno = e;
  return r == (ssize_t)strlen(txt);
}

static inline int64_t ahora_ms(void) {
  struct timespec t;
  clock_gettime(CLOCK_BOOTTIME, &t);
  return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

// Idioma de lo que lee una persona: el elegido («es» o «en» en ESTADO/idioma) o, si no, el del sistema. Se mira la primera vez que hace falta.
static int idioma;                           // 0 sin mirar, 1 español, 2 inglés
static inline void lee_idioma(void) {
  char d[RUTA], f[RUTA + 16], b[8];
  dir_estado(d, sizeof d); snprintf(f, sizeof f, "%s/idioma", d);
  const char *v = lee(f, b, sizeof b) > 0 ? b : env_o("LC_ALL", env_o("LC_MESSAGES", env_o("LANG", "es")));
  idioma = strncmp(v, "es", 2) ? 2 : 1;
}
static inline bool ingles(void) { if (!idioma) lee_idioma(); return idioma == 2; }
#define L(es, en) (ingles() ? (en) : (es))   // el mismo texto en los dos, uno al lado del otro

// Duración legible: «45 s», «3 min 12 s», «1 h 5 min».
static inline const char *dura(char *b, size_t n, long s) {
  if (s < 0) s = 0;
  if (s < 60) snprintf(b, n, "%ld s", s);
  else if (s < 600) snprintf(b, n, "%ld min %ld s", s / 60, s % 60);
  else if (s < 3600) snprintf(b, n, "%ld min", s / 60);
  else snprintf(b, n, "%ld h %ld min", s / 3600, (s % 3600) / 60);
  return b;
}

// Memoria legible: «640 MB», «3,7 GB».
static inline const char *megas(char *b, size_t n, long mb) {
  if (mb < 0) mb = 0;
  if (mb < 1000) snprintf(b, n, "%ld MB", mb);
  else { long d = (mb * 10 + 512) / 1024; snprintf(b, n, L("%ld,%ld GB", "%ld.%ld GB"), d / 10, d % 10); }
  return b;
}
#endif
