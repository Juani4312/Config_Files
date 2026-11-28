#!/usr/bin/env bash
# Spicetify necesita escribir en /opt/spotify (extrae y parchea Apps/xpui.spa). Corre como root:
#   - desde el hook de pacman /etc/pacman.d/hooks/spicetify-matugen.hook, cada vez que se instala o
#     actualiza spotify (la actualización deja todo de nuevo como root y Spotify sin parchear);
#   - desde ~/.config/spicetify/setup.sh (install.sh), la primera vez.
# En vez del `chmod a+wr` de la documentación de Spicetify, da permiso (ACL) solo a los usuarios que
# usan Spicetify (los que tienen ~/.config/spicetify/config-xpui.ini) y re-aplica Spicetify como cada uno.
set -u
SPOTIFY=/opt/spotify
[ -d "$SPOTIFY/Apps" ] || exit 0
SPICETIFY=$(command -v spicetify) || exit 0

for cfg in /home/*/.config/spicetify/config-xpui.ini; do
  [ -f "$cfg" ] || continue
  u=$(stat -c %U "$cfg")
  [ "$u" = root ] && continue
  setfacl -m "u:$u:rwx" "$SPOTIFY" && setfacl -R -m "u:$u:rwX" "$SPOTIFY/Apps" || {
    echo "spicetify-matugen: no pude dar permisos a $u en $SPOTIFY" >&2; continue; }
  # Spotify de fábrica (xpui.spa sin extraer): backup nuevo + apply. Si ya está parcheado, nada.
  # -n: sin reiniciar Spotify (los cambios se ven la próxima vez que se abra).
  # (Spicetify se niega a correr como root, y el entorno de pacman no es el del usuario: HOME explícito)
  if [ -f "$SPOTIFY/Apps/xpui.spa" ]; then
    home=$(getent passwd "$u" | cut -d: -f6)
    runuser -u "$u" -- env -i HOME="$home" USER="$u" PATH=/usr/local/bin:/usr/bin:/bin \
      "$SPICETIFY" -q -n backup apply >/dev/null 2>&1 \
      && echo "spicetify-matugen: Spotify parcheado para $u" \
      || echo "spicetify-matugen: falló 'spicetify backup apply' para $u: corrélo a mano" >&2
  fi
done
exit 0
