# blazt en Windows

La edición de [blazt](https://github.com/blaz3xl/blazt) para Windows 11. Vive en la rama `windows`; la de Linux sigue en `main`. Son dos ramas y no una porque el guardián, el instalador y las pruebas son distintos: **no hay que fusionar `windows` en `main`**, que dejaría de funcionar en Linux. Al revés sí: para traer aquí lo nuevo de Linux, `git merge main` dentro de `windows`.

Cómo instalarlo desde cero está en el [README](README.es.md#instalar).

## Uso
- Se abre con el acceso directo **blazt** del escritorio, o escribiendo `blazt` en cualquier terminal.
- Cerrar la ventana no para los chats: siguen en marcha y vuelven a salir al abrirla. Sí se cierran al apagar o cerrar sesión; luego salen como «dormido» y se retoman con un clic.
- Copiar: seleccionar con el ratón. Pegar: Ctrl+V. Pegar una imagen en Claude Code: Alt+V.
- Ajustes del guardián: `C:\Users\<tú>\.config\blazt\blazt.conf` (se leen solos al guardar). Aspecto de la ventana: `%LOCALAPPDATA%\blazt\ventana.conf`.
- `blazt comprobar` dice si todo está en su sitio; `blazt desinstalar` lo quita. Para actualizar tras cambiar algo aquí: doble clic en `instalar.cmd`.

## Qué es distinto del original
- **Nada compilado.** El Control inteligente de aplicaciones bloquea los programas recién compilados, así que el guardián y el clasificador, que eran C, están en Python y llaman a bibliotecas de Windows (`windows.py`, `guardian.py`, `clasifica.py`).
- **No se toca la configuración de Claude Code, Codex ni OpenCode.** El guardián ve nacer las órdenes de los agentes, en Bash y en PowerShell, y las mete en un grupo de Windows (Job Object) para medirlas, ponerlas en cola, pausarlas o pararlas. Mira cada 0,4 s: una prueba puede correr ese rato antes de quedar en cola.
- El guardián se pone en marcha al abrir blazt y sigue hasta que se apaga el ordenador. No hay nada en el inicio de Windows.
- «Energía» es el modo de energía de Windows.
- No están: temperatura y gráfica, contenedores de Docker, `extra` de `sistema/` ni los servicios de systemd.
- Las herramientas (tmux, Python, la ventana) son un MSYS2 portátil en `%LOCALAPPDATA%\blazt\msys64`. No conviene actualizarlo: lo muy nuevo puede quedar bloqueado.

## Notas para quien lo toque
- Lanzar un programa desde MSYS2 cuesta unos 100 ms. Por eso el panel habla con tmux por su zócalo (`directo.py`); si falla, lanza `tmux`.
- Los pid son siempre los de Windows. El de un hueco de tmux se traduce con `windows.de_msys()` y cambia cuando el proceso se convierte en otro.
- Lo que se deja en marcha (el guardián y el servidor de tmux) se lanza con `windows.aparte()`. Con `Popen`, si a blazt lo llama Git Bash o un agente, la orden no termina nunca.
- La salida del servidor de tmux va a `run/tmux.err`: con una tubería también se queda colgado.
- Pruebas (desde `%LOCALAPPDATA%\blazt\msys64\usr\bin\bash.exe -l`): `python3 -B tests/pruebas.py`, y lo mismo con `pruebas_chats`, `_cuota`, `_telegram`, `_idiomas`, `_instalar` y `_terminal`. Usan agentes, memoria y energía de mentira, y dejan sus restos en `%LOCALAPPDATA%\blazt\pruebas`, que se puede borrar. `pruebas_sistema.py`, `ensayo.py`, `src/` y `sistema/` son del original y solo valen en Linux.
