#!/usr/bin/env bash
# Prepara um Debian 13 recém-instalado para desenvolver o FazenDados e rodar o MilkMeter.
# Pode ser repetido: o que já existe é mantido.
set -uo pipefail

repo_url=https://github.com/otaviovasc/fazendados.git
repo="$HOME/code/fazendados"
base="$HOME/milkmeter"
kit="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
login=1 banco=1 plano=0
for arg in "$@"; do
  case $arg in
    --sem-login) login=0 ;;
    --sem-banco) banco=0 ;;
    --plano) plano=1 ;;
    *) echo "Uso: fazendados-setup [--plano] [--sem-login] [--sem-banco]"; exit 2 ;;
  esac
done

pacotes=(
  ca-certificates curl git gh openssh-client unzip xz-utils jq ripgrep htop build-essential
  python3 python3-venv python3-pip python3-opencv python3-numpy python3-serial python3-tk
  ffmpeg v4l-utils usbutils sqlite3 network-manager chromium fonts-dejavu-core
  docker.io docker-cli docker-compose
)
if (( plano )); then printf 'Pacotes: %s\n' "${pacotes[*]}"; exit 0; fi

parar() { echo "ERRO: $*" >&2; exit 1; }
. /etc/os-release
[[ $ID == debian && ${VERSION_ID:-} == 13 && $(dpkg --print-architecture) == amd64 ]] || parar 'requer Debian 13 amd64.'
(( EUID != 0 )) || parar 'rode com seu usuário comum, sem sudo na frente.'
command -v sudo >/dev/null || parar 'falta sudo. Veja "Sem sudo" no LEIA-PRIMEIRO.md.'
sudo -v || parar 'seu usuário não tem sudo. Veja "Sem sudo" no LEIA-PRIMEIRO.md.'

mkdir -p "$base"/{kit,dados,logs} "$HOME/.local/bin" "$HOME/code"
chmod 700 "$base/dados"
log="$base/logs/setup.log"
export PATH="$HOME/.local/bin:$PATH"
falhas=()
# Cada etapa roda em subshell (por isso tmp não é local: o trap EXIT roda após a função) com "set -e"; uma falha não impede as etapas seguintes.
etapa() {
  local nome=$1 rc; shift
  printf '\n==> %s\n' "$nome"
  ( set -e; "$@" ) 2>&1 | tee -a "$log"
  rc=${PIPESTATUS[0]}
  if (( rc )); then echo "!! Falhou: $nome"; falhas+=("$nome"); fi
  return "$rc"
}
baixar() { curl --proto '=https' --proto-redir '=https' --retry 3 -fsSL "$1" -o "$2"; }

sistema() {
  sudo apt-get -o Acquire::Retries=3 -o APT::Update::Error-Mode=any update
  sudo DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=3 install -y "${pacotes[@]}"
}
grupos() {
  # O grupo docker equivale a root. Aceitável nesta máquina de desenvolvimento pessoal.
  sudo usermod -aG video,dialout,docker "$(id -un)"
}
caminho() {
  local linha='export PATH="$HOME/.local/bin:$PATH"'
  touch "$HOME/.bashrc"
  grep -qxF "$linha" "$HOME/.bashrc" || printf '\n%s\n' "$linha" >> "$HOME/.bashrc"
}
node22() {
  if [[ -x $HOME/.local/bin/node && $("$HOME/.local/bin/node" -p 'process.versions.node.split(".")[0]') -ge 22 ]]; then
    echo "Mantido Node $(node --version)"
  else
    local arq url=https://nodejs.org/dist/latest-v22.x
    tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    baixar "$url/SHASUMS256.txt" "$tmp/somas"
    arq=$(awk '$2 ~ /^node-v22.*-linux-x64\.tar\.xz$/ {print $2}' "$tmp/somas")
    [[ -n $arq ]]
    baixar "$url/$arq" "$tmp/$arq"
    ( cd "$tmp"; grep "  $arq\$" somas | sha256sum -c - )
    mkdir -p "$HOME/.local/opt"
    tar -xJf "$tmp/$arq" -C "$HOME/.local/opt"
    for b in node npm npx; do ln -sfn "$HOME/.local/opt/${arq%.tar.xz}/bin/$b" "$HOME/.local/bin/$b"; done
  fi
  npm install -g --prefix "$HOME/.local" pnpm@11.9.0
  node --version; pnpm --version
}
claude_cli() {
  tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
  baixar https://claude.ai/install.sh "$tmp"; bash "$tmp"
  "$HOME/.local/bin/claude" --version
}
codex_cli() {
  tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
  baixar https://chatgpt.com/codex/install.sh "$tmp"
  CODEX_NON_INTERACTIVE=1 sh "$tmp"
  "$HOME/.local/bin/codex" --version
}
python_env() {
  cp -f -- "$kit"/{cameras.py,previa.py,LEIA-PRIMEIRO.md} "$base/kit/"
  /usr/bin/python3 -m venv --system-site-packages "$base/.venv"
  "$base/.venv/bin/python" -c 'import cv2, numpy, serial, sqlite3, tkinter; print("OpenCV", cv2.__version__)'
}
clonar() {
  if [[ -d $repo/.git ]]; then echo "Mantido $repo"; else git clone "$repo_url" "$repo"; fi
}
testes() { cd "$repo"; python3 -m unittest discover; }
app() {
  cd "$repo/app"
  if [[ ! -e .env ]]; then ( umask 077; cp .env.example .env ); fi
  pnpm install --frozen-lockfile
}
banco_local() {
  sudo systemctl enable --now docker
  # sg aplica o grupo docker sem precisar sair da sessão.
  sg docker -c "cd '$repo/app' && pnpm db:setup"
}

etapa 'Pacotes do Debian' sistema || parar 'sem os pacotes não dá para continuar. Confira a internet e rode de novo.'
etapa 'Permissões de câmera, serial e Docker' grupos
etapa 'PATH do terminal' caminho
etapa 'Node 22 e pnpm' node22
etapa 'Claude Code' claude_cli
etapa 'Codex' codex_cli
etapa 'Python e câmeras' python_env
if etapa 'Clonar o FazenDados' clonar; then
  etapa 'Testes do MilkMeter' testes
  etapa 'Atalho do MilkMeter' bash "$repo/milk_meter/kit-debian/atalho.sh"
  etapa 'Dependências do app' app
  if (( banco )); then etapa 'Banco local (Docker)' banco_local; fi
fi

if (( login )); then
  printf '\n==> Identidade do Git e GitHub\n'
  for campo in name email; do
    if ! git config --global "user.$campo" >/dev/null; then
      read -rp "Git user.$campo: " valor
      [[ -z $valor ]] || git config --global "user.$campo" "$valor"
    fi
  done
  if ! gh auth status >/dev/null 2>&1; then
    gh auth login --hostname github.com --git-protocol https --web || falhas+=('Login no GitHub')
  fi
  if gh auth status >/dev/null 2>&1; then gh auth setup-git; fi
fi

printf '\n========================================\n'
if (( ${#falhas[@]} )); then
  printf 'Terminou com pendências:\n'; printf '  - %s\n' "${falhas[@]}"
  echo "Rode fazendados-setup de novo. Detalhes em $log"
  exit 1
fi
cat <<FIM
Tudo pronto. Reinicie com: sudo reboot
Depois, abra o terminal:
  cd ~/code/fazendados
  claude          # faz login no primeiro uso
  codex login     # e depois: codex
FIM
