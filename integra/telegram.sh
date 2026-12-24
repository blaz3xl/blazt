#!/bin/sh
# blazt habla con Telegram por aquí: recibe un método y, por la entrada, sus campos, listos para «curl -K -». Este guion pone la clave de tu
# bot y tu chat, también por la entrada de curl: así nada de eso sale en la lista de procesos. La primera línea que contesta es tu chat, y
# blazt solo atiende a ese. Puedes cambiarlo por otro que haga lo mismo y guarde la clave donde tú quieras.
# blazt talks to Telegram through this script: it gets a method and, through its input, the fields, ready for "curl -K -". The script adds
# your bot's key and your chat, also through curl's input, so none of it shows in the list of processes. The first line it answers is your
# chat, the only one blazt listens to. You can replace it with your own, and keep the key wherever you like.
{ read -r clave; read -r chat; } < "${BLAZT_CLAVE:-$HOME/.config/blazt/telegram.clave}"
echo "$chat"
{ printf 'url = "https://api.telegram.org/bot%s/%s"\ndata-urlencode = "chat_id=%s"\n' "$clave" "$1" "$chat"; cat; } | curl -s -m 65 -K -
