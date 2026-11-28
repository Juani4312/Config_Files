#!/usr/bin/env bash
# Instala la customización de este repo en la máquina actual.
#
# Antes de tocar nada:
#   1. Revisa qué archivos son nuevos / cambiados / iguales (y compara los binds de hypr).
#   2. Pide confirmación.
#   3. Guarda en <repo>/backups/<fecha>/ una copia de todo lo que va a pisar
#      (más manifest.txt con symlinks y created.txt con lo que no existía).
# Para deshacer: ./revert.sh [fecha]
#
# Uso: ./install.sh [-n] [-y] [-p]
#   -n   solo revisión (no copia ni respalda nada)
#   -y   no pedir confirmación
#   -p   además: instala yay si falta, los paquetes de packages/deps.txt (lo que usa el repo),
#        opcionalmente todo pacman.txt + aur.txt (la PC de origen), y habilita NetworkManager,
#        bluetooth y sddm
set -euo pipefail
[ "$(id -u)" -ne 0 ] || { echo "Corré install.sh con tu usuario, no como root (usa sudo solo donde hace falta)."; exit 1; }
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "$REPO/lib.sh"

BACKUP="$REPO/backups/$(date +%Y%m%d-%H%M%S)"
PKG=0 YES=0
while getopts "nyp" opt; do
  case $opt in n) DRY=1 ;; y) YES=1 ;; p) PKG=1 ;; *) exit 1 ;; esac
done

# Lista de pares "tipo|origen en el repo|destino en la máquina" (d = carpeta, f = archivo)
PAIRS=()
for d in "${CONFIG_DIRS[@]}"; do PAIRS+=("d|$REPO/config/$d|$HOME/.config/$d"); done
for f in "${CONFIG_FILES[@]}"; do PAIRS+=("f|$REPO/config/$f|$HOME/.config/$f"); done
for f in "${HOME_FILES[@]}"; do PAIRS+=("f|$REPO/home/$f|$HOME/$f"); done
for d in "${HOME_DIRS[@]}"; do PAIRS+=("d|$REPO/home/$d|$HOME/$d"); done
for e in "${EXTRA_FILES[@]}"; do PAIRS+=("f|$REPO/${e##*|}|$HOME/${e%%|*}"); done
for e in "${EXTRA_DIRS[@]}"; do PAIRS+=("d|$REPO/${e##*|}|$HOME/${e%%|*}"); done
LW_PROFILE=$(librewolf_profile || true)
[ -n "$LW_PROFILE" ] && [ -d "$REPO/extra/librewolf-chrome" ] && PAIRS+=("d|$REPO/extra/librewolf-chrome|$LW_PROFILE/chrome")

# Archivos (rutas relativas) de una carpeta origen, separados por NUL
list_rel() { (cd "$1" && find . \( -type f -o -type l \) -printf '%P\0'); }
# Archivos con rutas absolutas a la home de la PC de origen: después de copiar, /home/<usuario>/ -> esta $HOME
HOMEPATH_FILES=("$HOME"/.local/share/themes/Matugen-{a,b}/gtk-{3,4}.0/gtk{,-dark}.css
                "$HOME/.config/gtk-3.0/bookmarks" "$HOME/.local/share/applications/librewolf.desktop"
                "$HOME/.config/ZapZap/ZapZap.conf" "$HOME/.config/hypr/colors.conf" "$HOME/.config/QtProject.conf")
is_homepath() { local f; for f in "${HOMEPATH_FILES[@]}"; do [ "$1" = "$f" ] && return 0; done; return 1; }
# estado de un archivo respecto al destino: new | same | changed | local (LOCAL_FILES: no se toca)
# En HOMEPATH_FILES, "same" también si solo difiere en /home/<usuario>/ (se reescribe al final)
state() {
  if is_local "$2"; then echo local
  elif [ ! -e "$2" ] && [ ! -L "$2" ]; then echo new
  elif cmp -s "$1" "$2" || { is_homepath "$2" && cmp -s <(sed -E "s#/home/[^/]+/#$HOME/#g" "$1") "$2"; }; then echo same
  else echo changed; fi
}

# ---------- 1. REVISIÓN ----------
review() {
  echo "== Revisión: repo vs. esta máquina =="
  local t_new=0 t_chg=0 t_same=0 pair kind src dst rel n c s st
  for pair in "${PAIRS[@]}"; do
    IFS='|' read -r kind src dst <<<"$pair"
    [ -e "$src" ] || continue
    n=0 c=0 s=0; local changed=() kept=()
    if [ "$kind" = d ]; then
      while IFS= read -r -d '' rel; do
        st=$(state "$src/$rel" "$dst/$rel")
        case $st in new) n=$((n+1));; same) s=$((s+1));; changed) c=$((c+1)); changed+=("$rel");; local) kept+=("$rel");; esac
      done < <(list_rel "$src")
    else
      st=$(state "$src" "$dst")
      case $st in new) n=1;; same) s=1;; changed) c=1; changed+=("$(basename "$dst")");; local) kept+=("$(basename "$dst")");; esac
    fi
    t_new=$((t_new+n)); t_chg=$((t_chg+c)); t_same=$((t_same+s))
    printf '  %-48s %3d nuevos  %3d cambiados  %3d iguales\n' "${dst/#"$HOME"/\~}" "$n" "$c" "$s"
    [ -L "$dst" ] && echo "      (es un symlink a $(readlink -f "$dst"): se reemplaza por una copia real, el original queda intacto)"
    local shown=0 f
    for f in "${changed[@]}"; do
      [ $shown -ge 12 ] && { echo "      ... y $((${#changed[@]}-12)) más"; break; }
      echo "      ~ $f"; shown=$((shown+1))
    done
    for f in "${kept[@]}"; do echo "      = $f (propio de esta máquina: no se toca)"; done
  done
  echo "  TOTAL: $t_new nuevos, $t_chg cambiados (se respaldan), $t_same iguales"
  local o
  for o in "${OBSOLETE_FILES[@]}"; do
    if [ -e "$HOME/$o" ] || [ -L "$HOME/$o" ]; then echo "  - ~/$o (obsoleto: se respalda y se borra)"; fi
  done
  review_binds
}

# Compara las líneas de bind de hypr (cualquier .lua/.conf que contenga "bind")
review_binds() {
  echo; echo "== Binds de hypr =="
  local src="$REPO/config/hypr" rel dst any=0 old new
  [ -d "$src" ] || { echo "  (el repo no tiene config/hypr)"; return; }
  while IFS= read -r -d '' rel; do
    grep -qiE 'bind' "$src/$rel" || continue
    any=1; dst="$HOME/.config/hypr/$rel"
    if [ ! -e "$dst" ]; then echo "  + $rel: archivo de binds nuevo (no existe en esta máquina)"; continue; fi
    norm() { grep -iE 'bind' "$1" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+/ /g' | sort -u; }
    old=$(comm -23 <(norm "$dst") <(norm "$src/$rel"))   # solo en tu config actual
    new=$(comm -13 <(norm "$dst") <(norm "$src/$rel"))   # solo en el repo
    if [ -z "$old$new" ]; then echo "  = $rel: binds idénticos"; continue; fi
    echo "  ~ $rel"
    [ -n "$old" ] && { echo "      Actuales que se PIERDEN (quedan en el backup):"; echo "$old" | head -40 | sed 's/^/        - /'; }
    [ -n "$new" ] && { echo "      Nuevos que se AGREGAN:"; echo "$new" | head -40 | sed 's/^/        + /'; }
  done < <(cd "$src" && find . \( -name '*.lua' -o -name '*.conf' \) -type f -printf '%P\0')
  [ $any -eq 0 ] && echo "  (no se encontraron archivos de binds en el repo)"
  return 0
}

# ---------- 2. BACKUP ----------
save() { # <ruta absoluta en ~> -> BACKUP/files/<ruta relativa a ~>
  local rel="${1#"$HOME"/}"
  mkdir -p "$BACKUP/files/$(dirname "$rel")"
  cp -a "$1" "$BACKUP/files/$rel"
}
backup() {
  mkdir -p "$BACKUP/files"; : > "$BACKUP/manifest.txt"; : > "$BACKUP/created.txt"
  local pair kind src dst rel
  for pair in "${PAIRS[@]}"; do
    IFS='|' read -r kind src dst <<<"$pair"
    [ -e "$src" ] || continue
    # Si el destino es un symlink (ej. ~/.config/hypr -> ~/dotfiles/...), se anota y se
    # reemplaza por una copia real, así la instalación nunca escribe dentro de ~/dotfiles.
    if [ -L "$dst" ]; then
      echo "symlink $dst -> $(readlink "$dst")" >> "$BACKUP/manifest.txt"
      local tgt; tgt="$(readlink -f "$dst")"; rm "$dst"; cp -a "$tgt" "$dst"
    fi
    if [ "$kind" = d ]; then
      while IFS= read -r -d '' rel; do
        case $(state "$src/$rel" "$dst/$rel") in
          changed) save "$dst/$rel" ;;
          new) echo "${dst#"$HOME"/}/$rel" >> "$BACKUP/created.txt" ;;
        esac
      done < <(list_rel "$src")
    else
      case $(state "$src" "$dst") in
        changed) save "$dst" ;;
        new) echo "${dst#"$HOME"/}" >> "$BACKUP/created.txt" ;;
      esac
    fi
  done
  local o
  for o in "${OBSOLETE_FILES[@]}"; do
    if [ -e "$HOME/$o" ] || [ -L "$HOME/$o" ]; then save "$HOME/$o"; fi
  done
  # dconf actual (tema GTK, íconos, cursor), para que revert.sh lo pueda restaurar
  command -v dconf >/dev/null && dconf dump "$DCONF_PATH" > "$BACKUP/dconf-interface.ini"
  # Copia de la revisión junto al backup
  review > "$BACKUP/review.txt" 2>&1
}

# ---------- flujo ----------
review
if [ "$DRY" -eq 1 ]; then echo; echo "(dry-run: no se respaldó ni instaló nada)"; exit 0; fi

if [ "$YES" -ne 1 ]; then
  [ -t 0 ] || { echo "Sin terminal interactiva: usá -y para continuar sin confirmar."; exit 1; }
  read -rp $'\n¿Respaldar y aplicar estos cambios? [s/N] ' ans
  [[ "$ans" =~ ^[sSyY]$ ]] || { echo "Cancelado, no se tocó nada."; exit 1; }
fi

backup
echo; echo "Backup guardado en: ${BACKUP/#"$HOME"/\~}"

if [ "$PKG" -eq 1 ]; then
  # -Syu: en Arch no se instala sin actualizar el sistema (partial upgrade)
  sudo pacman -Syu --needed git base-devel || echo "!! falló pacman -Syu"
  if ! command -v yay >/dev/null; then
    tmp=$(mktemp -d)
    git clone --depth 1 https://aur.archlinux.org/yay-bin.git "$tmp/yay-bin" && (cd "$tmp/yay-bin" && makepkg -si --noconfirm)
    rm -rf "$tmp"
  fi
  # 1) Lo que necesitan las configs y scripts del repo (repos oficiales + AUR)
  read -ra deps <<<"$(sed 's/#.*//' "$REPO/packages/deps.txt" | tr '\n' ' ')"
  yay -S --needed "${deps[@]}" || echo "!! falló la instalación de packages/deps.txt"
  # 2) Todo lo de la PC de origen: kernel, drivers y apps personales incluidos. Por eso pregunta (con -y no).
  #    Uno que ya no exista no frena al resto: pacman solo recibe los que están en los repos y AUR va de a uno.
  ans=n; [ "$YES" -eq 1 ] || read -rp "¿Instalar también TODO packages/pacman.txt + aur.txt (PC de origen: drivers, kernel, apps personales)? [s/N] " ans
  if [[ "$ans" =~ ^[sSyY]$ ]]; then
    comm -12 <(sort -u "$REPO/packages/pacman.txt") <(pacman -Slq | sort -u) | sudo pacman -S --needed - || true
    missing=$(comm -23 <(sort -u "$REPO/packages/pacman.txt") <(pacman -Slq | sort -u) | tr '\n' ' ')
    [ -z "$missing" ] || echo "!! no están en los repos (se saltearon): $missing"
    failed=()
    while IFS= read -r p; do
      [ -n "$p" ] && { yay -S --needed --noconfirm "$p" </dev/null || failed+=("$p"); }
    done < "$REPO/packages/aur.txt"
    [ ${#failed[@]} -eq 0 ] || echo "!! no se pudieron instalar de AUR: ${failed[*]}"
  fi
  # Servicios del sistema que usa el escritorio (sddm solo si no hay otro display manager)
  svc=(NetworkManager.service bluetooth.service)
  [ -e /etc/systemd/system/display-manager.service ] || svc+=(sddm.service)
  if sudo systemctl enable "${svc[@]}"; then echo "ok    habilitados: ${svc[*]}"; fi
fi

# Monitores / scale (zoom): ~/.config/hypr/monitors.lua es propio de cada máquina y nunca se pisa.
# Si no existe, se genera con los monitores y el scale que esta máquina tiene AHORA
# (antes de copiar, porque Hyprland recarga apenas cambia hyprland.lua).
MON="$HOME/.config/hypr/monitors.lua"
if [ ! -e "$MON" ]; then
  mkdir -p "$(dirname "$MON")"
  {
    echo "-- Monitores de ESTA máquina (resolución, posición y scale/zoom)."
    echo "-- No se sincroniza: update.sh no lo copia al repo e install.sh no lo pisa."
    echo "-- See https://wiki.hypr.land/Configuring/Basics/Monitors/"
    echo
    if command -v hyprctl >/dev/null && command -v jq >/dev/null && hyprctl monitors -j >/dev/null 2>&1; then
      echo "-- Generado por install.sh el $(date +%F) a partir de 'hyprctl monitors'"
      hyprctl monitors -j | jq -r '.[] | "hl.monitor({\n    output   = \"\(.name)\",\n    mode     = \"\(.width)x\(.height)@\(.refreshRate * 1000 | round / 1000)\",\n    position = \"\(.x)x\(.y)\",\n    scale    = \(.scale),\n})\n"'
    fi
    echo "-- Cualquier otro monitor"
    printf 'hl.monitor({\n    output   = "",\n    mode     = "preferred",\n    position = "auto",\n    scale    = "auto",\n})\n'
  } > "$MON"
  echo "${MON#"$HOME"/}" >> "$BACKUP/created.txt"
  echo "ok    creado ${MON/#"$HOME"/\~} (editá ahí el scale de esta máquina)"
fi

# LOCAL_FILES que ya existen: se apartan antes de copiar y se reponen si la copia los cambió
# (si quedaron iguales no se tocan, así se conserva el hardlink de waybar/config a su variante)
KEEP="$BACKUP/local"
for f in "${LOCAL_FILES[@]}"; do
  is_local "$HOME/.config/$f" || continue
  mkdir -p "$KEEP/$(dirname "$f")"; cp -a "$HOME/.config/$f" "$KEEP/$f"
done

# El .gitconfig del repo no trae [user] (repo público): incluye ~/.gitconfig.local.
# Si falta, se arma con la identidad del ~/.gitconfig actual antes de pisarlo.
GLOCAL="$HOME/.gitconfig.local"
if [ ! -e "$GLOCAL" ] && [ -f "$HOME/.gitconfig" ]; then
  for k in user.name user.email; do
    v=$(git config -f "$HOME/.gitconfig" "$k" || true)
    if [ -n "$v" ]; then git config -f "$GLOCAL" "$k" "$v"; fi
  done
  if [ -e "$GLOCAL" ]; then echo "${GLOCAL#"$HOME"/}" >> "$BACKUP/created.txt"; echo "ok    ~/.gitconfig.local (user.name/email)"; fi
fi

# Historial de qalculate / Qt (HISTORY_KEYS): el repo no lo tiene, así que se aparta y se repone
HKEEP="$BACKUP/history"
for e in "${HISTORY_KEYS[@]}"; do
  f="$HOME/.config/${e%%|*}"
  if [ -f "$f" ]; then mkdir -p "$HKEEP"; grep -E "${e#*|}" "$f" > "$HKEEP/$(tr / _ <<<"${e%%|*}")" || true; fi
done

for pair in "${PAIRS[@]}"; do
  IFS='|' read -r kind src dst <<<"$pair"
  if [ "$kind" = d ]; then copy_tree "$src" "$dst"; else copy_file "$src" "$dst"; fi
done

# Obsoletos (ya respaldados en backup())
for o in "${OBSOLETE_FILES[@]}"; do
  if [ -e "$HOME/$o" ] || [ -L "$HOME/$o" ]; then rm -f "$HOME/$o" && echo "rm    ~/$o (obsoleto)"; fi
done

# waybar: en el repo style.css es un symlink a style/<variante>. tar -h lo copia como archivo, y eso rompía el
# enlace de la máquina (editar la variante dejaba de cambiar la barra): se rehace como symlink (igual que SUPER+CTRL+B)
if v=$(readlink "$REPO/config/waybar/style.css") && [ -e "$HOME/.config/waybar/$v" ]; then
  ln -sfn "$v" "$HOME/.config/waybar/style.css"
fi

for f in "${LOCAL_FILES[@]}"; do
  [ -e "$KEEP/$f" ] || [ -L "$KEEP/$f" ] || continue
  cmp -s "$KEEP/$f" "$HOME/.config/$f" && continue
  rm -f "$HOME/.config/$f"; cp -a "$KEEP/$f" "$HOME/.config/$f"
  echo "keep  ~/.config/$f (propio de esta máquina)"
done

# Tema GTK / íconos / cursor / fuentes
if [ -f "$REPO/extra/dconf-interface.ini" ] && command -v dconf >/dev/null; then
  dconf load "$DCONF_PATH" < "$REPO/extra/dconf-interface.ini" && echo "ok    dconf $DCONF_PATH"
fi

# matugen escribe los temas de LibreWolf en un perfil concreto: apuntarlo al perfil de esta máquina
if [ -n "$LW_PROFILE" ] && [ -f "$HOME/.config/matugen/config.toml" ]; then
  sed -i -E "s#~/(\.librewolf|\.config/librewolf/librewolf)/[^/']+/chrome#~/${LW_PROFILE#"$HOME"/}/chrome#" \
    "$HOME/.config/matugen/config.toml"
fi

# Rutas absolutas a la home de la PC de origen (HOMEPATH_FILES): apuntarlas a esta home.
# shortcut: con una HOME más profunda que /home/<usuario> repetir el sed la anida.
sed -i -E "s#/home/[^/]+/#$HOME/#g" "${HOMEPATH_FILES[@]}" 2>/dev/null || true

# Historial apartado (después del sed: es de esta máquina, sus rutas no se tocan)
for e in "${HISTORY_KEYS[@]}"; do
  f="$HOME/.config/${e%%|*}" h="$HKEEP/$(tr / _ <<<"${e%%|*}")"
  [ -s "$h" ] && [ -f "$f" ] || continue
  # van después del primer encabezado ([General] / [FileDialog]), donde las guardan las apps
  sed -i "0,/^\[/{/^\[/r $h
}" "$f" && echo "keep  historial de ~/.config/${e%%|*}"
done

# Nemo: el override solo cambia Exec (env -u GIO_USE_VFS: si lo abre el portal, Borrar no hace nada).
# Se rehace desde el .desktop del sistema para que coincida con la versión de nemo de esta máquina.
NEMO_SYS=/usr/share/applications/nemo.desktop NEMO_USR="$HOME/.local/share/applications/nemo.desktop"
if [ -f "$NEMO_SYS" ] && [ -f "$NEMO_USR" ]; then
  sed -E 's/^Exec=nemo( |$)/Exec=env -u GIO_USE_VFS nemo\1/' "$NEMO_SYS" > "$NEMO_USR" && echo "ok    nemo.desktop"
fi

# Temas que se eligen en archivos que NO se sincronizan (perfil del navegador, o configs con tokens):
# se escribe solo esa clave, con backup, y solo si la app está instalada.
if [ -n "$LW_PROFILE" ] && ! grep -qs 'legacyUserProfileCustomizations.stylesheets", true' "$LW_PROFILE/prefs.js" "$LW_PROFILE/user.js"; then
  # LibreWolf: userChrome.css / userContent.css solo se cargan con esta pref
  if [ -f "$LW_PROFILE/user.js" ]; then save "$LW_PROFILE/user.js"; else echo "${LW_PROFILE#"$HOME"/}/user.js" >> "$BACKUP/created.txt"; fi
  echo 'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);' >> "$LW_PROFILE/user.js"
  echo "ok    librewolf: user.js (habilita userChrome.css)"
fi
TCFG="$HOME/.config/tidal-hifi/config.json"   # tiene el token de ListenBrainz
if command -v tidal-hifi >/dev/null && command -v jq >/dev/null; then
  if [ ! -e "$TCFG" ]; then
    echo '{"theme": "matugen.css"}' > "$TCFG"; echo "${TCFG#"$HOME"/}" >> "$BACKUP/created.txt"; echo "ok    tidal-hifi: tema matugen"
  elif [ "$(jq -r '.theme // ""' "$TCFG")" != matugen.css ]; then
    save "$TCFG"; jq '.theme = "matugen.css"' "$TCFG" > "$TCFG.tmp" && mv "$TCFG.tmp" "$TCFG" && echo "ok    tidal-hifi: tema matugen"
  fi
fi
PCFG="$HOME/.local/share/PrismLauncher/prismlauncher.cfg"   # tiene tokens (Modrinth, proxy)
if command -v prismlauncher >/dev/null && ! grep -qsx 'ApplicationTheme=matugen' "$PCFG"; then
  if [ -f "$PCFG" ]; then
    save "$PCFG"
    if grep -q '^ApplicationTheme=' "$PCFG"; then sed -i 's/^ApplicationTheme=.*/ApplicationTheme=matugen/' "$PCFG"
    else sed -i '/^\[General\]/a ApplicationTheme=matugen' "$PCFG"; fi
  else
    mkdir -p "$(dirname "$PCFG")"; printf '[General]\nApplicationTheme=matugen\n' > "$PCFG"; echo "${PCFG#"$HOME"/}" >> "$BACKUP/created.txt"
  fi
  echo "ok    prismlauncher: tema matugen"
fi

# Hyprland lee el wallpaper actual de ~/.config/hypr/current_wallpaper.
# Solo se crea si falta (o está roto): no pisar el fondo que ya eligió esta máquina.
CUR_WP="$HOME/.config/hypr/current_wallpaper"
if [ ! -e "$CUR_WP" ]; then
  wp="$HOME/Pictures/Wallpapers/Set/pacman-ghosts.png"
  [ -e "$wp" ] || wp="$(find "$HOME/Pictures/Wallpapers" -type f 2>/dev/null | head -1)"
  if [ -n "$wp" ]; then
    [ -L "$CUR_WP" ] || echo "${CUR_WP#"$HOME"/}" >> "$BACKUP/created.txt"
    ln -sfn "$wp" "$CUR_WP"
  fi
fi

# Archivos del sistema (extra/system/<ruta>): solo los que faltan o cambiaron, con sudo
sys_todo=()
for f in "${SYSTEM_FILES[@]}"; do
  [ -f "$REPO/extra/system$f" ] && ! cmp -s "$REPO/extra/system$f" "$f" && sys_todo+=("$f")
done
if [ ${#sys_todo[@]} -gt 0 ]; then
  echo "Archivos del sistema para instalar (necesitan sudo):"; printf '  %s\n' "${sys_todo[@]}"
  ans=s; [ "$YES" -eq 1 ] || read -rp "¿Instalarlos? [s/N] " ans
  if [[ "$ans" =~ ^[sSyY]$ ]]; then
    for f in "${sys_todo[@]}"; do
      # Backup en <backup>/system/<ruta> (fuera de files/, que revert.sh copia a la home)
      if [ -f "$f" ]; then mkdir -p "$BACKUP/system$(dirname "$f")" && cp -p "$f" "$BACKUP/system$f"
      else echo "$f" >> "$BACKUP/system-created.txt"; fi
      sudo install -Dm644 "$REPO/extra/system$f" "$f" && echo "ok    $f"
    done
    case " ${sys_todo[*]} " in *udev/rules.d*) sudo udevadm control --reload && sudo udevadm trigger ;; esac
  fi
fi

# tidal-hifi: aplicar el patch del app.asar (si tidal-hifi está instalado y todavía no lo tiene).
# Después lo re-aplica solo el hook de pacman en cada actualización.
TIDAL_ASAR=/opt/tidal-hifi/resources/app.asar
TIDAL_PATCH=/usr/local/lib/tidal-hifi-userscripts/patch-asar.py
if [ -f "$TIDAL_ASAR" ] && [ -f "$TIDAL_PATCH" ] && ! grep -q "tidal-hifi-userscripts-loader" "$TIDAL_ASAR"; then
  ans=s; [ "$YES" -eq 1 ] || read -rp "¿Parchear tidal-hifi para que cargue los userscripts (flechas)? [s/N] " ans
  [[ "$ans" =~ ^[sSyY]$ ]] && sudo /usr/bin/python3 "$TIDAL_PATCH" "$TIDAL_ASAR"
fi

# Spotify: Spicetify con el tema Matugen (sigue el fondo). setup.sh crea config-xpui.ini (propio de cada
# máquina), da permisos en /opt/spotify con sudo y aplica; después lo re-aplica el hook de pacman en cada
# actualización de Spotify. Necesita que Spotify se haya abierto una vez (~/.config/spotify/prefs).
SPICE_SETUP="$HOME/.config/spicetify/setup.sh"
if command -v spicetify >/dev/null && [ -d /opt/spotify/Apps ] && [ -f "$SPICE_SETUP" ]; then
  if [ ! -f "$HOME/.config/spotify/prefs" ]; then
    echo "skip  spicetify: abrí Spotify una vez y corré ~/.config/spicetify/setup.sh"
  elif [ -f /opt/spotify/Apps/xpui.spa ] \
       || ! grep -qsE '^current_theme *= *Matugen' "$HOME/.config/spicetify/config-xpui.ini"; then
    ans=s; [ "$YES" -eq 1 ] || read -rp "¿Aplicar Spicetify a Spotify (tema Matugen)? [s/N] " ans
    if [[ "$ans" =~ ^[sSyY]$ ]]; then bash "$SPICE_SETUP" || echo "spicetify: falló setup.sh"; fi
  fi
fi

# Servicios de usuario (autoscroll): habilitarlos si vinieron en el repo
if [ -f "$HOME/.config/systemd/user/autoscroll.service" ] && command -v systemctl >/dev/null; then
  systemctl --user daemon-reload || true
  # anotarlo si no estaba habilitado, así revert.sh lo deshabilita
  systemctl --user is-enabled -q autoscroll.service 2>/dev/null || echo autoscroll.service >> "$BACKUP/enabled.txt"
  systemctl --user enable --now autoscroll.service && echo "ok    autoscroll.service"
fi

chmod +x "$HOME"/.local/bin/wivrn-dashboard-avahi 2>/dev/null || true
chmod +x "$HOME"/.config/hypr/scripts/* \
         "$HOME"/.config/rofi/*.sh "$HOME"/.config/viegphunt/*.sh "$HOME"/.config/steam-theme/*.sh \
         "$HOME"/.config/matugen/scripts/*.sh "$HOME"/.config/waybar/scripts/* \
         "$HOME"/.config/spicetify/*.sh 2>/dev/null || true

echo "Listo. Para deshacer: $REPO/revert.sh $(basename "$BACKUP")"
echo "Recargá: hyprctl reload; reiniciá waybar. Para instalar paquetes: ./install.sh -p"
