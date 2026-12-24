#!/bin/bash
# Refuerza el sistema para que el ordenador aguante aunque falte memoria. No descarga nada, vale desde el momento y se puede deshacer entero.
# No reinicia el ordenador ni hace falta reiniciarlo.
#   sistema/fortaleza.sh --ver              enseña lo que haría, sin tocar nada
#   sudo sistema/fortaleza.sh               lo aplica
#   sudo sistema/fortaleza.sh --deshacer    lo quita todo
set -euo pipefail
AQUI=$(dirname "$(dirname "$(readlink -f "$0")")")
R=${RAIZ:-}                                  # carpeta aparte, para las pruebas
LIB=/usr/local/lib/blazt; UNI=/etc/systemd/system; ESTADO=/var/lib/blazt; MAS=var-lib-blazt-swap.swap; TTL=$R/sys/kernel/mm/lru_gen/min_ttl_ms
VER=; [ "${1:-}" = --ver ] && VER=1

I=$(cat "${BLAZT_STATE:-$(getent passwd "${SUDO_USER:-$(id -un)}" | cut -d: -f6)/.local/state/blazt}/idioma" 2>/dev/null || echo "${LC_ALL:-${LC_MESSAGES:-${LANG:-es}}}")
di() { printf '%s\n' "$*"; }
dice() { case $I in es*) di "$1" ;; *) di "$2" ;; esac; }          # en el idioma de blazt o, si no se ha elegido, en el del sistema
N=0; paso() { N=$((N + 1)); dice "$N. $1" "$N. $2"; }
haz() { if [ -n "$VER" ]; then di "      $*"; else "$@"; fi; }
archivo() {                                  # archivo RUTA [modo]: escribe lo que llega por la entrada
  if [ -n "$VER" ]; then dice "      crea $1" "      creates $1"; cat >/dev/null; return; fi
  mkdir -p "$R$(dirname "$1")"; cat >"$R$1.n"; chmod "${2:-644}" "$R$1.n"; mv "$R$1.n" "$R$1"
}

if [ -z "$VER" ] && [ -z "$R" ] && [ "$(id -u)" != 0 ]; then dice "Hace falta ser administrador: sudo $0 ${1:-}" "You have to be an administrator: sudo $0 ${1:-}"; exit 1; fi

if [ "${1:-}" = --deshacer ]; then
  dice "Vacío la memoria de intercambio añadida; puede tardar un par de minutos" "Emptying the added swap; it can take a couple of minutes"
  for u in blazt-rescate.service blazt-zram.service "$MAS"; do systemctl disable --now "$u" 2>/dev/null || true; done       # de una en una: si alguna no existe, las demás se paran igual
  ZRAM=$(cat "$R/run/blazt-zram" 2>/dev/null || true)
  for s in "$ESTADO/swap" $ZRAM; do            # si algo no cabe en la RAM, sigue puesto: no se borra nada y se puede repetir
    if grep -qs "^$s " "$R/proc/swaps" && ! swapoff "$s" 2>/dev/null; then dice "Ahora no cabe en la memoria lo que hay ahí. No he quitado nada más: repítelo cuando haya menos cosas abiertas." "What is in there does not fit in memory right now. I have removed nothing else: repeat it when fewer things are open."; exit 1; fi
  done
  if [ -n "$ZRAM" ]; then zramctl -r "$ZRAM" || true; rm -f "$R/run/blazt-zram"; fi
  rm -f "$R$UNI/blazt-rescate.service" "$R$UNI/blazt-zram.service" "$R$UNI/$MAS" "$R$UNI/chrome-remote-desktop@.service.d/50-blazt.conf" "$R/etc/tmpfiles.d/blazt.conf" "$R/etc/sysctl.d/80-blazt.conf"
  rmdir "$R$UNI/chrome-remote-desktop@.service.d" 2>/dev/null || true
  rm -f "$R$ESTADO/swap" "$R$ESTADO/swap.n"
  if [ -e "$R$ESTADO/sysctl.antes" ]; then sysctl -q -p "$R$ESTADO/sysctl.antes" || true; rm -f "$R$ESTADO/sysctl.antes"; fi
  if [ -w "$TTL" ]; then T=$(cat "$R$ESTADO/min_ttl.antes" 2>/dev/null || echo 0); echo "$T" >"$TTL"; fi
  rm -f "$R$ESTADO/min_ttl.antes" "$R$ESTADO/rescate.log"; rm -rf "$R$LIB"; rmdir "$R$ESTADO" 2>/dev/null || true
  systemctl daemon-reload
  dice "Quitado." "Removed."; exit 0
fi

# Los tamaños salen de la memoria que hay: comprimida, 2/5; en el disco, la mitad, entre 4 y 16 GB y solo si después quedan 10 GB libres.
RAM=$(awk '/^MemTotal:/ { print int($2 / 1024) }' "$R/proc/meminfo" 2>/dev/null || awk '/^MemTotal:/ { print int($2 / 1024) }' /proc/meminfo)
ZRAM=$(((RAM * 2 / 5 + 512) / 1024)); [ "$ZRAM" -ge 1 ] || ZRAM=1
SWAP=$(((RAM / 2 + 512) / 1024)); [ "$SWAP" -ge 4 ] || SWAP=4; [ "$SWAP" -le 16 ] || SWAP=16
read -r HUECO TIPO < <(df -BG --output=avail,fstype /var/lib | tail -n 1); DISCO=
if [ -e "$R$ESTADO/swap" ]; then DISCO=1; else case $TIPO in ext4 | xfs) [ "${HUECO%G}" -lt $((SWAP + 10)) ] || DISCO=1 ;; esac; fi     # en los demás, un archivo de intercambio pide más cuidados
CRD=; for f in "$R"/{usr/lib,lib,etc}/systemd/system/chrome-remote-desktop@.service; do [ ! -e "$f" ] || CRD=1; done

[ -x "$AQUI/build/blazt-rescate" ] || { dice "Falta $AQUI/build/blazt-rescate: ejecuta antes «make»" "$AQUI/build/blazt-rescate is missing: run “make” first"; exit 1; }

if [ -n "$CRD" ]; then
paso "Si Chrome Remote Desktop se cae, vuelve a arrancar solo (de serie no lo hace)" "If Chrome Remote Desktop goes down, it starts again by itself (by default it does not)"
archivo "$UNI/chrome-remote-desktop@.service.d/50-blazt.conf" <<'E'
# blazt: si muere, vuelve a los 20 segundos.
[Unit]
StartLimitIntervalSec=0
[Service]
Restart=on-failure
RestartSec=20
E
fi

paso "Vigilante de último recurso: si el ordenador se ahoga, cierra lo que más memoria gasta, y protege Chrome Remote Desktop si lo hay. Nunca reinicia" "Last-resort watchman: if the computer is choking, it closes what uses the most memory, and it protects Chrome Remote Desktop if there is one. It never restarts"
if [ -n "$VER" ]; then dice "      copia blazt-rescate en $LIB" "      copies blazt-rescate to $LIB"; else mkdir -p "$R$LIB" "$R$ESTADO"; install -m 755 "$AQUI/build/blazt-rescate" "$R$LIB/blazt-rescate"; fi
archivo "$UNI/blazt-rescate.service" <<E
[Unit]
Description=blazt: último recurso si el ordenador se queda sin memoria
StartLimitIntervalSec=0
[Service]
ExecStart=$LIB/blazt-rescate
Restart=always
RestartSec=5
StateDirectory=blazt
OOMScoreAdjust=-1000
CPUSchedulingPolicy=rr
CPUSchedulingPriority=1
LimitMEMLOCK=infinity
[Install]
WantedBy=multi-user.target
E

paso "El kernel cierra antes lo que sobra, en vez de dejar el ordenador congelado moviendo memoria al disco" "The kernel closes sooner what is not needed, instead of leaving the computer frozen moving memory to the disk"
if [ -z "$VER" ] && [ -r "$TTL" ] && [ ! -e "$R/etc/tmpfiles.d/blazt.conf" ]; then cat "$TTL" >"$R$ESTADO/min_ttl.antes"; fi
archivo /etc/tmpfiles.d/blazt.conf <<'E'
# blazt: si no puede mantener en RAM lo usado en el último segundo, cierra el proceso que más gasta.
w /sys/kernel/mm/lru_gen/min_ttl_ms - - - - 1000
E

paso "Memoria de intercambio comprimida en RAM ($ZRAM GB), que se usa antes que la del disco, mucho más lenta" "Compressed swap in RAM ($ZRAM GB), used before the one on disk, which is much slower"
archivo "$LIB/zram" 755 <<E
#!/bin/sh
set -e
case \$1 in
  pon) swapon --show=NAME --noheadings | grep -q zram && exit 0
       modprobe zram; udevadm settle
       d=\$(zramctl --find --size ${ZRAM}G --algorithm zstd); mkswap -q "\$d"; swapon -p 100 "\$d"; echo "\$d" >/run/blazt-zram ;;
  quita) [ -e /run/blazt-zram ] || exit 0
       d=\$(cat /run/blazt-zram); swapoff "\$d"; zramctl -r "\$d"; rm /run/blazt-zram ;;
esac
E
archivo "$UNI/blazt-zram.service" <<E
[Unit]
Description=blazt: memoria de intercambio comprimida en RAM
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$LIB/zram pon
ExecStop=$LIB/zram quita
TimeoutStopSec=20
[Install]
WantedBy=multi-user.target
E

if [ -n "$DISCO" ]; then
paso "Otros $SWAP GB de intercambio en el disco para lo que nadie está usando, como los archivos viejos de /tmp si va en memoria" "Another $SWAP GB of swap on disk for what nobody is using, such as old files in /tmp when it lives in memory"
if [ -n "$VER" ]; then dice "      crea $ESTADO/swap" "      creates $ESTADO/swap"; elif [ ! -e "$R$ESTADO/swap" ]; then
  (umask 077; fallocate -l "${SWAP}G" "$R$ESTADO/swap.n"); mkswap -q "$R$ESTADO/swap.n"; mv "$R$ESTADO/swap.n" "$R$ESTADO/swap"
fi
archivo "$UNI/$MAS" <<E
[Unit]
Description=blazt: más memoria de intercambio, en el disco
[Swap]
What=$ESTADO/swap
[Install]
WantedBy=swap.target
E
else
paso "Sin más intercambio en el disco: harían falta $((SWAP + 10)) GB libres en ext4 o xfs, y hay ${HUECO%G} en $TIPO" "No more swap on disk: it would need $((SWAP + 10)) GB free on ext4 or xfs, and there are ${HUECO%G} on $TIPO"
fi

paso "Ajustes del kernel que van con lo anterior" "Kernel settings that go with the above"
if [ -z "$VER" ] && [ ! -e "$R$ESTADO/sysctl.antes" ]; then sysctl vm.swappiness vm.page-cluster vm.watermark_scale_factor >"$R$ESTADO/sysctl.antes"; fi
archivo /etc/sysctl.d/80-blazt.conf <<'E'
# blazt
vm.swappiness = 100
vm.page-cluster = 0
vm.watermark_scale_factor = 100
E

dice "Lo activa" "Turns it on"
haz systemctl daemon-reload
haz systemctl enable --now blazt-zram.service ${DISCO:+"$MAS"} blazt-rescate.service
haz sysctl -q -p "$R/etc/sysctl.d/80-blazt.conf"
haz systemd-tmpfiles --create "$R/etc/tmpfiles.d/blazt.conf"
if [ -n "$VER" ]; then dice "No he tocado nada. Para aplicarlo: sudo $0" "I have touched nothing. To apply it: sudo $0"; else dice "Hecho, y ya está funcionando. No se ha cerrado nada de lo que tienes abierto y no hay que reiniciar." "Done, and already working. Nothing you have open was closed and there is no need to restart."; fi
