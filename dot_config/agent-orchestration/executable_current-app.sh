#!/bin/sh
# Prints "<app> <address>" of the terminal this runs in: rex, hc-herdr-app or herdr-tui.
# Exits 1 outside all of them, and when it cannot tell which one is innermost.
rex=${REX_BLOCK:-} hc=${HC_TERMINAL_ID:-} tui=
[ "${HERDR_ENV:-}" != 1 ] || tui=${HERDR_PANE_ID:-}
several() { [ $(( ${rex:+1}+0 + ${hc:+1}+0 + ${tui:+1}+0 )) -gt 1 ]; }

if several; then
  # A terminal inside another one inherits its variables; the nearest server process decides.
  p=$$
  while [ "${p:-0}" -gt 1 ]; do
    comm=$(ps -o comm= -p "$p" 2>/dev/null) || break
    case ${comm##*/} in
      rex) hc= tui=; break ;;
      herdr-core) rex= tui=; break ;;
      herdr) rex= hc=; break ;;
    esac
    p=$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' ')
  done
  ! several || { echo 'current-app: variables of several terminal apps are set and the process tree does not tell which one this is' >&2; exit 1; }
fi

# Codex's shared daemon keeps the environment of the terminal that started it first.
if [ -n "$rex$hc" ] && [ -n "${CODEX_THREAD_ID:-}" ] && [ "${CLAUDECODE:-}" != 1 ] && [ "${AGENT_ORCH_CODEX_LOCAL:-}" != 1 ]; then
  echo 'current-app: Codex may run in a shared daemon with the variables of another terminal; start it with codex-local' >&2
  exit 1
fi
case $hc in */*) echo 'current-app: remote hc terminals are not supported' >&2; exit 1 ;; esac

if [ -n "$rex" ]; then echo "rex $rex"
elif [ -n "$hc" ]; then echo "hc-herdr-app $hc"
elif [ -n "$tui" ]; then echo "herdr-tui $tui"
else echo 'current-app: not in Rex or Herdr' >&2; exit 1
fi
