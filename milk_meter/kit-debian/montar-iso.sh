#!/usr/bin/env bash
# Inclui este kit na ISO netinst oficial do Debian 13, preservando o boot BIOS/UEFI.
# Uso: montar-iso.sh debian-13.x-amd64-netinst.iso saida.iso   (requer xorriso)
# Confira antes o SHA256 da ISO original em https://www.debian.org/CD/verify
set -euo pipefail
[[ $# == 2 && -f $1 && ! -e $2 ]] || { echo 'Uso: montar-iso.sh ORIGINAL.iso SAIDA.iso (a saída não pode existir)'; exit 2; }
kit="$(cd -- "$(dirname -- "$0")" && pwd)"
tmp=$(mktemp -d); trap 'chmod -R u+w "$tmp"; rm -rf "$tmp"' EXIT
xorriso -osirrox on -indev "$1" -extract /boot/grub/grub.cfg "$tmp/grub.orig" \
  -extract /isolinux/gtk.cfg "$tmp/gtk.orig" -extract /md5sum.txt "$tmp/md5.orig" 2>/dev/null
chmod u+w "$tmp"/*
mkdir "$tmp/fazendados"
cp "$kit"/{LEIA-PRIMEIRO.md,setup.sh,preseed.cfg,cameras.py,previa.py} "$tmp/fazendados/"

args='auto=true preseed/file=/cdrom/fazendados/preseed.cfg locale=pt_BR.UTF-8 keyboard-configuration/xkb-keymap=br vga=788'
awk -v args="$args" '
  !feito && /^menuentry / {
    print "menuentry --hotkey=f \047FazenDados: instalar Debian\047 {"
    print "    set background_color=black"
    print "    linux    /install.amd/vmlinuz " args " --- quiet"
    print "    initrd   /install.amd/gtk/initrd.gz"
    print "}"; feito=1 }
  {print} END {exit !feito}' "$tmp/grub.orig" > "$tmp/grub.cfg"
{
  printf 'label fazendados\n\tmenu label ^FazenDados: instalar Debian\n\tmenu default\n'
  printf '\tkernel /install.amd/vmlinuz\n\tappend %s initrd=/install.amd/gtk/initrd.gz --- quiet\n' "$args"
  grep -v 'menu default' "$tmp/gtk.orig" | sed 's/^default installgui/default fazendados/'
} > "$tmp/gtk.cfg"

md5() { openssl md5 -r "$1" | cut -d' ' -f1; }
{
  grep -vE '  \./(boot/grub/grub\.cfg|isolinux/gtk\.cfg)$' "$tmp/md5.orig"
  echo "$(md5 "$tmp/grub.cfg")  ./boot/grub/grub.cfg"
  if grep -q '  \./isolinux/gtk\.cfg$' "$tmp/md5.orig"; then echo "$(md5 "$tmp/gtk.cfg")  ./isolinux/gtk.cfg"; fi
  for f in "$tmp"/fazendados/*; do echo "$(md5 "$f")  ./fazendados/${f##*/}"; done
} > "$tmp/md5sum.txt"

xorriso -indev "$1" -outdev "$2" -boot_image any replay \
  -map "$tmp/fazendados" /fazendados -map "$tmp/grub.cfg" /boot/grub/grub.cfg \
  -map "$tmp/gtk.cfg" /isolinux/gtk.cfg -map "$tmp/md5sum.txt" /md5sum.txt \
  -chown_r 0 /fazendados -- -chgrp_r 0 /fazendados -- -chmod_r a+rX /fazendados -- -commit
