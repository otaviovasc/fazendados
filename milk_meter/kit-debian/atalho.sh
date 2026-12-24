#!/usr/bin/env bash
# Cria o atalho "MilkMeter" no menu e na área de trabalho. Pode ser repetido.
set -euo pipefail
kit="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
menu="$HOME/.local/share/applications"
mesa="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
mkdir -p "$menu"
cat > "$menu/milkmeter.desktop" <<FIM
[Desktop Entry]
Type=Application
Name=MilkMeter
Comment=Tela da ordenha
Exec="$kit/operar.sh"
Icon=camera-web
Terminal=false
Categories=Utility;
FIM
if [[ -d $mesa && $mesa != "$HOME" ]]; then
  install -m 755 "$menu/milkmeter.desktop" "$mesa/milkmeter.desktop"
  # O Xfce só abre sem perguntar os atalhos marcados como confiáveis.
  gio set -t string "$mesa/milkmeter.desktop" metadata::xfce-exe-checksum \
    "$(sha256sum "$mesa/milkmeter.desktop" | cut -d' ' -f1)" 2>/dev/null || true
fi
echo "Atalho MilkMeter criado."
