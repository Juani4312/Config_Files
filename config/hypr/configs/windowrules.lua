-----------------------------
---- APPLICATIONS BLUR ----
-----------------------------
-- Opacidad sin foco: transparency_dif_low/mid/high (definidas en opacity.lua)

hl.window_rule({ match = { tag = "multimedia_video" }, no_blur = true, opacity = inactive_opacity_rule(1.0, transparency_dif_high) })
hl.window_rule({ match = { class = "^(org.gnome.Loupe)$" }, no_blur = true, opacity = inactive_opacity_rule(1.0, transparency_dif_high) }) -- imágenes: opacas con foco, como el video
hl.window_rule({ match = { tag = "settings" }, opacity = inactive_opacity_rule(0.8, transparency_dif_mid) })
hl.window_rule({ match = { class = "^(org.gnome.Nautilus)$" }, opacity = inactive_opacity_rule(0.8, transparency_dif_mid) })
hl.window_rule({ match = { class = "^(nemo)$" }, opacity = inactive_opacity_rule(0.8, transparency_dif_mid) })
hl.window_rule({ match = { class = "^(gedit|org.gnome.TextEditor|mousepad)$" }, opacity = inactive_opacity_rule(0.9, transparency_dif_high) })
hl.window_rule({ match = { class = "^(org.pulseaudio.pavucontrol)$" }, opacity = inactive_opacity_rule(0.9, transparency_dif_high) })
hl.window_rule({ match = { class = "^(kitty)$" }, opacity = inactive_opacity_rule(0.9, transparency_dif_high) })
hl.window_rule({ match = { class = "^(discord|vesktop)$" }, opacity = inactive_opacity_rule(0.9, transparency_dif_high) })
hl.window_rule({ match = { class = "^(com.rtosta.zapzap)$" }, opacity = inactive_opacity_rule(0.9, transparency_dif_low) })
hl.window_rule({ match = { class = "^(librewolf)$" }, opacity = inactive_opacity_rule(0.95, transparency_dif_high) })
hl.window_rule({ match = { class = "^(tidal-hifi)$" }, opacity = inactive_opacity_rule(0.95, transparency_dif_low) })
hl.window_rule({ match = { class = "^(org.telegram.desktop)$" }, opacity = "0.85 override " .. transparency_dif_mid .. " override 1 override" })
hl.window_rule({ match = { class = "^(Spotify)$" }, opacity = "0.8 override " .. transparency_dif_low .. " override 1 override" })
hl.window_rule({ match = { class = "^(zen)$" }, opacity = "0.9 override " .. transparency_dif_mid .. " override 1 override" })


---------------------
---- LAYER RULES ----
---------------------

hl.layer_rule({ match = { namespace = "waybar" }, blur = true, ignore_alpha = 0.5 })
hl.layer_rule({ match = { namespace = "logout_dialog" }, blur = true })

-- ROFI (spotlight): pop-in rapido con rebote + blur del fondo translucido
hl.layer_rule({ match = { namespace = "^rofi$" }, animation = "popin 85%", blur = true, ignore_alpha = 0.3 })
hl.layer_rule({ match = { namespace = "^autoscroll-indicator$" }, no_anim = true })

-- Ventanas que se abren desde la waybar: animación de entrada suave
-- (el menú de música es chico -> popin; los que cubren la pantalla -> fade,
--  un popin escalaría la pantalla entera)
hl.layer_rule({ match = { namespace = "^waybar-music$" }, animation = "popin 90%" })
hl.layer_rule({ match = { namespace = "^weather-popup$" }, animation = "fade" })
hl.layer_rule({ match = { namespace = "^calendar-popup$" }, animation = "fade" })
hl.layer_rule({ match = { namespace = "^audio-popup$" }, animation = "fade" })
hl.layer_rule({ match = { namespace = "^swaync-control-center$" }, animation = "fade" })
hl.layer_rule({ match = { namespace = "^logout_dialog$" }, animation = "fade" })

-- SWAYNC BLUR & XRAY
hl.layer_rule({
    match = { namespace = "^(swaync-control-center|swaync-notification-window)$" },
    blur = true,
    ignore_alpha = 0.5,
    xray = false,
})


---------------
---- FLOAT ----
---------------

hl.window_rule({ match = { tag = "settings" }, float = true })
hl.window_rule({ match = { tag = "viewer" }, float = true })
-- Loupe (visor de imágenes por defecto): flota centrado; el tamaño lo elige Loupe
-- según la imagen (vertical / horizontal / chica)
hl.window_rule({ match = { class = "^(org.gnome.Loupe)$" }, float = true, center = true })
hl.window_rule({ match = { tag = "multimedia_video" }, float = true, size = "900 506" })
hl.window_rule({ match = { class = "^(org.pulseaudio.pavucontrol)$" }, float = true, size = "monitor_w*0.5 monitor_h*0.6" })
hl.window_rule({ match = { class = "^(blueman-manager)$" }, float = true, size = "520 380", center = true })

-- Bitwarden (popup de la extension en LibreWolf): flota centrado.
-- La ventana abre con titulo "LibreWolf" y despues lo cambia, asi que la regla
-- estatica no alcanza: se re-aplica float/size/center cuando cambia el titulo.
local bitwarden_title = "^Extension: \\(Bitwarden Password Manager\\) - Bitwarden — LibreWolf$"
hl.window_rule({
    match  = { class = "^(librewolf)$", title = bitwarden_title },
    float  = true,
    size   = "700 1000",
    center = true,
})
hl.on("window.title", function(w)
    w = w or hl.get_active_window()
    if not w or w.class ~= "librewolf" or w.floating then return end
    if not string.find(w.title, "Extension: (Bitwarden Password Manager)", 1, true) then return end
    hl.dispatch(hl.dsp.window.float({ action = "enable" }))
    hl.dispatch(hl.dsp.window.resize({ x = 700, y = 1000 }))
    hl.dispatch(hl.dsp.window.center())
end)

-- LibreWolf: ventana de descargas / Library (Ctrl+Shift+Y): flota centrado
hl.window_rule({
    match  = { class = "^(librewolf)$", initial_title = "^(Library)$" },
    float  = true,
    size   = "900 600",
    center = true,
})

-- Proton Authenticator: flota centrado, rectangulo vertical
hl.window_rule({ match = { class = "^(proton-authenticator)$" }, float = true, size = "450 750", center = true })

-- Bitwarden (app de escritorio): flota centrado, rectangulo vertical
hl.window_rule({ match = { class = "^(bitwarden)$" }, float = true, size = "550 750", center = true })

-- Steam: todo flota centrado menos la ventana principal (titulo exacto "Steam").
-- El regex matchea cualquier titulo distinto de "Steam" (RE2 no tiene lookahead).
-- Los menus de la barra (Steam / View / ...) son ventanas SIN titulo: por eso .{1,4} y no
-- .{0,4} (si no, los centraba en la pantalla en vez de abrirlos debajo del boton).
hl.window_rule({
    match  = { class = "^(steam)$", initial_title = "^(.{1,4}|.{6,}|[^S].{4}|S[^t].{3}|St[^e].{2}|Ste[^a].|Stea[^m])$" },
    float  = true,
    center = true,
})
-- Menus de la barra (ventanas sin titulo): flotan donde los pone Steam, debajo del boton
hl.window_rule({ match = { class = "^(steam)$", initial_title = "^$" }, float = true })
-- Lista de amigos: finita y vertical
hl.window_rule({
    match  = { class = "^(steam)$", initial_title = "^(Friends List)$" },
    float  = true,
    size   = "340 760",
    center = true,
})

-- Ignore maximize requests from apps
hl.window_rule({
    name  = "suppress-maximize-events",
    match = { class = ".*" },
    suppress_event = "maximize",
})

-- Fix some dragging issues with XWayland
hl.window_rule({
    name  = "fix-xwayland-drags",
    match = {
        class      = "^$",
        title      = "^$",
        xwayland   = true,
        float      = true,
        fullscreen = false,
        pin        = false,
    },
    no_focus = true,
})


------------------------------
---- POP UPS AND DIALOGUES ----
------------------------------

hl.window_rule({
    match  = { title = "^(Save As|Save a File|Pick Files)$" },
    float  = true,
    size   = "monitor_w*0.5 monitor_h*0.6",
    center = true,
})

-- Selector de archivos del portal GTK (Guardar/Abrir de LibreWolf, etc.): rectangulo horizontal
hl.window_rule({
    match  = { class = "^(xdg-desktop-portal-gtk)$" },
    float  = true,
    size   = "monitor_w*0.55 monitor_h*0.6",
    center = true,
})

hl.window_rule({
    match = { initial_title = "(Open Files)" },
    float = true,
    size  = "monitor_w*0.7 monitor_h*0.6",
})

-- Qalculate!: flota centrado, rectangulo vertical
hl.window_rule({ match = { class = "^(qalculate-gtk)$" }, float = true, size = "480 780", center = true })
