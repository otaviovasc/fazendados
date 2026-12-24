# Notebook do FazenDados: do Windows ao primeiro ensaio

Este pendrive instala o Debian 13 e leva o comando `fazendados-setup`, que
prepara Git, Claude, Codex, o app e o MilkMeter. Precisa de internet.

## 1. Antes de formatar

- Copie do Windows tudo o que quiser guardar. **A instalação apaga o disco.**
- Tenha a senha do Wi-Fi e deixe o notebook na tomada.
- Leia este arquivo no celular: ele também está em
  <https://github.com/otaviovasc/fazendados/blob/main/milk_meter/kit-debian/LEIA-PRIMEIRO.md>

## 2. Iniciar pelo pendrive

1. Desligue o Windows segurando **Shift** ao clicar em Desligar.
2. Conecte o pendrive, ligue e aperte **F10** várias vezes. Escolha o USB em
   modo **UEFI**. Se não abrir, tente **F2** e mude a ordem de boot. As teclas
   podem variar conforme o modelo.
3. Só desligue o Secure Boot se ele bloquear o pendrive.

## 3. Instalar o Debian

Escolha **FazenDados: instalar Debian**. Idioma, teclado ABNT2, fuso, Xfce e
sudo já vêm respondidos. Você responde:

1. **Wi-Fi**: rede e senha.
2. **Usuário**: nome e senha. Essa senha também será a do `sudo`.
3. **Disco**: "Assistido - usar o disco inteiro". Escolha o SSD/HD interno,
   **nunca o USB de 2 GB**. Confira o resumo antes de confirmar a gravação.

Ao terminar, retire o pendrive e reinicie.

## 4. Preparar tudo

Entre no Xfce, conecte ao Wi-Fi, abra o terminal e rode, sem `sudo` na frente:

```sh
fazendados-setup
```

Ele pede sua senha, instala tudo e, no fim, pergunta nome e e-mail do Git e
abre o login do GitHub. Se algo falhar, rode de novo: o que já está pronto é
mantido. O log fica em `~/milkmeter/logs/setup.log`. Depois:

```sh
sudo reboot
```

## 5. Começar a codar

```sh
cd ~/code/fazendados
claude            # login no primeiro uso
codex login       # depois: codex
```

App local, com o banco já criado pelo setup:

```sh
cd ~/code/fazendados/app
pnpm dev          # abre em http://localhost:5180
```

O `app/.env` foi criado do exemplo. Para o assistente funcionar, preencha
`OPENROUTER_API_KEY`. Traga segredos por um gerenciador de senhas, nunca pelo
pendrive ou pelo Git.

## 6. MilkMeter

Conecte a webcam e teste:

```sh
v4l2-ctl --list-devices
ls -l /dev/v4l/by-path/
~/milkmeter/.venv/bin/python ~/milkmeter/kit/cameras.py
~/milkmeter/.venv/bin/python ~/milkmeter/kit/previa.py /dev/video0   # q sai
```

Para a ordenha, abra o atalho **MilkMeter** na área de trabalho. O passo a passo
está no começo de `milk_meter/CONTINUAR_NO_DEBIAN.md`.

Para continuar o desenvolvimento, abra `claude` ou `codex` em `~/code/fazendados` e peça:

> Leia AGENTS.md e milk_meter/CONTINUAR_NO_DEBIAN.md e me ajude a fazer o
> primeiro ensaio do T1.

## Se algo der errado

**`fazendados-setup` não encontrado:**

```sh
sudo apt update && sudo apt install -y git
git clone https://github.com/otaviovasc/fazendados.git ~/code/fazendados
bash ~/code/fazendados/milk_meter/kit-debian/setup.sh
```

**Sem sudo** (se você definiu senha de root): rode `su -`, depois
`apt install sudo && adduser SEU_USUARIO sudo`, saia e entre de novo.

**Menu FazenDados não funciona:** use **Graphical install**, deixe a senha de
root em branco, marque Xfce e siga "não encontrado" acima.

**Wi-Fi não aparece:** use cabo ou o compartilhamento USB do celular.
