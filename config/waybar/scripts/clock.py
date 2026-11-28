#!/usr/bin/env python3
"""Reloj de la waybar (custom/clock; reemplaza al módulo "clock" integrado).

Por qué custom: en waybar 0.16 el clock integrado usa un tooltip "custom" de GTK que
queda VACÍO (un globito negro) después de cualquier click en el reloj, hasta
reiniciar waybar — y el click derecho abre el calendario, así que se rompía siempre.
Los módulos custom no tienen ese problema.

Salida JSON en cada cambio de minuto:
  text    = hora 24 h (17:00, nunca 5 PM)  (format "{}")
  alt     = hora 24 h + fecha completa     (format-alt "{alt}", click izquierdo)
  tooltip = con el estilo de todos los botones de la barra (título en negrita y
            abajo, chico y atenuado, qué hace cada click)
El lugar ("Buenos Aires, Argentina") sale de la zona horaria del sistema
(zone.tab + iso3166.tab), así en la laptop de viaje dice dónde está.
"""
import datetime as dt
import json
import locale
import os
import signal
import sys
import time

I_CLOCK, I_CAL = "", ""
HINT = "<span alpha='55%' size='small'>{}</span>"
ZONEINFO = "/usr/share/zoneinfo"


def tz_name():
    tz = os.environ.get("TZ", "").lstrip(":")
    if not tz:
        real = os.path.realpath("/etc/localtime")
        tz = real.split("/zoneinfo/", 1)[1] if "/zoneinfo/" in real else ""
    return tz


def place(tz):
    """'America/Buenos_Aires' -> 'Buenos Aires, Argentina' (país por zone.tab)."""
    if not tz:
        return ""
    names = {tz}
    try:        # alias viejos: "L America/Argentina/Buenos_Aires America/Buenos_Aires"
        with open(f"{ZONEINFO}/tzdata.zi") as f:
            for line in f:
                if line.startswith("L "):
                    p = line.split()
                    if len(p) == 3 and p[2] == tz:
                        names.add(p[1])
    except OSError:
        pass
    cc = country = None
    try:
        with open(f"{ZONEINFO}/zone.tab") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if not line.startswith("#") and len(p) >= 3 and p[2] in names:
                    cc = p[0]
                    break
        if cc:
            with open(f"{ZONEINFO}/iso3166.tab") as f:
                for line in f:
                    p = line.rstrip("\n").split("\t")
                    if len(p) == 2 and p[0] == cc:
                        country = p[1]
                        break
    except OSError:
        pass
    city = tz.rsplit("/", 1)[-1].replace("_", " ")
    return f"{city}, {country}" if country else city


def render(now, where):
    title = "<span weight='800'>Date and time</span>" + (f" · {where}" if where else "")
    return {
        "text": f"{I_CLOCK} {now:%H:%M}",
        "alt": f"{I_CLOCK} {now:%H:%M}  {I_CAL} {now:%Y, %d %B, %A}",
        "tooltip": f"{title}\n{now:%A, %d %B %Y}\n"
                   + HINT.format("Right-click: calendar"),
    }


def main():
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    try:
        locale.setlocale(locale.LC_TIME, "")
    except locale.Error:
        pass
    tz, where, last = None, "", None
    while True:
        time.tzset()                     # si cambia la zona horaria (laptop de viaje)
        t = tz_name()
        if t != tz:
            tz, where = t, place(t)
        now = dt.datetime.now()
        out = json.dumps(render(now, where), ensure_ascii=False)
        if out != last:
            sys.stdout.write(out + "\n")
            sys.stdout.flush()
            last = out
        # hasta el próximo minuto, de a 10 s como mucho (por si la PC se suspende)
        time.sleep(min(60 - now.second - now.microsecond / 1e6 + 0.05, 10))


if __name__ == "__main__":
    main()
