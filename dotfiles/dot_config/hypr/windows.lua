-- Window rules: hl.window_rule({ name, match = { class/title = regex }, <effect> = value })

-- Apps (terminals) may ask to start maximized, covering the tile instead of splitting; ignore that. SUPER+F still fullscreens.
hl.window_rule({ name = "suppress-maximize", match = { class = ".*" }, suppress_event = "maximize" })

-- Telegram asks for focus on every new message (misc.focus_on_activate is on, for links and Settings): it only
-- gets marked urgent. Class may carry a ._<hash> suffix (Telegram's own launcher entry, see install.sh).
hl.window_rule({ name = "telegram-no-focus-steal", match = { class = "^(org\\.telegram\\.desktop.*)$" }, suppress_event = "activatefocus" })

-- Games may tear (general.allow_tearing) for lower latency.
hl.window_rule({ name = "tearing-steam-games", match = { class = "^(steam_app_.*)$" }, immediate = true })
hl.window_rule({ name = "tearing-gamescope",   match = { class = "^(gamescope)$" },     immediate = true })

-- Small settings dialogs float.
for _, class in ipairs({ "nm-connection-editor", "org.fcitx.fcitx5-config-qt" }) do
  hl.window_rule({ name = "float-" .. class, match = { class = "^(" .. class .. ")$" }, float = true })
end
hl.window_rule({ name = "float-steam-dialogs", match = { class = "^(steam)$", title = "^(Friends List|Steam Settings)$" }, float = true })

-- Files' Space preview (Sushi) floats over Files at its own size instead of opening a new tile (user decision).
hl.window_rule({ name = "sushi-preview", match = { class = "^(org\\.gnome\\.NautilusPreviewer)$" }, float = true, center = true })

-- The Windows VM (fw-windows, sdl-freerdp) opens full screen (user decision): its window first maps at a fixed 1024x768,
-- so it floated, and growing it later left the old picture drawn on top. FreeRDP's own /f can't (it reads the screen as
-- 128x128 on Wayland and refuses to connect). SUPER+F gives a normal tile.
hl.window_rule({ name = "windows-vm-fullscreen", match = { class = "^(com\\.freerdp\\.client\\.sdl3)$" }, fullscreen = true })
-- Android Emulator (XWayland): floating lets it turn its window landscape/portrait with the device; tiled it can't, and
-- the rotated screen is drawn inside the old frame. Floated, it can open tiny: the size gives it a phone-sized start, which it then fits its device into (user decision).
-- Both its windows open titled "Emulator" (the device's title comes later); the side toolbar already floats by itself,
-- so float = false picks the device window and the toolbar keeps its own size.
hl.window_rule({
  name = "android-emulator",
  match = { class = "^(Emulator)$", float = false },
  float = true,
  size = { "430", "908" },
  center = true,
})

-- Jarvis windows (Ask / Work on repo / crash Diagnose) float in the middle; plain Claude/OpenCode windows tile.
hl.window_rule({
  name = "jarvis",
  match = { class = "^(fw13\\.jarvis)$" },
  float = true,
  size = { "(monitor_w*0.6)", "(monitor_h*0.7)" },
  center = true,
})

-- Notification Center (bar bell): slides in from the right edge, like macOS
hl.layer_rule({ name = "fw-notification-center-slide", match = { namespace = "^fw-notification-center$" },
                animation = "slide right" })
