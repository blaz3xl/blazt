# blazt

[In English](README.md)

Una terminal ligera con todos tus chats de Claude Code, Codex y OpenCode en una ventana, y un guardián que evita que sus pruebas te bloqueen el ordenador.

![blazt con dos chats abiertos. A la izquierda, la máquina, la cuota, los chats y las pruebas en marcha; a la derecha, el chat que está a la vista.](docs/blazt.es.png)

- **Todos tus chats juntos.** Ves cuál trabaja, cuál te pregunta algo y cuál ha acabado. Si cierras la ventana no se para nada.
- **Un guardián de memoria.** Las pruebas, compilaciones y navegadores que lanzan tus agentes esperan turno, se pausan cuando falta memoria y se paran antes de que el ordenador se bloquee. Al agente se le explica por qué, para que no lo repita sin más.
- **Tu cuota de Claude a la vista.** Cuánto llevas gastado de las 5 horas y de la semana, y cuánto falta para que se recargue. Si el límite corta tus chats, blazt te pregunta si siguen.
- **Telegram, si quieres.** Solo avisos o la conversación entera, con un hilo por chat.
- **Ligera.** Un panel sobre tmux y un guardián en C que ocupa menos de 3 MB.

## Instalar

**Esta es la edición de Windows 11**, en la rama `windows`. La de Linux está en [`main`](https://github.com/blaz3xl/blazt/tree/main).

No pide permisos de administrador ni compila nada. Lleva sus propias herramientas (tmux, Python y la ventana) en un MSYS2 portátil, unos 400 MB. En PowerShell, con [Git](https://git-scm.com/download/win) instalado:

    curl.exe -LO https://github.com/msys2/msys2-installer/releases/download/2026-12-16/msys2-base-x86_64-20261216.sfx.exe
    .\msys2-base-x86_64-20261216.sfx.exe -y "-o$env:LOCALAPPDATA\blazt"
    & "$env:LOCALAPPDATA\blazt\msys64\usr\bin\bash.exe" -lc "pacman -Sy --needed --noconfirm python && pacman -U --noconfirm https://repo.msys2.org/msys/x86_64/tmux-3.8.a-1-x86_64.pkg.tar.zst"
    git clone -b windows https://github.com/blaz3xl/blazt blazt-windows
    cd blazt-windows
    .\instalar.cmd

La versión de tmux va fijada a propósito: el Control inteligente de aplicaciones bloquea los programas que tienen pocos días.

Después, abre **blazt** desde el escritorio, o escribe `blazt` en una terminal nueva si tienes `%USERPROFILE%\.local\bin` en el PATH.

Todo va a `%LOCALAPPDATA%\blazt`, y la configuración de Claude Code, Codex y OpenCode no se toca. `blazt desinstalar` lo quita. De momento solo está probado en un ordenador, con Windows 11 Home.

El resto de esta página está escrito para Linux. Lo que aquí funciona de otra manera (el guardián, los modos de energía, la temperatura, Docker, `sistema/`, actualizar y probar) está en [WINDOWS.md](WINDOWS.md).

## Uso diario

Escribe `blazt` en una terminal. A la izquierda están la máquina, la cuota, los chats y las pruebas; a la derecha, el chat abierto. Tras un reinicio, los chats que estaban abiertos salen como dormidos y se retoman al pulsarlos.

| Tecla | Qué hace |
|---|---|
| F12 | pasa de la lista al chat y al revés |
| 1-9 | abre ese chat |
| n / h | chat nuevo / conversaciones anteriores |
| d | duerme el chat: lo cierra y libera su memoria; se retoma igual |
| c | le dice que siga: a uno dormido lo retoma, a uno sin cuota le escribe |
| r | dice «Continue» a una hora, a los chats que elijas |
| u | mira la cuota ahora |
| t | Telegram: apagado, solo avisos o las conversaciones enteras |
| e | perfil de energía del ordenador: ahorro, equilibrado o rendimiento |
| i | idioma: español o inglés |
| x | lo cierra y lo quita de la lista |
| p / k | sobre una prueba: pausarla o reanudarla / pararla explicándoselo al agente |
| ? / q | ayuda / salir (todo sigue en marcha) |

El botón secundario del ratón saca las opciones de lo que haya debajo: un chat, una prueba o la conversación abierta (pegar, abrir un enlace, dormir, cerrar…). Para un chat nuevo eliges una carpeta reciente, la buscas en una ventana o escribes su ruta.

Arriba, en CPU, hay una barrita por hilo; los dos hilos de un mismo núcleo van juntos y del mismo tono. Al lado, el uso medio, el de la gráfica y la temperatura.

Desde cualquier terminal:

    blazt estado                     procesador, memoria, cuota y pruebas en marcha
    blazt continua [hora] [chats]    dice «Continue» a los chats parados, ya o a esa hora
    blazt telegram [no|avisa|todo]   cómo está el botón de Telegram | cambiarlo
    blazt eventos                    lo que ha ido haciendo el guardián
    blazt chats | historial          chats abiertos y dormidos | conversaciones anteriores
    blazt abrir <número o texto>     abre un chat aquí mismo
    blazt run [--mem MB] -- orden    lanza algo pesado esperando su turno
    blazt energia [perfil]           qué perfil de energía hay | cambiarlo
    blazt idioma [es|en]             en qué idioma está | cambiarlo
    blazt comprobar                  revisa que todo está conectado

Todo sale en español o en inglés: el panel, los menús, los avisos y lo que el guardián dice a los agentes. Al principio usa el idioma del sistema; se cambia en Ayuda, con el botón secundario sobre el panel o con `blazt idioma`, sin cerrar ningún chat. Las órdenes valen con su nombre en cualquiera de los dos.

El perfil de energía es el mismo de los ajustes del escritorio (`power-profiles-daemon`); si el ordenador no los tiene, no sale. Linux solo deja cambiarlo a quien está sentado delante: por un escritorio remoto, la primera vez blazt ofrece dar ese permiso con tu contraseña. Vale solo para tu usuario y solo para eso, y se quita con `sudo rm /etc/polkit-1/rules.d/50-blazt-energia.rules`.

## La cuota

`5 h 68 % (↻ 4h 15m)` quiere decir que has gastado el 68 % de las 5 horas y que se recargan dentro de 4 horas y 15 minutos. blazt lo saca de la pantalla `/usage` del propio Claude Code: la abre unos segundos donde no se ve, cada media hora mientras haya algún chat trabajando. Eso no gasta cuota, y blazt no lee ni guarda tus credenciales.

Cuando el límite corta un chat, Claude Code lo retoma solo al volver la cuota. No lo hace si mientras tanto has vuelto a iniciar sesión o si falta más de un día. Para esos chats:

- blazt te pregunta si siguen. Con **Sí** les dice «Continue», y nada más, que es lo que menos gasta.
- Si dices **No**, queda un botón **Continue all**, que escribe solo a los que siguen parados.
- **A una hora…** deja elegir a qué chats y cuándo: al volver la cuota, dentro de un rato o a la hora que escribas.

Nunca escribe a un chat que ya está trabajando, tiene algo a medio escribir o espera que contestes un permiso. Si no sabe si hay cuota, prueba con uno solo y, si el límite lo vuelve a parar, deja en paz a los demás.

## Telegram

El botón «Telegram» pone «configurar» hasta que conectas un bot tuyo. Puedes hacerlo tú en tres pasos, en una ventana, o pedir que te guíe un chat de Claude, que gasta tokens. La clave del bot se escribe en esa ventana y se guarda en `~/.config/blazt/telegram.clave`, que solo puede leer tu usuario.

Una vez conectado tiene tres posiciones:

- **No:** todo aquí, nada por Telegram.
- **Solo avisar:** cuando un chat termina, te pregunta algo o se queda sin cuota, te llega «Revisa el ordenador» y cuál es.
- **Conversación entera:** los chats te escriben por Telegram y no aquí. Cada uno tiene su hilo, y lo que contestas en él blazt lo teclea en ese chat, terminado en «(por Telegram)». Pone un 👍 cuando le ha llegado; si no, dice por qué.

Por Telegram solo va texto. Los permisos se siguen dando en el ordenador, igual que lo que empieza por `/` o `!`. Quien tenga tu Telegram puede dar órdenes a tus chats.

blazt no reenvía lo que dicen los chats, que podría llevar datos privados: por su cuenta solo manda la carpeta y el título del chat. Lo demás lo escribe cada agente con `blazt telegram envia "texto"`, que solo lo manda en conversación entera. Para que lo hagan, díselo en tu `CLAUDE.md` o `AGENTS.md`; en `blazt telegram guia` tienes el texto.

Si prefieres guardar la clave en otro sitio, cambia `~/.config/blazt/telegram` por un guion tuyo. Recibe como argumento un método de Telegram y, por la entrada, sus campos, listos para `curl -K -`; devuelve tu número de chat en la primera línea y la respuesta detrás. Solo un programa puede escuchar a un bot, así que dale a blazt uno para él.

## Qué hace el guardián

Cada orden que lanza un agente pasa por él, también en chats abiertos fuera de `blazt`. Las ligeras corren sin esperar. Las pesadas (pruebas, compilaciones, navegadores…):

1. **Esperan turno.** Van dos a la vez, y solo arrancan si queda memoria. La que lleva un minuto sin hacer nada o media hora en marcha ya no ocupa sitio. El agente ve quién va delante y cuánto suele tardar.
2. **Se pausan** si la memoria baja demasiado, la última que llegó primero, y se reanudan solas.
3. **Se paran** si aun así no basta. El agente recibe el motivo, cuánta memoria usaba y qué hacer: dividir la prueba o bajar el paralelismo, no repetirla igual.

Entre todas nunca usan más del 55 % de la memoria. En el límite también puede cortar un contenedor de Docker de más de 600 MB, salvo que tenga un límite propio de hasta 3 GB o que lo protejas.

Los ajustes están en `~/.config/blazt/blazt.conf`, explicados uno a uno: márgenes, pruebas a la vez, contenedores que nunca debe parar (`proteger`), órdenes que no reconoce bien (`regla`) y un programa al que avisar cuando pare algo (`aviso_cmd`). Después: `systemctl --user restart blaztd`.

Para abrir un agente sin guardián: `BLAZT_OFF=1 claude`.

## Refuerzo del sistema (opcional, pide contraseña)

    sistema/fortaleza.sh --ver              enseña lo que haría, sin tocar nada
    sudo sistema/fortaleza.sh               lo aplica
    sudo sistema/fortaleza.sh --deshacer    lo quita

Añade memoria de intercambio comprimida y otra en el disco, según la memoria que tengas; ahí acaba lo que nadie usa. Si aun así el ordenador se ahoga, cierra lo que más memoria gasta. También protege Chrome Remote Desktop, si lo tienes. Vale desde el momento y nunca reinicia el ordenador.

## Hazlo tuyo

- **Otros proveedores para Claude Code.** Si lo abres con una función de tu `.bashrc` (`claude nombre`), apunta cada uno en `~/.config/blazt/perfiles`, uno por línea: el nombre y parte de su dirección. Salen al abrir un chat nuevo, y un chat que se duerme se retoma con el suyo.
- **Lo que quieras.** Si existe `~/.config/blazt/extra.py`, blazt lo carga: es Python corriente que puede añadir órdenes, opciones al botón secundario o líneas al panel. En `extra()`, de `blaztlib/base.py`, dice dónde engancharse, y la clase `Extra` de `tests/pruebas_terminal.py` es un ejemplo. Si falla, blazt lo dice y sigue sin él.

## Actualizar y probar

    git pull && make instalar    no cierra ningún chat: solo vuelve a arrancar el panel
    make test                    todas las pruebas, sin tocar lo instalado

Si el guardián ha cambiado y hay algo en cola o en pausa, el nuevo entra solo cuando ya no lo haya.

| Archivo | Qué es |
|---|---|
| `src/blaztd.c` | el guardián: cola, pausas y paradas |
| `src/blazt-sh.c` | lo que envuelve cada orden de un agente |
| `src/clasifica.h` | decide si una orden es pesada |
| `src/blazt-rescate.c` | último recurso; solo lo instala `fortaleza.sh` |
| `blaztlib/` | la terminal, la lista de chats, la cuota, Telegram y el instalador |
| `integra/` | servicios, ajustes de serie y conexión con cada agente |

## Licencia

[CC BY-NC-ND 4.0](LICENSE). Puedes usar blazt y compartirlo gratis, tal cual y nombrando a blaz3xl. Puedes cambiar tu copia, pero no repartir versiones cambiadas, y no se permite el uso comercial.

blazt es un proyecto independiente, sin relación con Anthropic, OpenAI ni OpenCode.
