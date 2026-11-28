#!/usr/bin/env python3
"""Audio de la waybar: mezclador de apps y dispositivos (click izquierdo en el
volumen / en el micrófono; el click derecho los mutea, eso está en la config).

  audio-popup.py mixer     apps que están sonando: volumen, mute y a qué salida va
                           cada una (+ volumen general y salida por defecto arriba)
  audio-popup.py devices   salidas y entradas: volumen, mute, cuál es la de por
                           defecto y un medidor de nivel en cada entrada

Es una sola tarjeta con dos pestañas (Tab / 1 / 2 cambian). Baja desde la esquina de
arriba a la derecha, debajo de los botones, en el monitor del mouse. La capa cubre la
pantalla (transparente) para que un click afuera la cierre; también se cierra con Esc
o si el mouse se aleja un momento (después de haber estado adentro).

Toggle: el mismo modo otra vez la cierra; el otro modo cambia de pestaña (señales
USR1 = mixer, USR2 = devices). pid + pestaña en $XDG_RUNTIME_DIR/waybar-audio/popup.pid.

Todo va por pactl (pipewire-pulse): `pactl subscribe` avisa los cambios y se relee en
un hilo; las órdenes también salen de un hilo, así la ventana nunca se traba.
Elegir la salida de una app = move-sink-input (WirePlumber la recuerda por app).
Elegir la salida/entrada por defecto NO mueve las apps que tienen una salida elegida.

Nombres: "UMC204HD 192k Line A" se muestra "Line A" con la placa abajo. Nombres e
íconos propios en ~/.config/waybar/audio-names.json (clave = node name de pactl):
  {"alsa_output.usb-...Line1__sink": {"name": "Speakers", "icon": "speaker"},
   "alsa_output.usb-...Line2__sink": {"name": "Headphones", "icon": "headphones"}}
  icon: speaker | headphones | hdmi | mic | headset

Pruebas sin tocar la pantalla ni el audio:
  AUDIO_POPUP_SHOT=/ruta.png audio-popup.py mixer|devices   dibuja la tarjeta fuera de
      pantalla con los datos reales, la guarda y sale (las órdenes no se mandan).
      AUDIO_POPUP_REVEAL=1 abre la lista de salidas de la primera fila.
  AUDIO_POPUP_TEST=<s>   en pantalla, sin teclado ni mouse, se cierra sola.
Colores: ~/.config/waybar/colors.css (matugen), se recargan en vivo con Super+W.
"""

import array
import ctypes
import json
import math
import os
import queue
import re
import signal
import socket
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

try:                                    # GLib >= 2.86: DesktopAppInfo vive en GioUnix
    gi.require_version("GioUnix", "2.0")
    from gi.repository import GioUnix  # noqa: E402
    DesktopAppInfo = GioUnix.DesktopAppInfo
except (ImportError, ValueError):
    DesktopAppInfo = Gio.DesktopAppInfo

try:                                    # PyGObject >= 3.52
    gi.require_version("GLibUnix", "2.0")
    from gi.repository import GLibUnix  # noqa: E402
    unix_signal_add = GLibUnix.signal_add
except (ImportError, ValueError):
    unix_signal_add = GLib.unix_signal_add

RUN = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "waybar-audio")
PIDFILE = os.path.join(RUN, "popup.pid")
COLORS = os.path.expanduser("~/.config/waybar/colors.css")
NAMES = os.path.expanduser("~/.config/waybar/audio-names.json")
HYPR_SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "hypr",
                         os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket.sock")
HERE = os.path.dirname(os.path.realpath(__file__))
TOP, RIGHT = 44, 14   # esquina de la tarjeta (debajo de la barra, a la derecha)
# margen CSS de la tarjeta = lugar para la sombra: tiene que entrar ENTERA, si no GTK la
# corta en seco en el borde y queda un rectángulo oscuro. A la derecha alcanza con llegar
# al borde de la pantalla (TOP - M_TOP - 10 >= 0 por la animación de entrada).
M_TOP, M_RIGHT, M_BOTTOM, M_LEFT = 24, RIGHT, 28, 28
WIDTH = 380           # ancho visible de la tarjeta (sin la sombra)
ICON = 32             # columna de íconos (y del botón de mute, alineado debajo)
AWAY_CLOSE = 0.7      # s con el mouse lejos -> se cierra
ZONE_PAD = 16
VOL_HOLD = 0.5        # s tras mover un slider en que se ignora lo que diga pactl
WHEEL_STEP = 5        # % por paso de rueda sobre un slider (como en la barra)
LIST_MAX = 400        # alto máximo de cada lista antes de scrollear
VIEWS = ("mixer", "devices")

I_VOL = ("\U000f075f", "\U000f057f", "\U000f0580", "\U000f057e")   # 󰝟 󰕿 󰖀 󰕾
I_MUTED = "\U000f0581"                                              # 󰖁
I_MIC, I_MIC_OFF = "\U000f036c", "\U000f036d"                       # 󰍬 󰍭
I_KIND = {"speaker": "\U000f04c3", "headphones": "\U000f02cb",       # 󰓃 󰋋
          "hdmi": "\U000f0379", "mic": "\U000f036c",                 # 󰍹 󰍬
          "headset": "\U000f02ce"}                                   # 󰋎
I_CHECK = "\U000f012c"                                              # 󰄬
I_DOWN = "\U000f0140"                                               # 󰅀
I_COG = "\U000f0493"                                                # 󰒓
# media.name que no dicen nada (mejor no mostrarlos debajo del nombre de la app)
GENERIC_MEDIA = {"playback", "playback stream", "audio stream", "audiostream", "audio",
                 "output", "simple dsp", "sound", "stream", "pcm playback"}

CSS = """
@import url("file://@@COLORS@@");
* {
    font-family: "JetBrainsMono Nerd Font Propo";
    text-shadow: none;
    -gtk-icon-shadow: none;
}
window { background-color: transparent; }
stack, scrolledwindow, viewport { background-color: transparent; border: none; }
#card {
    background-color: @surface_container;
    border: 1px solid alpha(@primary, 0.22);
    border-radius: 24px;
    padding: 14px 14px 12px 14px;
    color: @on_surface;
    box-shadow: 0 0 10px 0 alpha(@shadow, 0.6);   /* como el centro de notificaciones */
    margin: @@MARGIN@@;
}
button {
    min-width: 0;
    min-height: 0;
    padding: 4px 8px;
    border: none;
    border-radius: 10px;
    background-image: none;
    background-color: transparent;
    box-shadow: inset 0 0 0 1px alpha(@primary, 0);
    color: @on_surface;
    outline: none;
    transition: color 0.2s ease, background-color 0.2s ease, box-shadow 0.25s ease;
}
button:hover {
    color: @primary;
    background-color: alpha(@primary, 0.12);
    box-shadow: inset 0 0 0 1px alpha(@primary, 0.25);
}
button:active { background-color: alpha(@primary, 0.22); }
button:disabled { color: @outline; }

/* pestañas */
.tab { color: @outline; font-weight: bold; padding: 5px 14px 5px 12px; border-radius: 12px; }
.tab-ico { min-width: 18px; }
.tab.sel {
    color: @primary;
    background-color: alpha(@primary, 0.14);
    box-shadow: inset 0 0 0 1px alpha(@primary, 0.30);
}
#cog { color: @outline; font-size: 115%; padding: 4px 9px; }
#cog:hover { color: @primary; }

.section { color: @outline; font-size: 78%; font-weight: bold; margin: 6px 6px 0 6px; }
#hr { background-color: alpha(@outline, 0.18); min-height: 1px; margin: 2px 6px; }
#empty { color: @outline; font-style: italic; font-size: 90%; padding: 10px 6px 4px 6px; }

/* filas */
.row { padding: 6px; border-radius: 16px; }
.row-name { font-weight: bold; }
.row-sub  { color: @outline; font-size: 85%; }
.row.paused .row-name, .row.paused .app-ico { opacity: 0.55; }
.app-ico { color: @secondary; font-size: 130%; }
.dev-ico {
    min-width: 32px;
    min-height: 32px;
    border-radius: 16px;
    background-color: alpha(@primary, 0.10);
    color: @secondary;
    font-size: 120%;
}
.row.current .dev-ico { background-color: @primary; color: @on_primary; }
.row.current .row-name { color: @primary; }
.check { color: @primary; font-size: 110%; }
.pick { padding: 0; border-radius: 16px; }
.pick:hover .dev-ico { background-color: alpha(@primary, 0.22); color: @primary; }
.row.current .pick:hover .dev-ico { background-color: @primary_fixed_dim; color: @on_primary; }

/* botón de salida de cada app + lista que se despliega */
.out {
    color: @on_surface_variant;
    font-size: 88%;
    padding: 3px 8px;
    border-radius: 10px;
    box-shadow: inset 0 0 0 1px alpha(@outline, 0.25);
}
.out.open { color: @primary; box-shadow: inset 0 0 0 1px alpha(@primary, 0.45); }
.out-chev { color: @outline; font-size: 85%; }
.opts {
    margin: 4px 0 2px 38px;
    padding: 4px;
    border-radius: 14px;
    background-color: alpha(@on_surface, 0.04);
}
.opt { font-size: 92%; padding: 5px 10px; color: @on_surface_variant; }
.opt .row-sub { font-size: 80%; }
.opt.current { color: @primary; background-color: alpha(@primary, 0.10); }
.opt-ico { min-width: 20px; }

/* volumen */
.mute { padding: 2px 0; font-size: 115%; color: @secondary; }
.vc.muted .mute { color: @outline; }
.pct { color: @outline; font-size: 85%; font-weight: bold; }
scale { padding: 6px 0; margin: 0; }
scale trough {
    min-height: 4px;
    border: none;
    border-radius: 4px;
    background-image: none;
    background-color: alpha(@on_surface, 0.14);
    box-shadow: none;
}
scale highlight {
    border: none;
    border-radius: 4px;
    background-image: none;
    background-color: @primary;
}
scale slider {
    min-width: 12px;
    min-height: 12px;
    margin: -4px;
    border: none;
    border-radius: 6px;
    background-image: none;
    background-color: @primary;
    box-shadow: 0 0 0 0 alpha(@primary, 0);
    transition: box-shadow 0.2s ease;
}
scale:hover slider { box-shadow: 0 0 0 4px alpha(@primary, 0.18); }
.vc.muted scale highlight { background-color: alpha(@outline, 0.55); }
.vc.muted scale slider { background-color: @outline; }
"""


def css_data():
    margin = f"{M_TOP}px {M_RIGHT}px {M_BOTTOM}px {M_LEFT}px"
    return CSS.replace("@@COLORS@@", COLORS).replace("@@MARGIN@@", margin).encode()


def _pdeathsig():
    try:
        ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)   # PR_SET_PDEATHSIG
    except Exception:
        pass


def hypr(cmd):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        s.connect(HYPR_SOCK)
        s.sendall(f"j/{cmd}".encode())
        buf = b""
        while chunk := s.recv(65536):
            buf += chunk
    return json.loads(buf)


# ---- datos (pactl) ----------------------------------------------------------
def pactl_json(*args):
    try:
        out = subprocess.run(["pactl", "-f", "json", *args], capture_output=True,
                             text=True, timeout=3).stdout
        return json.loads(out or "null")
    except Exception:
        return None


def vol_pct(o):
    vals = [c.get("value") for c in (o.get("volume") or {}).values() if isinstance(c, dict)]
    vals = [v for v in vals if isinstance(v, (int, float))]
    return round(max(vals) / 65536 * 100) if vals else 0


def load_names():
    try:
        with open(NAMES) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def dev_info(d, source, names):
    p = d.get("properties") or {}
    name = d.get("name", "")
    desc = d.get("description") or name
    card = p.get("device.description") or p.get("alsa.card_name") or ""
    m = re.search(r"\[([^\]]+)\]\s*$", desc)          # HDMI: "... [LG ULTRAGEAR]"
    if m:
        label, sub = m.group(1), card
    elif card and desc.startswith(card) and len(desc) > len(card):
        label, sub = desc[len(card):].strip(), card     # "UMC204HD 192k" + "Line A"
    else:
        label, sub = desc, (card if card != desc else "")
    ports = {pt.get("name"): (pt.get("type") or "").lower() for pt in d.get("ports") or []}
    ptype = ports.get(d.get("active_port"), "")
    bt = name.startswith("bluez") or p.get("device.bus") == "bluetooth"
    if bt and not sub:
        sub = "Bluetooth"
    if source:
        kind = "headset" if (ptype == "headset" or bt) else "mic"
    elif ptype in ("hdmi", "displayport"):
        kind = "hdmi"
    elif ptype in ("headphones", "headset") or bt:
        kind = "headphones"
    else:
        kind = "speaker"
    o = names.get(name) or {}
    if isinstance(o, str):
        o = {"name": o}
    if isinstance(o, dict):
        label = o.get("name") or label
        if o.get("icon") in I_KIND:
            kind = o["icon"]
    return {"name": name, "index": d.get("index"), "label": label, "sub": sub,
            "kind": kind, "vol": vol_pct(d), "mute": bool(d.get("mute"))}


def keep_source(s):
    p = s.get("properties") or {}
    if p.get("device.class") == "monitor" or s.get("name", "").endswith(".monitor"):
        return False
    return "Virtual" not in (p.get("media.class") or "")   # p. ej. el audio de Vesktop al compartir


def app_info(si):
    p = si.get("properties") or {}
    name = p.get("application.name") or p.get("media.name") or "Unknown"
    m = re.match(r"PipeWire ALSA \[(.+)\]$", name)
    if m:
        name = m.group(1)
    media = (p.get("media.name") or "").strip()
    if media.lower() in GENERIC_MEDIA or media == name:
        media = ""
    return {"index": si["index"], "sink": si.get("sink"), "name": name, "media": media,
            "vol": vol_pct(si), "mute": bool(si.get("mute")),
            "corked": bool(si.get("corked")), "props": p}


def snapshot():
    info = pactl_json("info") or {}
    names = load_names()
    order = lambda d: (d["sub"].lower(), d["label"].lower())    # placa, después "Line A" < "Line B"
    sinks = sorted((dev_info(s, False, names) for s in pactl_json("list", "sinks") or []),
                   key=order)
    sources = sorted((dev_info(s, True, names) for s in pactl_json("list", "sources") or []
                      if keep_source(s)), key=order)
    apps = [app_info(si) for si in pactl_json("list", "sink-inputs") or []
            if isinstance(si.get("index"), int)]
    return {"default_sink": info.get("default_sink_name") or "",
            "default_source": info.get("default_source_name") or "",
            "sinks": sinks, "sources": sources, "apps": apps}


class Backend:
    """Lee (pactl subscribe -> snapshot en un hilo) y manda órdenes (otro hilo, en
    orden; de los cambios de volumen seguidos al mismo destino solo va el último)."""

    def __init__(self, on_snapshot):
        self.on_snapshot = on_snapshot
        self.cmds = queue.Queue()
        self.latest = {}
        self.seq = 0
        self.want = threading.Event()
        self.cmd_thread = threading.Thread(target=self._cmd_loop, daemon=True)
        self.cmd_thread.start()
        threading.Thread(target=self._read_loop, daemon=True).start()
        threading.Thread(target=self._subscribe_loop, daemon=True).start()

    def run(self, *args):
        self.seq += 1
        if args[0].endswith("-volume"):
            self.latest[(args[0], args[1])] = self.seq
        self.cmds.put((self.seq, args))

    def close(self):
        self.cmds.put(None)                 # que salga lo que quedó en la cola
        self.cmd_thread.join(timeout=3)

    def refresh(self):
        self.want.set()

    def _cmd_loop(self):
        while True:
            item = self.cmds.get()
            if item is None:
                return
            seq, args = item
            if args[0].endswith("-volume") and self.latest.get((args[0], args[1])) != seq:
                continue                    # ya hay uno más nuevo en la cola
            try:
                subprocess.run(["pactl", *args], capture_output=True, timeout=3)
            except Exception:
                pass

    def _read_loop(self):
        while True:
            self.want.wait()
            time.sleep(0.05)                # varios eventos juntos -> una lectura
            self.want.clear()
            snap = snapshot()
            GLib.idle_add(self.on_snapshot, snap)

    def _subscribe_loop(self):
        pat = re.compile(rb"on (sink|source|sink-input|server|card) #")
        while True:
            try:
                p = subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, preexec_fn=_pdeathsig)
                for line in p.stdout:
                    if pat.search(line):
                        self.want.set()
                p.wait()
            except Exception:
                pass
            time.sleep(2)                   # PipeWire reiniciado: reintentar
            self.want.set()


class DryBackend:
    """Para AUDIO_POPUP_SHOT: no manda nada."""
    def run(self, *args):
        print("(dry)", "pactl", *args, file=sys.stderr)

    def refresh(self):
        pass

    def close(self):
        pass


# ---- widgets ------------------------------------------------------------------
def label(text="", cls=None, xalign=0.0, ellipsize=False):
    lb = Gtk.Label(label=text, xalign=xalign)
    if cls:
        lb.get_style_context().add_class(cls)
    if ellipsize:
        lb.set_ellipsize(Pango.EllipsizeMode.END)
        lb.set_max_width_chars(1)           # ancho natural mínimo: no agranda la tarjeta
        lb.set_hexpand(True)
    return lb


def flat_button(child=None, text=None, cls=None, tip=None):
    b = Gtk.Button(label=text) if text is not None else Gtk.Button()
    if child is not None:
        b.add(child)
    b.set_can_focus(False)
    b.set_relief(Gtk.ReliefStyle.NONE)
    if cls:
        b.get_style_context().add_class(cls)
    if tip:
        b.set_tooltip_text(tip)
    return b


def toggle_class(w, cls, on):
    ctx = w.get_style_context()
    (ctx.add_class if on else ctx.remove_class)(cls)


_icon_cache = {}


def app_icon(p):
    """Ícono de la app del stream: por nombre en el tema o por su .desktop."""
    name = p.get("application.name") or ""
    binary = os.path.basename(p.get("application.process.binary") or "")
    key = (p.get("application.icon_name"), p.get("application.id"), binary, name)
    if key not in _icon_cache:
        theme = Gtk.IconTheme.get_default()
        low = name.lower()
        found = None
        for c in (p.get("application.icon_name"), p.get("application.id"), binary,
                  name, low, low.replace(" ", "-"), low.split(" ")[0] if low else None):
            if c and theme.has_icon(c):
                found = Gio.ThemedIcon.new(c)
                break
        for q in (binary, name) if found is None else ():
            if not q:
                continue
            try:
                groups = DesktopAppInfo.search(q)
            except Exception:
                groups = []
            for did in (groups[0] if groups else []):
                try:
                    info = DesktopAppInfo.new(did)
                except TypeError:
                    info = None
                if info is not None and info.get_icon() is not None:
                    found = info.get_icon()
                    break
            if found is not None:
                break
        _icon_cache[key] = found
    gicon = _icon_cache[key]
    if gicon is None:
        return label(I_VOL[3], "app-ico", xalign=0.5)
    img = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.DND)
    img.set_pixel_size(28)
    img.get_style_context().add_class("app-ico")
    return img


class VolumeControl:
    """Botón de mute + slider + %. El slider manda con throttle y no se deja pisar
    por lo que diga pactl mientras se lo mueve (ni un ratito después)."""

    def __init__(self, on_set, on_mute, mic=False):
        self.on_set, self.on_mute, self.mic = on_set, on_mute, mic
        self.box = Gtk.Box(spacing=6)
        self.box.get_style_context().add_class("vc")
        self.btn = flat_button(text="", cls="mute")
        self.btn.set_size_request(ICON, -1)
        self.btn.connect("clicked", lambda *_: self._mute())
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.scale.set_draw_value(False)
        self.scale.set_hexpand(True)
        self.scale.set_can_focus(False)
        self.scale.connect("value-changed", self._changed)
        self.scale.connect("button-press-event", self._press, True)
        self.scale.connect("button-release-event", self._press, False)
        self.scale.connect("scroll-event", self._scroll)
        self.pct = label("", "pct", xalign=1.0)
        self.pct.set_width_chars(4)
        self.box.pack_start(self.btn, False, False, 0)
        self.box.pack_start(self.scale, True, True, 0)
        self.box.pack_start(self.pct, False, False, 0)
        self.updating = False
        self.pressed = False
        self.hold = 0.0
        self.pending = None
        self.timer = 0
        self.acc = 0.0
        self.muted = False
        self.vol = 0
        self._glyph()

    def _glyph(self):
        v = self.vol
        if self.mic:
            g = I_MIC_OFF if self.muted else I_MIC
        else:
            g = I_MUTED if self.muted else I_VOL[0 if v <= 0 else 1 if v < 34 else 2 if v < 67 else 3]
        self.btn.set_label(g)
        self.btn.set_tooltip_text("Unmute" if self.muted else "Mute")
        toggle_class(self.box, "muted", self.muted)

    def _mute(self):
        self.muted = not self.muted         # optimista; pactl lo confirma enseguida
        self._glyph()
        self.on_mute()

    def _press(self, _w, _ev, down):
        self.pressed = down
        if not down:
            self.hold = time.monotonic() + VOL_HOLD
            self.flush()
        return False

    def _changed(self, s):
        if self.updating:
            return
        self.vol = int(round(s.get_value()))
        self.pct.set_text(f"{self.vol}%")
        self._glyph()
        self.hold = time.monotonic() + VOL_HOLD
        self.pending = self.vol
        if not self.timer:
            self.timer = GLib.timeout_add(40, self.flush)

    def flush(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.pending is not None:
            v, self.pending = self.pending, None
            self.on_set(v)
        return False

    def _scroll(self, _w, ev):
        d = 0
        if ev.direction == Gdk.ScrollDirection.UP:
            d = 1
        elif ev.direction == Gdk.ScrollDirection.DOWN:
            d = -1
        elif ev.direction == Gdk.ScrollDirection.SMOOTH:
            ok, _dx, dy = ev.get_scroll_deltas()
            self.acc -= dy
            if abs(self.acc) >= 1:
                d = 1 if self.acc > 0 else -1
                self.acc = 0.0
        if d:
            cur = self.scale.get_value()
            nxt = (math.floor(cur / WHEEL_STEP) + 1) * WHEEL_STEP if d > 0 \
                else (math.ceil(cur / WHEEL_STEP) - 1) * WHEEL_STEP
            self.scale.set_value(max(0, min(100, nxt)))
        return True

    def busy(self):
        return self.pressed

    def update(self, vol, muted):
        self.muted = muted
        if not (self.pressed or self.pending is not None or time.monotonic() < self.hold):
            self.vol = vol
            self.updating = True
            self.scale.set_value(min(vol, 100))
            self.updating = False
            self.pct.set_text(f"{vol}%")
        self._glyph()


class Meter:
    """Nivel de una entrada: parec a 16 kHz mono, pico por bloque en dB (-60..0),
    con caída suave y marca de pico. Solo corre mientras se ve la pestaña."""
    RATE = 16000

    def __init__(self, source):
        self.source = source
        self.proc = None
        self.watch = 0
        self.rest = b""
        self.acc = 0.0
        self.level = 0.0
        self.peak = 0.0
        self.peak_t = 0.0
        self.da = Gtk.DrawingArea()
        self.da.set_size_request(-1, 4)
        self.da.connect("draw", self.draw)

    def start(self):
        if self.proc is not None:
            return
        try:
            self.proc = subprocess.Popen(
                ["parec", "--raw", f"--device={self.source}", "--format=s16le",
                 "--channels=1", f"--rate={self.RATE}", "--latency-msec=30",
                 "--client-name=Waybar level meter", "--stream-name=Level meter",
                 "--property=application.id=waybar.audio.meter"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, preexec_fn=_pdeathsig)
        except OSError:
            self.proc = None
            return
        fd = self.proc.stdout.fileno()
        os.set_blocking(fd, False)
        self.watch = GLib.io_add_watch(fd, GLib.PRIORITY_DEFAULT,
                                       GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.on_io)

    def on_io(self, fd, _cond):
        try:
            chunk = os.read(fd, 65536)
        except BlockingIOError:
            return True
        except OSError:
            chunk = b""
        if not chunk:
            self.watch = 0
            self.stop()
            return False
        data = self.rest + chunk
        n = len(data) & ~1
        self.rest = data[n:]
        if n:
            a = array.array("h")
            a.frombytes(data[:n])
            self.acc = max(self.acc, max(max(a), -min(a)) / 32768)
        return True

    def stop(self):
        if self.watch:
            GLib.source_remove(self.watch)
            self.watch = 0
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=0.5)
            except Exception:
                pass
            self.proc = None
        self.acc = self.level = self.peak = 0.0
        self.da.queue_draw()

    def tick(self):
        pk, self.acc = self.acc, 0.0
        lv = 0.0 if pk <= 1e-6 else max(0.0, min(1.0, (20 * math.log10(pk) + 60) / 60))
        new = lv if lv > self.level else max(0.0, self.level - 0.04)
        now = time.monotonic()
        if lv >= self.peak:
            self.peak, self.peak_t = lv, now
        elif now - self.peak_t > 1.0:
            self.peak = max(new, self.peak - 0.02)
        if abs(new - self.level) > 0.002 or self.peak > 0:
            self.level = new
            self.da.queue_draw()

    def draw(self, w, cr):
        a = w.get_allocation()
        ww, h = a.width, a.height
        ctx = w.get_style_context()

        def col(name, alpha=1.0):
            ok, c = ctx.lookup_color(name)
            return (c.red, c.green, c.blue, c.alpha * alpha) if ok else (0.5, 0.5, 0.5, alpha)

        def bar(x, width):
            r = h / 2
            if width < h:
                width = h
            cr.new_sub_path()
            cr.arc(x + width - r, r, r, -math.pi / 2, math.pi / 2)
            cr.arc(x + r, r, r, math.pi / 2, 3 * math.pi / 2)
            cr.close_path()
            cr.fill()

        cr.set_source_rgba(*col("on_surface", 0.10))
        bar(0, ww)
        if self.level > 0.01:
            cr.set_source_rgba(*col("primary", 0.85))
            bar(0, ww * self.level)
        if self.peak > 0.02:
            cr.set_source_rgba(*(col("error") if self.peak > 0.97 else col("primary")))
            x = max(0, min(ww - 3, ww * self.peak - 3))
            cr.rectangle(x, 0, 3, h)
            cr.fill()
        return False


class Row:
    pass


# ---- la tarjeta -----------------------------------------------------------------
class Card:
    def __init__(self, view, backend, on_close, on_view, meters=True):
        self.backend = backend
        self.on_close, self.on_view = on_close, on_view
        self.view = view
        self.use_meters = meters
        self.snap = {"default_sink": "", "default_source": "", "sinks": [], "sources": [],
                     "apps": []}
        self.sinks_by_name, self.sink_by_index = {}, {}
        self.app_rows, self.out_rows, self.in_rows = {}, {}, {}
        self.open_rev = None
        self.meter_timer = 0

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.set_name("card")
        card.set_size_request(WIDTH + M_LEFT + M_RIGHT, -1)   # el pedido incluye el margen CSS
        self.widget = card

        head = Gtk.Box(spacing=4)
        self.tabs = {}
        for v, glyph, text, tip in (("mixer", I_VOL[3], "Apps", "App volumes and outputs (1)"),
                                    ("devices", I_KIND["speaker"], "Devices",
                                     "Output and input devices (2)")):
            hb = Gtk.Box(spacing=7)
            hb.pack_start(label(glyph, "tab-ico", xalign=0.5), False, False, 0)
            hb.pack_start(label(text), False, False, 0)
            b = flat_button(hb, cls="tab", tip=tip)
            b.connect("clicked", lambda _b, v=v: self.set_view(v))
            head.pack_start(b, False, False, 0)
            self.tabs[v] = b
        cog = flat_button(text=I_COG, tip="Open PulseAudio Volume Control")
        cog.set_name("cog")
        cog.connect("clicked", lambda *_: self.open_pavucontrol())
        head.pack_end(cog, False, False, 0)
        card.pack_start(head, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(160)
        self.stack.set_interpolate_size(True)
        self.stack.set_vhomogeneous(False)
        card.pack_start(self.stack, False, False, 0)

        # pestaña apps: salida general arriba y una fila por stream
        mix = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.master = self.make_master()
        mix.pack_start(self.master.widget, False, False, 0)
        hr = Gtk.Box()
        hr.set_name("hr")
        mix.pack_start(hr, False, False, 0)
        lst = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.apps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        lst.pack_start(self.apps_box, False, False, 0)
        self.no_apps = label("No apps are playing audio", xalign=0.5)
        self.no_apps.set_name("empty")
        self.no_apps.set_no_show_all(True)
        lst.pack_start(self.no_apps, False, False, 0)
        mix.pack_start(self.scrolled(lst), False, False, 0)
        self.stack.add_named(mix, "mixer")

        # pestaña dispositivos
        dev = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dev.pack_start(label("OUTPUT", "section"), False, False, 0)
        self.out_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dev.pack_start(self.out_box, False, False, 0)
        self.no_out = label("No output devices", xalign=0.5)
        self.no_out.set_name("empty")
        self.no_out.set_no_show_all(True)
        dev.pack_start(self.no_out, False, False, 0)
        dev.pack_start(label("INPUT", "section"), False, False, 4)
        self.in_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dev.pack_start(self.in_box, False, False, 0)
        self.no_in = label("No input devices", xalign=0.5)
        self.no_in.set_name("empty")
        self.no_in.set_no_show_all(True)
        dev.pack_start(self.no_in, False, False, 0)
        self.stack.add_named(self.scrolled(dev, LIST_MAX + 140), "devices")

    def scrolled(self, child, max_h=LIST_MAX):
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_propagate_natural_height(True)
        sw.set_max_content_height(max_h)
        sw.set_shadow_type(Gtk.ShadowType.NONE)
        sw.add(child)
        return sw

    def after_show(self):
        # GtkStack ignora el hijo visible elegido antes de mostrarse: fijarlo ahora
        self.set_view(self.view, notify=False)

    # ---- filas: nombre + sub, slider, y (apps/salida general) botón de salida -------
    def text_box(self, r):
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        texts.set_valign(Gtk.Align.CENTER)
        texts.set_hexpand(True)
        r.l_name = label("", "row-name", ellipsize=True)
        r.l_sub = label("", "row-sub", ellipsize=True)
        r.l_sub.set_no_show_all(True)
        texts.pack_start(r.l_name, False, False, 0)
        texts.pack_start(r.l_sub, False, False, 0)
        return texts

    def set_texts(self, r, name, sub):
        r.l_name.set_text(name)
        r.l_name.set_tooltip_text(name)
        r.l_sub.set_text(sub)
        r.l_sub.set_tooltip_text(sub or None)
        r.l_sub.set_visible(bool(sub))

    def add_output_picker(self, r, top, pick):
        """Botón '󰓃 Line A 󰅀' + lista desplegable de salidas debajo de la fila."""
        hb = Gtk.Box(spacing=6)
        r.out_ico = label("", "opt-ico", xalign=0.5)
        r.out_lbl = label("")
        r.out_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        r.out_lbl.set_max_width_chars(13)
        hb.pack_start(r.out_ico, False, False, 0)
        hb.pack_start(r.out_lbl, False, False, 0)
        hb.pack_start(label(I_DOWN, "out-chev"), False, False, 0)
        r.out_btn = flat_button(hb, cls="out")
        r.out_btn.set_valign(Gtk.Align.CENTER)
        r.out_btn.connect("clicked", lambda *_: self.toggle_rev(r))
        top.pack_end(r.out_btn, False, False, 0)
        r.rev = Gtk.Revealer()
        r.rev.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        r.rev.set_transition_duration(180)
        r.opts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        r.opts.get_style_context().add_class("opts")
        r.rev.add(r.opts)
        r.opts_sig = None
        r.pick = pick
        r.current = None

    def update_output(self, r, current):
        r.current = current
        dev = self.sinks_by_name.get(current)
        r.out_ico.set_text(I_KIND[dev["kind"]] if dev else I_KIND["speaker"])
        r.out_lbl.set_text(dev["label"] if dev else "—")
        many = len(self.snap["sinks"]) > 1
        r.out_btn.set_sensitive(many)
        r.out_btn.set_tooltip_text(("Output: " + (dev["label"] if dev else "unknown"))
                                   + ("" if many else " (only output)"))
        sig = (current, tuple((s["name"], s["label"], s["sub"], s["kind"])
                              for s in self.snap["sinks"]))
        if sig == r.opts_sig:
            return
        r.opts_sig = sig
        for ch in r.opts.get_children():
            r.opts.remove(ch)
        dup = {}
        for s in self.snap["sinks"]:
            dup[s["label"]] = dup.get(s["label"], 0) + 1
        for s in self.snap["sinks"]:
            hb = Gtk.Box(spacing=8)
            hb.pack_start(label(I_KIND[s["kind"]], "opt-ico", xalign=0.5), False, False, 0)
            hb.pack_start(label(s["label"]), False, False, 0)
            if s["sub"] and dup[s["label"]] > 1:       # mismo nombre en dos placas
                hb.pack_start(label(s["sub"], "row-sub", ellipsize=True), True, True, 0)
            if s["name"] == current:
                hb.pack_end(label(I_CHECK, "check"), False, False, 0)
            b = flat_button(hb, cls="opt")
            toggle_class(b, "current", s["name"] == current)
            b.connect("clicked", lambda _b, n=s["name"]: self.choose_output(r, n))
            r.opts.pack_start(b, False, False, 0)
        r.opts.show_all()

    def choose_output(self, r, name):
        if name != r.current:
            r.pick(name)
            self.update_output(r, name)        # optimista
        GLib.timeout_add(260, lambda: (self.close_rev(r), False)[1])

    def toggle_rev(self, r):
        if r.rev.get_reveal_child():
            self.close_rev(r)
            return
        if self.open_rev is not None and self.open_rev is not r:
            self.close_rev(self.open_rev)
        r.rev.set_reveal_child(True)
        toggle_class(r.out_btn, "open", True)
        self.open_rev = r

    def close_rev(self, r):
        r.rev.set_reveal_child(False)
        toggle_class(r.out_btn, "open", False)
        if self.open_rev is r:
            self.open_rev = None

    def make_master(self):
        r = Row()
        r.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        r.widget.get_style_context().add_class("row")
        top = Gtk.Box(spacing=10)
        r.ico = label("", "dev-ico", xalign=0.5)
        top.pack_start(r.ico, False, False, 0)
        top.pack_start(self.text_box(r), True, True, 0)
        self.add_output_picker(r, top, lambda n: self.backend.run("set-default-sink", n))
        r.vc = VolumeControl(
            lambda v: self.backend.run("set-sink-volume",
                                       self.snap["default_sink"] or "@DEFAULT_SINK@", f"{v}%"),
            lambda: self.backend.run("set-sink-mute",
                                     self.snap["default_sink"] or "@DEFAULT_SINK@", "toggle"))
        r.widget.pack_start(top, False, False, 0)
        r.widget.pack_start(r.vc.box, False, False, 0)
        r.widget.pack_start(r.rev, False, False, 0)
        return r

    def update_master(self):
        r = self.master
        d = self.sinks_by_name.get(self.snap["default_sink"])
        r.ico.set_text(I_KIND[d["kind"]] if d else I_KIND["speaker"])
        self.set_texts(r, "Output", d["sub"] if d else "No output device")
        self.update_output(r, self.snap["default_sink"])
        r.out_btn.set_tooltip_text("Default output: " + (d["label"] if d else "none"))
        if d:
            r.vc.update(d["vol"], d["mute"])
        r.vc.box.set_sensitive(d is not None)

    def make_app_row(self, a):
        r = Row()
        idx = str(a["index"])
        r.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        r.widget.get_style_context().add_class("row")
        top = Gtk.Box(spacing=10)
        icon = Gtk.Box()
        icon.set_size_request(ICON, ICON)
        ico = app_icon(a["props"])
        ico.set_halign(Gtk.Align.CENTER)
        ico.set_valign(Gtk.Align.CENTER)
        icon.set_center_widget(ico)
        top.pack_start(icon, False, False, 0)
        top.pack_start(self.text_box(r), True, True, 0)
        self.add_output_picker(r, top, lambda n: self.backend.run("move-sink-input", idx, n))
        r.vc = VolumeControl(lambda v: self.backend.run("set-sink-input-volume", idx, f"{v}%"),
                             lambda: self.backend.run("set-sink-input-mute", idx, "toggle"))
        r.widget.pack_start(top, False, False, 0)
        r.widget.pack_start(r.vc.box, False, False, 0)
        r.widget.pack_start(r.rev, False, False, 0)
        return r

    def update_app_row(self, r, a):
        sub = a["media"]
        if a["corked"]:
            sub = f"Paused · {sub}" if sub else "Paused"
        self.set_texts(r, a["name"], sub)
        toggle_class(r.widget, "paused", a["corked"])
        r.vc.update(a["vol"], a["mute"])
        self.update_output(r, self.sink_by_index.get(a["sink"]))

    def make_dev_row(self, d, source):
        r = Row()
        r.source = source
        r.name = d["name"]
        kind = "source" if source else "sink"
        r.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        r.widget.get_style_context().add_class("row")
        hb = Gtk.Box(spacing=10)
        r.ico = label("", "dev-ico", xalign=0.5)
        hb.pack_start(r.ico, False, False, 0)
        hb.pack_start(self.text_box(r), True, True, 0)
        r.check = label(I_CHECK, "check")
        r.check.set_no_show_all(True)
        r.check.set_margin_end(8)
        hb.pack_end(r.check, False, False, 0)
        r.sel = flat_button(hb, cls="pick")
        r.sel.connect("clicked", lambda *_: self.set_default(r))
        r.vc = VolumeControl(lambda v: self.backend.run(f"set-{kind}-volume", r.name, f"{v}%"),
                             lambda: self.backend.run(f"set-{kind}-mute", r.name, "toggle"),
                             mic=source)
        r.widget.pack_start(r.sel, False, False, 0)
        r.widget.pack_start(r.vc.box, False, False, 0)
        r.meter = None
        if source and self.use_meters:
            r.meter = Meter(d["name"])
            r.meter.da.set_margin_start(ICON + 6 + 6)    # alineado con el slider
            r.meter.da.set_margin_end(4 * 8 + 6 + 6)
            r.meter.da.set_margin_bottom(2)
            r.widget.pack_start(r.meter.da, False, False, 0)
            if self.view == "devices":
                r.meter.start()
        return r

    def update_dev_row(self, r, d):
        default = self.snap["default_source" if r.source else "default_sink"]
        cur = d["name"] == default
        r.ico.set_text(I_KIND[d["kind"]])
        self.set_texts(r, d["label"], d["sub"])
        toggle_class(r.widget, "current", cur)
        r.check.set_visible(cur)
        what = "input" if r.source else "output"
        r.sel.set_tooltip_text(f"Default {what}" if cur else f"Set as default {what}")
        r.vc.update(d["vol"], d["mute"])

    def set_default(self, r):
        key = "default_source" if r.source else "default_sink"
        if self.snap[key] == r.name:
            return
        self.backend.run("set-default-source" if r.source else "set-default-sink", r.name)
        self.snap[key] = r.name                         # optimista
        rows = self.in_rows if r.source else self.out_rows
        devs = self.snap["sources" if r.source else "sinks"]
        for d in devs:
            if d["name"] in rows:
                self.update_dev_row(rows[d["name"]], d)
        if not r.source:
            self.update_master()

    # ---- datos nuevos -----------------------------------------------------------
    def sync(self, rows, box, items, key, make, update):
        keys = []
        for i, it in enumerate(items):
            k = key(it)
            keys.append(k)
            r = rows.get(k)
            if r is None:
                r = rows[k] = make(it)
                box.pack_start(r.widget, False, False, 0)
                r.widget.show_all()
            box.reorder_child(r.widget, i)
            update(r, it)
        for k in [k for k in rows if k not in keys]:
            r = rows.pop(k)
            if getattr(r, "meter", None):
                r.meter.stop()
            if self.open_rev is r:
                self.open_rev = None
            box.remove(r.widget)

    def apply(self, snap):
        self.snap = snap
        self.sinks_by_name = {s["name"]: s for s in snap["sinks"]}
        self.sink_by_index = {s["index"]: s["name"] for s in snap["sinks"]}
        self.update_master()
        self.sync(self.app_rows, self.apps_box, snap["apps"], lambda a: a["index"],
                  self.make_app_row, self.update_app_row)
        self.no_apps.set_visible(not snap["apps"])
        self.sync(self.out_rows, self.out_box, snap["sinks"], lambda d: d["name"],
                  lambda d: self.make_dev_row(d, False), self.update_dev_row)
        self.no_out.set_visible(not snap["sinks"])
        self.sync(self.in_rows, self.in_box, snap["sources"], lambda d: d["name"],
                  lambda d: self.make_dev_row(d, True), self.update_dev_row)
        self.no_in.set_visible(not snap["sources"])
        return False

    # ---- vistas -------------------------------------------------------------------
    def set_view(self, v, notify=True):
        self.view = v
        self.stack.set_visible_child_name(v)
        for name, b in self.tabs.items():
            toggle_class(b, "sel", name == v)
        if self.open_rev is not None:
            self.close_rev(self.open_rev)
        self.meters(v == "devices")
        if notify:
            self.on_view(v)

    def meters(self, on):
        for r in self.in_rows.values():
            if r.meter:
                (r.meter.start if on else r.meter.stop)()
        if on and self.use_meters and not self.meter_timer:
            self.meter_timer = GLib.timeout_add(33, self.meter_tick)
        elif not on and self.meter_timer:
            GLib.source_remove(self.meter_timer)
            self.meter_timer = 0

    def meter_tick(self):
        for r in self.in_rows.values():
            if r.meter:
                r.meter.tick()
        return True

    def busy(self):
        rows = [self.master, *self.app_rows.values(), *self.out_rows.values(),
                *self.in_rows.values()]
        return any(r.vc.busy() for r in rows)

    def open_pavucontrol(self):
        tab = "1" if self.view == "mixer" else "3"     # Playback / Output Devices
        try:
            subprocess.Popen(["pavucontrol", "-t", tab], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
        self.on_close()

    def shutdown(self):
        rows = [self.master, *self.app_rows.values(), *self.out_rows.values(),
                *self.in_rows.values()]
        for r in rows:
            r.vc.flush()                     # que no se pierda el último cambio
        self.meters(False)


# ---- ventana (layer-shell) ----------------------------------------------------------
def install_css(screen):
    css = Gtk.CssProvider()
    css.load_from_data(css_data())
    Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
    return css


def write_pid(view):
    try:
        os.makedirs(RUN, exist_ok=True)
        tmp = f"{PIDFILE}.{os.getpid()}"
        with open(tmp, "w") as f:
            f.write(f"{os.getpid()}\n{view}\n")
        os.replace(tmp, PIDFILE)
    except OSError:
        pass


def running():
    try:
        with open(PIDFILE) as f:
            parts = f.read().split()
        pid = int(parts[0])
        if pid != os.getpid() and b"audio-popup" in open(f"/proc/{pid}/cmdline", "rb").read():
            return pid, (parts[1] if len(parts) > 1 else "")
    except (OSError, ValueError, IndexError):
        pass
    return None, None


def run_popup(view):
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell as L
    import cairo

    class Popup(Gtk.Window):
        def __init__(self):
            super().__init__()
            self.test = float(os.environ.get("AUDIO_POPUP_TEST") or 0)
            self.mon_x = self.mon_y = 0
            self.open_cx = None
            self.setup_layer()
            self.backend = Backend(self.on_snapshot)
            self.card = Card(view, self.backend, self.destroy, write_pid)
            self.card.apply(snapshot())          # primera lectura antes de mostrar: sin saltos

            ev = Gtk.EventBox()                  # frena los clicks: adentro no cierra
            ev.set_halign(Gtk.Align.END)
            ev.set_valign(Gtk.Align.START)
            ev.set_margin_end(RIGHT - M_RIGHT)
            ev.set_margin_top(TOP - M_TOP - 10)
            ev.set_opacity(0)
            ev.connect("button-press-event", lambda *_: True)
            ev.add(self.card.widget)
            self.add(ev)
            self.ev = ev

            self.connect("destroy", self.on_destroy)
            self.connect("key-press-event", self.on_key)
            self.connect("button-press-event", lambda *_: (self.destroy(), True)[1])
            self.connect("draw", self.draw_backdrop)
            self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            self.show_all()
            self.card.after_show()
            self.backend.refresh()
            self.t0 = GLib.get_monotonic_time()
            GLib.timeout_add(16, self.step_fade)
            self.armed, self.away, self.closing = False, None, False
            if not self.test:
                GLib.timeout_add(150, self.watch_cursor)
            else:
                self.input_shape_combine_region(cairo.Region())   # clicks pasan de largo
                GLib.timeout_add(int(self.test * 1000), self.destroy)

        def setup_layer(self):
            screen = self.get_screen()
            visual = screen.get_rgba_visual()
            if visual:
                self.set_visual(visual)
            self.set_app_paintable(True)
            L.init_for_window(self)
            L.set_namespace(self, "audio-popup")    # no "waybar*": esa layer_rule (regex) le pone blur
            L.set_layer(self, L.Layer.OVERLAY)
            L.set_keyboard_mode(self, L.KeyboardMode.NONE if self.test
                                else L.KeyboardMode.EXCLUSIVE)
            L.set_exclusive_zone(self, -1)
            for e in (L.Edge.TOP, L.Edge.BOTTOM, L.Edge.LEFT, L.Edge.RIGHT):
                L.set_anchor(self, e, True)
            try:                                     # monitor del mouse (el de la barra clickeada)
                c = hypr("cursorpos")
                cx, cy = int(c["x"]), int(c["y"])
                display = Gdk.Display.get_default()
                for i in range(display.get_n_monitors()):
                    mo = display.get_monitor(i)
                    g = mo.get_geometry()
                    if g.x <= cx < g.x + g.width and g.y <= cy < g.y + g.height:
                        L.set_monitor(self, mo)
                        self.mon_x, self.mon_y = g.x, g.y
                        self.open_cx = cx
                        break
            except Exception:
                pass
            self.css = install_css(screen)
            self.css_reload_id = 0
            self.colors_mon = Gio.File.new_for_path(COLORS).monitor_file(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.colors_mon.connect("changed", self.on_colors_changed)

        def on_colors_changed(self, *_):
            if self.css_reload_id:                   # matugen escribe en varios pasos
                GLib.source_remove(self.css_reload_id)
            self.css_reload_id = GLib.timeout_add(150, self.reload_css)

        def reload_css(self):
            self.css_reload_id = 0
            try:
                self.css.load_from_data(css_data())
                self.queue_draw()
            except GLib.Error:
                pass
            return False

        def on_snapshot(self, snap):
            if not self.closing:
                self.card.apply(snap)
            return False

        def on_destroy(self, *_):
            self.closing = True
            self.card.shutdown()
            Gtk.main_quit()

        def draw_backdrop(self, _w, cr):
            cr.set_operator(cairo.OPERATOR_SOURCE)   # capa transparente, sin oscurecer
            cr.set_source_rgba(0, 0, 0, 0)
            cr.paint()
            cr.set_operator(cairo.OPERATOR_OVER)
            return False

        def step_fade(self):
            # entrada: la tarjeta baja 10 px desde la barra mientras aparece
            t = (GLib.get_monotonic_time() - self.t0) / 260_000
            a = 1 - (1 - min(t, 1.0)) ** 3           # ease-out cubic
            self.ev.set_opacity(a)
            self.ev.set_margin_top(TOP - M_TOP - int(round(10 * (1 - a))))
            return t < 1.0

        def watch_cursor(self):
            """Se cierra si el mouse está lejos de la tarjeta (y de la franja de la
            barra encima, hasta el botón que la abrió) un momento, recién después de
            haber estado adentro. Mientras se arrastra un slider no cuenta."""
            if self.closing:
                return False
            try:
                c = hypr("cursorpos")
                a = self.ev.get_allocation()
                x0 = self.mon_x + a.x + M_LEFT - ZONE_PAD
                x1 = self.mon_x + a.x + a.width - M_RIGHT + ZONE_PAD
                y0 = self.mon_y
                y1 = self.mon_y + a.y + a.height - M_BOTTOM + ZONE_PAD
                y_bar = self.mon_y + TOP
                if self.open_cx is not None:
                    bx0 = min(x0, self.open_cx - 60)
                else:
                    bx0 = x0
            except Exception:
                return True
            inside = (x0 <= c["x"] <= x1 and y0 <= c["y"] <= y1) or \
                     (bx0 <= c["x"] <= x1 and y0 <= c["y"] <= y_bar)
            if inside or self.card.busy():
                self.armed, self.away = True, None
            elif self.armed:
                now = GLib.get_monotonic_time() / 1e6
                if self.away is None:
                    self.away = now
                elif now - self.away >= AWAY_CLOSE:
                    self.destroy()
                    return False
            return True

        def on_key(self, _w, ev):
            k = ev.keyval
            if k == Gdk.KEY_Escape:
                if self.card.open_rev is not None:
                    self.card.close_rev(self.card.open_rev)
                else:
                    self.destroy()
            elif k in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
                self.card.set_view("devices" if self.card.view == "mixer" else "mixer")
            elif k == Gdk.KEY_1:
                self.card.set_view("mixer")
            elif k == Gdk.KEY_2:
                self.card.set_view("devices")
            else:
                return False
            return True

    if not Gtk.init_check()[0] or not L.is_supported():
        raise RuntimeError("no layer-shell")
    win = Popup()

    def bye(*_):
        win.destroy()
        return False

    def to_view(v):
        if not win.closing:
            win.card.set_view(v)
        return True

    unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, bye)
    unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, bye)
    unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, lambda *_: to_view("mixer"))
    unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, lambda *_: to_view("devices"))
    Gtk.main()
    win.backend.close()


def shot(view, path):
    """Dibuja la tarjeta fuera de pantalla con los datos reales y la guarda (no
    manda ninguna orden, no lanza medidores)."""
    Gtk.init_check()
    install_css(Gdk.Screen.get_default())
    card = Card(view, DryBackend(), lambda: None, lambda v: None, meters=False)
    card.apply(snapshot())
    win = Gtk.OffscreenWindow()
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    holder.set_size_request(-1, 1000)        # la offscreen toma el alto mínimo; así, el natural
    card.widget.set_valign(Gtk.Align.START)
    card.widget.set_halign(Gtk.Align.START)
    holder.pack_start(card.widget, False, False, 0)
    win.add(holder)
    win.show_all()
    card.after_show()
    if os.environ.get("AUDIO_POPUP_REVEAL"):
        first = next(iter(card.out_rows.values()), None) if view == "devices" else card.master
        if view == "mixer" and card.app_rows:
            first = next(iter(card.app_rows.values()))
        if first is not None and hasattr(first, "rev"):
            card.toggle_rev(first)

    def save():
        pb = win.get_pixbuf()
        if pb is not None:
            a = card.widget.get_allocation()
            pb = pb.new_subpixbuf(a.x, a.y, a.width, min(a.height, pb.get_height() - a.y))
            pb.savev(path, "png", [], [])
            print(path)
        Gtk.main_quit()
        return False

    GLib.timeout_add(600, save)
    Gtk.main()


def close_other_popups(me):
    """Ventanas de la waybar: solo una abierta a la vez (popups.sh)."""
    try:
        subprocess.run([os.path.join(HERE, "popups.sh"), "close-except", me], timeout=3)
    except Exception:
        pass


def main():
    view = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in VIEWS else "mixer"
    path = os.environ.get("AUDIO_POPUP_SHOT")
    if path:
        shot(view, path)
        return
    pid, cur = running()
    if pid:
        if cur == view:                     # mismo botón: cerrar (toggle)
            os.kill(pid, signal.SIGTERM)
        else:                               # el otro botón: cambiar de pestaña
            os.kill(pid, signal.SIGUSR1 if view == "mixer" else signal.SIGUSR2)
        return
    close_other_popups("audio")
    write_pid(view)
    try:
        run_popup(view)
    except RuntimeError:                    # sin layer-shell / sin display
        subprocess.Popen(["pavucontrol", "-t", "3" if view == "devices" else "1"],
                         start_new_session=True)
    finally:
        try:
            with open(PIDFILE) as f:
                if int(f.read().split()[0]) == os.getpid():
                    os.remove(PIDFILE)
        except (OSError, ValueError, IndexError):
            pass


if __name__ == "__main__":
    main()
