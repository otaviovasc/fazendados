#!/usr/bin/env bash
# Abre a tela da ordenha. Enquanto ela estiver aberta, o notebook não dorme nem apaga a tela.
set -u
repo="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/../.." && pwd)"
dados="${MILKMETER_DADOS:-$HOME/milkmeter/dados}"
logs="$HOME/milkmeter/logs"
umask 077
mkdir -p "$dados" "$logs"
cd "$repo" || exit 1
if command -v xset >/dev/null && [[ -n ${DISPLAY:-} ]]; then
  xset s off -dpms
  trap 'xset s on +dpms' EXIT
fi
systemd-inhibit --what=idle:sleep:handle-lid-switch --who=MilkMeter --why='Ordenha em andamento' \
  python3 -m milk_meter --dados "$dados" operar --janela "$@" >> "$logs/operar.log" 2>&1
codigo=$?
if (( codigo )) && command -v xmessage >/dev/null; then
  xmessage -center "O MilkMeter não abriu. Detalhes em $logs/operar.log"
fi
exit "$codigo"
