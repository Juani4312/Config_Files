#!/usr/bin/env bash
# shellcheck disable=SC2034  # las variables las usan install/update/revert, que sourcean este archivo
# Definiciones compartidas por update.sh e install.sh (solo usa tar y cp, sin rsync).

# Carpetas de ~/.config que se sincronizan (cada una es ~/.config/<nombre>)
# (los que en esta PC son symlinks a ~/dotfiles se copian con su contenido real)
CONFIG_DIRS=(hypr waybar rofi kitty cava fastfetch gtk-3.0 gtk-4.0 swaync wlogout
             matugen yay btop bonsai neofetch autostart
             spicetify                     # Spotify: tema Matugen + setup.sh/refresh.sh (config-xpui.ini es local)
             nvim ghostty ohmyposh colors fontconfig viegphunt
             steam-theme millennium ZapZap
             nvim-kickstart                # alias vk (NVIM_APPNAME=nvim-kickstart)
             vesktop/themes vesktop/settings tidal-hifi/themes
             tidal-hifi/userscripts)       # navegación con flechas (los carga el patch del asar)
# Archivos sueltos de ~/.config
CONFIG_FILES=(pavucontrol.ini QtProject.conf mimeapps.list xdg-terminals.list starship.toml
              qalculate/qalculate-gtk.cfg      # colores los pone matugen (qalculate-colors.sh)
              Code/User/settings.json          # VS Code (tema matugen en extra/vscode-matugen-theme)
              systemd/user/autoscroll.service) # autoscroll con Super+clic medio (install.sh lo habilita)
# Archivos de ~/.config propios de cada máquina: update.sh nunca los sube al repo e install.sh
# no los pisa si ya existen (solo los crea si faltan y el repo los tiene).
LOCAL_FILES=(hypr/monitors.lua      # resolución, posición y scale de los monitores
             waybar/config          # barras por monitor y qué workspaces muestran
             rofi/power-menu.sh     # laptop: menú de modos de energía (click en la batería)
             spicetify/config-xpui.ini)  # rutas de Spotify y versión del backup de Spicetify (lo crea setup.sh)
# Dotfiles de la home
HOME_FILES=(.bashrc .bash_profile .bash_logout .gitconfig .zshrc .zshenv .nanorc .tmux.conf)
# Carpetas de la home (relativas a ~)
# (de los fondos solo se sube Set/: el resto de ~/Pictures/Wallpapers es personal y no viaja)
HOME_DIRS=(Pictures/Wallpapers/Set .tmux .fonts .icons)
# Temas de apps que viven en perfiles/datos propios: <origen relativo a ~>|<destino en el repo>
EXTRA_FILES=(
  ".local/share/ZapZap/customizations/global/css/matugen.css|extra/zapzap/matugen.css"
  ".local/bin/wivrn-dashboard-avahi|extra/bin/wivrn-dashboard-avahi"
  # wrapper de LibreWolf (SUPER+B y .desktop): aplica el tema pendiente de YouTube antes de arrancar
  ".local/bin/librewolf|extra/bin/librewolf"
  ".local/share/applications/librewolf.desktop|extra/applications/librewolf.desktop"
  # Nemo: Exec con "env -u GIO_USE_VFS" (abierto por el portal, Borrar no hacía nada); install.sh lo rehace
  # desde el nemo.desktop del sistema
  ".local/share/applications/nemo.desktop|extra/applications/nemo.desktop"
  # parlante animado de la waybar (custom/volume): íconos simbólicos, los genera
  # waybar/scripts/gen-speaker-icons.py; toman el color del tema (CSS `color`)
  ".local/share/icons/hicolor/scalable/status/waybar-spk-0-symbolic.svg|extra/icons/hicolor/waybar-spk-0-symbolic.svg"
  ".local/share/icons/hicolor/scalable/status/waybar-spk-1-symbolic.svg|extra/icons/hicolor/waybar-spk-1-symbolic.svg"
  ".local/share/icons/hicolor/scalable/status/waybar-spk-2-symbolic.svg|extra/icons/hicolor/waybar-spk-2-symbolic.svg"
)
EXTRA_DIRS=(
  ".vscode/extensions/local.matugen-theme-1.0.0|extra/vscode-matugen-theme"
  ".local/share/Steam/millennium/themes/matugen|extra/steam-millennium-theme"
  ".local/share/PrismLauncher/themes/matugen|extra/prismlauncher-theme"
  # tema GTK = adw-gtk3-dark + colores de matugen; theme-reload.sh alterna a/b para recargar en vivo
  ".local/share/themes/Matugen-a|extra/gtk-themes/Matugen-a"
  ".local/share/themes/Matugen-b|extra/gtk-themes/Matugen-b"
  # cursor generado con la paleta (hypr/scripts/cursor/build.py lo rehace al cambiar el fondo)
  ".local/share/icons/Matu|extra/icons/Matu"
)
# Archivos del sistema (fuera de ~): update.sh los copia a extra/system/<ruta>;
# install.sh los instala con sudo solo si cambiaron (pide confirmación).
SYSTEM_FILES=(
  /etc/udev/rules.d/70-mouse-uaccess.rules   # acceso a los mouse para el autoscroll (sin grupo input)
  # tidal-hifi: patcher del app.asar (carga ~/.config/tidal-hifi/userscripts/*.js) + hook que lo re-aplica al actualizar
  /usr/local/lib/tidal-hifi-userscripts/patch-asar.py
  /etc/pacman.d/hooks/tidal-hifi-userscripts.hook
  /etc/sddm.conf                              # tema del login: sddm-astronaut-theme
  # Spicetify: ACL del usuario en /opt/spotify + re-aplicar el tema cada vez que se actualiza Spotify
  /usr/local/lib/spicetify-matugen/spotify-perms.sh
  /etc/pacman.d/hooks/spicetify-matugen.hook
)
# Archivos que el repo ya no trae y que install.sh borra de la máquina (con backup: revert.sh los repone),
# porque copiar nunca borra nada. Rutas relativas a ~.
OBSOLETE_FILES=(
  # muteaba tidal al pasar de tema (copiaba las rampas de volumen de TIDAL a su slider); la waybar
  # ahora usa el volumen del stream en PipeWire (waybar/scripts/music_stream.py)
  .config/tidal-hifi/userscripts/volume-sync.js
  # tema "text" de Spicetify (solo tenía el color.ini de matugen): ahora es Themes/Matugen
  .config/spicetify/Themes/text/color.ini
)
# Archivos de ~/.config que mezclan historial con opciones: update.sh borra esas líneas antes de subirlos
# (repo público) e install.sh conserva las de esta máquina. <archivo relativo a ~/.config>|<regex de las claves>
HISTORY_KEYS=(
  "qalculate/qalculate-gtk.cfg|^(expression_history|history_time|history_expression|history_parse|history_result[a-z_]*|history_warning|history_message|history_bookmark[a-z_]*)="
  "QtProject.conf|^(history|lastVisited)="      # diálogo de archivos de Qt: carpetas visitadas
)
# Claves de dconf (tema GTK, íconos, cursor, fuentes) que se guardan en extra/dconf-interface.ini
DCONF_PATH=/org/gnome/desktop/interface/

# Nunca copiar esto, aunque aparezca dentro de una carpeta de arriba
EXCLUDE_PATTERNS=('.git' '*cache*' 'Cache*' '*.log' '*.key' '*.pem' '*token*' '*secret*' '.env' '*.bak*'
                  '*.orig' '*.save' '*(Copy)*' '*.pre-classfix' 'old-conf')   # backups viejos
TAR_EX=(); for p in "${EXCLUDE_PATTERNS[@]}"; do TAR_EX+=(--exclude="$p"); done

DRY=0

# ¿<ruta absoluta> es un archivo de LOCAL_FILES que ya existe en esta máquina?
is_local() {
  local f
  for f in "${LOCAL_FILES[@]}"; do
    [ "$1" = "$HOME/.config/$f" ] && { [ -e "$1" ] || [ -L "$1" ]; } && return 0
  done
  return 1
}

# Perfil activo de LibreWolf (el "Default=" de installs.ini), sea ~/.librewolf o ~/.config/librewolf/librewolf
librewolf_profile() {
  local base def
  for base in "$HOME/.librewolf" "$HOME/.config/librewolf/librewolf"; do
    [ -f "$base/installs.ini" ] || continue
    def=$(grep -m1 '^Default=' "$base/installs.ini" | cut -d= -f2-)
    [ -n "$def" ] && [ -d "$base/$def" ] && { echo "$base/$def"; return 0; }
  done
  return 1
}

# copy_tree <dir origen> <dir destino> [delete]
# Sigue symlinks (tar -h) y guarda el contenido real. Con "delete" deja el destino idéntico al origen.
copy_tree() {
  [ -d "$1" ] || { echo "skip  $1 (no existe)"; return 0; }
  if [ "$DRY" -eq 1 ]; then echo "dry   $1 -> $2"; return 0; fi
  [ "${3:-}" = delete ] && rm -rf "$2"
  mkdir -p "$2"
  tar -C "$1" -h "${TAR_EX[@]}" -cf - . | tar -C "$2" -xpf -
  echo "ok    $1"
}

# copy_file <archivo origen> <archivo destino>
copy_file() {
  [ -e "$1" ] || { echo "skip  $1 (no existe)"; return 0; }
  if [ "$DRY" -eq 1 ]; then echo "dry   $1 -> $2"; return 0; fi
  mkdir -p "$(dirname "$2")"
  cp -L --preserve=mode,timestamps "$1" "$2"
  echo "ok    $1"
}
