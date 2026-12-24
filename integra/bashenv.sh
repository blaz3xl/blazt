# blazt: bash carga este archivo (variable BASH_ENV) antes de cada orden de Codex y OpenCode.
# Si algo falta, no hace nada y la orden se ejecuta como siempre.
if [ -z "${BLAZT_OFF-}" ] && [ -n "${BASH_EXECUTION_STRING-}" ] && [ "${BLAZT_PASO-}" != "$$" ] && [ -x "$HOME/.local/lib/blazt/blazt-sh" ]; then
  case $BASH_EXECUTION_STRING in
    __CODEX_SNAPSHOT_*) ;;   # preámbulo de Codex: la orden de verdad llega justo después, en otro bash
    *) shopt -s execfail
       BLAZT_PASO=$$ exec "$HOME/.local/lib/blazt/blazt-sh" -c "$BASH_EXECUTION_STRING" "$0" "$@"   # BLAZT_PASO: por este proceso solo se pasa una vez
       shopt -u execfail ;;
  esac
fi
