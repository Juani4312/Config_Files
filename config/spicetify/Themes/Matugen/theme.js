// Tema Matugen de Spicetify: recarga los colores en vivo.
// Al cambiar el fondo (SUPER+W), matugen escribe color.ini y su post_hook corre `spicetify refresh`,
// que reescribe colors.css / user.css dentro de /opt/spotify/Apps/xpui. Spotify no relee esos
// archivos solo, así que acá se los vuelve a pedir cada pocos segundos y, si cambiaron, se
// re-enlazan los <link> (sin recargar la página: la música y la vista no se tocan).
(function matugenLive() {
  const FILES = ["colors.css", "user.css"];
  const INTERVAL_MS = 2500;
  const last = {};

  const linkFor = (file) =>
    [...document.querySelectorAll('link[rel="stylesheet"]')].find((l) => {
      try {
        return new URL(l.href).pathname.endsWith("/" + file);
      } catch (e) {
        return false;
      }
    });

  async function check() {
    if (document.hidden) return;
    for (const file of FILES) {
      let text;
      try {
        const r = await fetch(`${file}?t=${Date.now()}`, { cache: "no-store" });
        if (!r.ok) continue;
        text = await r.text();
      } catch (e) {
        continue;
      }
      if (last[file] !== undefined && last[file] !== text) {
        const link = linkFor(file);
        if (link) {
          const url = new URL(link.href);
          url.searchParams.set("t", Date.now());
          link.href = url.toString();
        }
      }
      last[file] = text;
    }
  }

  setInterval(check, INTERVAL_MS);
  document.addEventListener("visibilitychange", check);
  check();
})();
