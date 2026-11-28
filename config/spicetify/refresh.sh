#!/usr/bin/env bash
# post_hook de matugen ([templates.spicetify]): pasa el color.ini nuevo a Spotify.
# `spicetify refresh` reescribe colors.css/user.css en /opt/spotify/Apps/xpui y theme.js del tema
# los recarga en Spotify sin reiniciarlo. Si Spicetify no está instalado o Spotify no está
# parcheado (recién actualizado: lo arregla el hook de pacman), no hace nada.
command -v spicetify >/dev/null || exit 0
[ -d /opt/spotify/Apps/xpui ] && [ -w /opt/spotify/Apps/xpui ] || exit 0
setsid -f spicetify -q -n refresh >/dev/null 2>&1 </dev/null
exit 0
