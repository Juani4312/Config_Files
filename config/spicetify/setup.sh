#!/usr/bin/env bash
# Configura Spicetify con el tema Matugen (Spotify sigue el fondo de pantalla, como el resto del
# sistema) y lo aplica. Lo corre install.sh; a mano: ~/.config/spicetify/setup.sh
#   1. config de Spicetify (~/.config/spicetify/config-xpui.ini, propio de cada máquina: no se sincroniza)
#   2. permisos en /opt/spotify + backup/apply con sudo (el mismo script que usa el hook de pacman
#      cuando se actualiza Spotify), o sin sudo si ya los tiene
# Después hay que reiniciar Spotify una vez (corta la música: no se hace solo).
set -euo pipefail
SPOTIFY=/opt/spotify
PERMS=/usr/local/lib/spicetify-matugen/spotify-perms.sh

command -v spicetify >/dev/null || { echo "Falta Spicetify: yay -S spicetify-cli"; exit 1; }
[ -d "$SPOTIFY/Apps" ] || { echo "No encuentro Spotify en $SPOTIFY (yay -S spotify)"; exit 1; }

# Spotify tiene que haberse abierto una vez (crea ~/.config/spotify/prefs, que Spicetify necesita)
[ -f "$HOME/.config/spotify/prefs" ] || { echo "Abrí y cerrá Spotify una vez y volvé a correr esto"; exit 1; }

# check_spicetify_update 0: lo actualiza yay, y así `spicetify refresh` (en cada SUPER+W) no consulta GitHub
spicetify -q config current_theme Matugen color_scheme Matugen \
  inject_css 1 replace_colors 1 inject_theme_js 1 overwrite_assets 0 check_spicetify_update 0 >/dev/null

if [ -f "$SPOTIFY/Apps/xpui.spa" ]; then          # Spotify de fábrica
  if [ -w "$SPOTIFY" ] && [ -w "$SPOTIFY/Apps" ]; then
    spicetify -q -n backup apply
  else
    [ -f "$PERMS" ] || { echo "Falta $PERMS (instalá los archivos del sistema con install.sh)"; exit 1; }
    sudo /usr/bin/bash "$PERMS"
  fi
else                                               # ya parcheado: aplicar la config
  spicetify -q -n apply
fi
echo "Spicetify listo (tema Matugen). Reiniciá Spotify para verlo."
