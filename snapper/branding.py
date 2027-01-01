#!/usr/bin/env python3
"""Generate Snapper's branding from tunaos.toml (epic #5317).

Everything a fork changes to rebrand Snapper is configuration:

  [project]                   name, id (os-release VENDOR_NAME, asset names)
  [defaults.branding]         homepage, documentation, support, bug_report
  [[sibling_images]] snapper  branding = { accent, gnome_accent, plymouth, ... }

and the drawn assets that tunaos_config.branding_assets() locates from the
project id (the wallpaper and logo the variants use). This script names no
project, URL or asset path of its own.

Usage: branding.py --out DIR [--root ROOT] [--config TOML] [--image-id ID]

DIR receives:
  95_branding.gschema.override        GNOME runtime schema override
  95_tuna_branding.gschema.override   Tuna session schema override
  zz_pantheon_branding.gschema.override  Pantheon session schema override
  kdeglobals                          the KDE accent, read from /etc/xdg
  os-release.env                      VENDOR_NAME, LOGO and URLs for os-release
  snap-files.tsv                      <snap name> <path in the snap> <file in DIR>
  wallpaper.<ext>, logo.<ext>         copies of the located assets
  (logo.png                           drawn from the logo by ci.sh brand_generate)
  session branding configs            Xfce, COSMIC, Niri, Pantheon, Tuna files
"""
from __future__ import annotations

import argparse
import importlib.util
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent

_ELEMENTARY_ACCENTS = {
    "blue": "blueberry",
    "teal": "mint",
    "green": "lime",
    "yellow": "banana",
    "orange": "orange",
    "red": "strawberry",
    "pink": "bubblegum",
    "purple": "grape",
    "slate": "slate",
}


def load_config_lib(root: Path):
    spec = importlib.util.spec_from_file_location("snapper_branding_config", root / "scripts/lib/tunaos_config.py")
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    return lib


def gvariant_string(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _hex_rgb(accent: str) -> tuple[int, int, int]:
    return int(accent[1:3], 16), int(accent[3:5], 16), int(accent[5:7], 16)


def _rgba_hex(r: int, g: int, b: int, alpha: int = 255) -> str:
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}{max(0, min(255, alpha)):02X}"


def _scale_rgb(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (int(rgb[0] * factor), int(rgb[1] * factor), int(rgb[2] * factor))


def _contrast_fg(rgb: tuple[int, int, int]) -> str:
    luma = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    return "#000000FF" if luma > 140 else "#FFFFFFFF"


def _cosmic_accent_ron(accent: str) -> tuple[str, str, str]:
    rgb = _hex_rgb(accent)
    base = _rgba_hex(*rgb)
    hover = _rgba_hex(*_scale_rgb(rgb, 0.90))
    pressed = _rgba_hex(*_scale_rgb(rgb, 0.65))
    disabled = _rgba_hex(*rgb, 128)
    on = _contrast_fg(rgb)
    on_disabled = _rgba_hex(*_scale_rgb(rgb, 0.55))
    disabled_border = _rgba_hex(*rgb, 128)
    theme_component = (
        "(\n"
        f'    base: "{base}",\n'
        f'    hover: "{hover}",\n'
        f'    pressed: "{pressed}",\n'
        f'    selected: "{hover}",\n'
        f'    selected_text: "{base}",\n'
        f'    focus: "{base}",\n'
        f'    divider: "{on}",\n'
        f'    on: "{on}",\n'
        f'    disabled: "{disabled}",\n'
        f'    on_disabled: "{on_disabled}",\n'
        f'    border: "{base}",\n'
        f'    disabled_border: "{disabled_border}",\n'
        ")\n"
    )
    opt_hex = f'Some("{base}")\n'
    return opt_hex, opt_hex, theme_component


def _cosmic_bg_ron(wallpaper_path: str) -> str:
    return (
        "(\n"
        '    output: "all",\n'
        f'    source: Path("{wallpaper_path}"),\n'
        "    filter_by_theme: false,\n"
        "    rotation_frequency: 300,\n"
        "    transition_duration: 500,\n"
        "    filter_method: Lanczos,\n"
        "    scaling_mode: Zoom,\n"
        "    sampling_method: Alphanumeric,\n"
        ")\n"
    )


def _xfce_panel_xml(logo_icon: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>

<channel name="xfce4-panel" version="1.0">
  <property name="configver" type="int" value="2"/>
  <property name="panels" type="array">
    <value type="int" value="1"/>
    <value type="int" value="2"/>
    <property name="dark-mode" type="bool" value="true"/>
    <property name="panel-1" type="empty">
      <property name="position" type="string" value="p=6;x=0;y=0"/>
      <property name="length" type="uint" value="100"/>
      <property name="position-locked" type="bool" value="true"/>
      <property name="icon-size" type="uint" value="16"/>
      <property name="size" type="uint" value="26"/>
      <property name="plugin-ids" type="array">
        <value type="int" value="1"/>
        <value type="int" value="2"/>
        <value type="int" value="3"/>
        <value type="int" value="4"/>
        <value type="int" value="5"/>
        <value type="int" value="6"/>
        <value type="int" value="7"/>
        <value type="int" value="8"/>
        <value type="int" value="9"/>
        <value type="int" value="10"/>
      </property>
    </property>
    <property name="panel-2" type="empty">
      <property name="autohide-behavior" type="uint" value="1"/>
      <property name="position" type="string" value="p=10;x=0;y=0"/>
      <property name="length" type="uint" value="1"/>
      <property name="position-locked" type="bool" value="true"/>
      <property name="size" type="uint" value="48"/>
      <property name="plugin-ids" type="array">
        <value type="int" value="11"/>
        <value type="int" value="12"/>
        <value type="int" value="13"/>
        <value type="int" value="14"/>
        <value type="int" value="15"/>
        <value type="int" value="16"/>
        <value type="int" value="17"/>
        <value type="int" value="18"/>
      </property>
    </property>
  </property>
  <property name="plugins" type="empty">
    <property name="plugin-1" type="string" value="applicationsmenu">
      <property name="button-icon" type="string" value="{logo_icon}"/>
    </property>
    <property name="plugin-2" type="string" value="tasklist">
      <property name="grouping" type="uint" value="1"/>
    </property>
    <property name="plugin-3" type="string" value="separator">
      <property name="expand" type="bool" value="true"/>
      <property name="style" type="uint" value="0"/>
    </property>
    <property name="plugin-4" type="string" value="pager"/>
    <property name="plugin-5" type="string" value="separator">
      <property name="style" type="uint" value="0"/>
    </property>
    <property name="plugin-6" type="string" value="systray">
      <property name="square-icons" type="bool" value="true"/>
    </property>
    <property name="plugin-7" type="string" value="separator">
      <property name="style" type="uint" value="0"/>
    </property>
    <property name="plugin-8" type="string" value="clock"/>
    <property name="plugin-9" type="string" value="separator">
      <property name="style" type="uint" value="0"/>
    </property>
    <property name="plugin-10" type="string" value="actions"/>
    <property name="plugin-11" type="string" value="showdesktop"/>
    <property name="plugin-12" type="string" value="separator"/>
    <property name="plugin-13" type="string" value="launcher">
      <property name="items" type="array">
        <value type="string" value="xfce4-terminal-emulator.desktop"/>
      </property>
    </property>
    <property name="plugin-14" type="string" value="launcher">
      <property name="items" type="array">
        <value type="string" value="xfce4-file-manager.desktop"/>
      </property>
    </property>
    <property name="plugin-15" type="string" value="launcher">
      <property name="items" type="array">
        <value type="string" value="xfce4-web-browser.desktop"/>
      </property>
    </property>
    <property name="plugin-16" type="string" value="launcher">
      <property name="items" type="array">
        <value type="string" value="xfce4-appfinder.desktop"/>
      </property>
    </property>
    <property name="plugin-17" type="string" value="separator"/>
    <property name="plugin-18" type="string" value="directorymenu"/>
  </property>
</channel>
"""


def _gtk_accent_css(accent: str) -> str:
    return (
        f"@define-color accent_color {accent};\n"
        f"@define-color accent_bg_color {accent};\n"
        f"@define-color theme_selected_bg_color {accent};\n"
        f"@define-color selected_bg_color {accent};\n"
    )


def _niri_waybar_config(project_name: str) -> str:
    # No pulseaudio module. waybar 0.15 connects again at once when PulseAudio
    # refuses it, holds its lock meanwhile, and never draws the bar. pipewire-pulse
    # refuses every client while PipeWire is down, as it is here (#6044; run
    # 53110503218). Add the module when PipeWire runs.
    return f"""// -*- mode: jsonc -*-
{{
    "layer": "top",
    "position": "top",
    "height": 32,
    "spacing": 6,
    "modules-left": [
        "custom/brand",
        "niri/workspaces"
    ],
    "modules-center": [
        "niri/window"
    ],
    "modules-right": [
        "network",
        "clock",
        "tray"
    ],
    "custom/brand": {{
        "format": "  ",
        "tooltip-format": "{project_name}",
        "on-click": "fuzzel"
    }},
    "niri/workspaces": {{
        "format": "{{index}}"
    }},
    "niri/window": {{
        "max-length": 60
    }},
    "clock": {{
        "format": "{{:%a %b %d  %H:%M}}"
    }},
    "network": {{
        "format-ethernet": "eth",
        "format-wifi": "{{essid}}",
        "format-disconnected": "offline"
    }},
    "tray": {{
        "spacing": 8
    }}
}}
"""


def _niri_waybar_style(accent: str, logo_path: str) -> str:
    return f"""* {{
    font-family: "Font Awesome 6 Free", "DejaVu Sans", sans-serif;
    font-size: 13px;
}}

window#waybar {{
    background-color: rgba(20, 22, 28, 0.88);
    border-bottom: 2px solid {accent};
    color: #f4f4f6;
}}

#custom-brand {{
    background-image: url("{logo_path}");
    background-repeat: no-repeat;
    background-position: center;
    background-size: 18px 18px;
    min-width: 28px;
    margin: 4px 4px 4px 8px;
}}

#workspaces button {{
    padding: 0 8px;
    color: #b8bcc8;
    border-bottom: 2px solid transparent;
}}

#workspaces button.focused,
#workspaces button.active {{
    color: #ffffff;
    border-bottom: 2px solid {accent};
}}

#clock,
#network,
#tray {{
    padding: 0 10px;
}}
"""


def generate(root: Path, config_path: Path, image_id: str, out: Path) -> dict:
    lib = load_config_lib(root)
    config = lib.load(config_path)
    project = config["project"]
    urls = config["defaults"]["branding"]
    # The same accessor the variants use (plymouth inherited from
    # [defaults.branding] when the row has none).
    branding = lib.variant_branding(config, image_id)
    assets = lib.branding_assets(config, image_id, root)

    out.mkdir(parents=True, exist_ok=True)
    stem = f"{project['id']}-{image_id}"
    wall_suffix = assets["wallpaper"].suffix
    logo_suffix = assets["logo"].suffix
    wallpaper_name = f"{stem}{wall_suffix}"
    logo_name = f"{stem}{logo_suffix}"
    shutil.copyfile(assets["wallpaper"], out / f"wallpaper{wall_suffix}")
    shutil.copyfile(assets["logo"], out / f"logo{logo_suffix}")

    wallpaper_uri = gvariant_string(f"file:///usr/share/backgrounds/{wallpaper_name}")
    # Under backgrounds, not pixmaps: the greeter runs in the session snap,
    # whose layout binds /usr/share/backgrounds from the runtime snap. It could
    # not open a logo in pixmaps, and Ubuntu's gnome-shell then built no login
    # dialog at all (run 51796566060: "Argument child may not be null").
    logo_path = gvariant_string(f"/usr/share/backgrounds/{logo_name}")
    accent_name = gvariant_string(branding["gnome_accent"])
    accent_hex = branding["accent"]
    accent_nodash = accent_hex.lstrip("#").lower()
    elem_stylesheet = f"io.elementary.stylesheet.{_ELEMENTARY_ACCENTS.get(branding['gnome_accent'], 'blueberry')}"

    header = (
        f"# Generated by snapper/branding.py from {config_path.name}: "
        f"[project] {project['name']}, sibling {image_id} branding. Do not edit.\n\n"
    )

    # GNOME runtime override: covers GDM/GNOME Shell (:ubuntu, :GNOME-Greeter).
    gnome_sections = []
    for suffix in ("", ":ubuntu", ":GNOME-Greeter"):
        gnome_sections.append(f"[org.gnome.desktop.background{suffix}]\npicture-uri={wallpaper_uri}\npicture-uri-dark={wallpaper_uri}\n")
    for suffix in ("", ":ubuntu"):
        gnome_sections.append(f"[org.gnome.desktop.screensaver{suffix}]\npicture-uri={wallpaper_uri}\n")
        gnome_sections.append(f"[org.gnome.desktop.interface{suffix}]\naccent-color={accent_name}\n")
        # The favourites of the runtime name snaps that Snapper does not seed.
        gnome_sections.append(f"[org.gnome.shell{suffix}]\nfavorite-apps=['org.gnome.Nautilus.desktop']\n")
    gnome_sections.append(f"[org.gnome.login-screen]\nlogo={logo_path}\n")
    (out / "95_branding.gschema.override").write_text(header + "\n".join(gnome_sections))

    # Tuna session override: Tuna:GNOME stages gsettings-desktop-schemas only.
    tuna_sections = []
    for suffix in ("", ":Tuna"):
        tuna_sections.append(
            f"[org.gnome.desktop.background{suffix}]\n"
            f"picture-options='zoom'\n"
            f"picture-uri={wallpaper_uri}\n"
            f"picture-uri-dark={wallpaper_uri}\n"
        )
        tuna_sections.append(f"[org.gnome.desktop.interface{suffix}]\naccent-color={accent_name}\n")
    (out / "95_tuna_branding.gschema.override").write_text(header + "\n".join(tuna_sections))

    # Pantheon override: sorts after elementary-default-settings' default-settings.gschema.override.
    pantheon_sections = []
    for suffix in ("", ":Pantheon"):
        pantheon_sections.append(
            f"[org.gnome.desktop.background{suffix}]\n"
            f"picture-options='zoom'\n"
            f"picture-uri={wallpaper_uri}\n"
            f"picture-uri-dark={wallpaper_uri}\n"
        )
        pantheon_sections.append(f"[org.gnome.desktop.screensaver{suffix}]\npicture-uri={wallpaper_uri}\n")
        pantheon_sections.append(
            f"[org.gnome.desktop.interface{suffix}]\n"
            f"accent-color={accent_name}\n"
            f"gtk-theme={gvariant_string(elem_stylesheet)}\n"
        )
    (out / "zz_pantheon_branding.gschema.override").write_text(header + "\n".join(pantheon_sections))

    (out / "pantheon-gtk4-settings.ini").write_text(
        "[Settings]\n"
        "gtk-decoration-layout=close:maximize\n"
        f"gtk-theme-name = {elem_stylesheet}\n"
        "gtk-icon-theme-name = elementary\n"
        "gtk-sound-theme-name = elementary\n"
        "gtk-font-name = Inter 9\n"
    )

    # Xfce branding files.
    (out / "xfce-panel-default.xml").write_text(_xfce_panel_xml(stem))
    gtk_css = _gtk_accent_css(accent_hex)
    (out / "gtk3-branding.css").write_text(gtk_css)
    (out / "gtk4-branding.css").write_text(gtk_css)

    # COSMIC branding files.
    (out / "cosmic-bg.ron").write_text(_cosmic_bg_ron(f"/usr/share/cosmic/{wallpaper_name}"))
    opt_accent, opt_hint, theme_accent = _cosmic_accent_ron(accent_hex)
    (out / "cosmic-opt-accent.ron").write_text(opt_accent)
    (out / "cosmic-opt-hint.ron").write_text(opt_hint)
    (out / "cosmic-theme-accent.ron").write_text(theme_accent)
    # The resolved theme declares window_hint as a plain palette Srgb; only the
    # builder reads a hex string there (cosmic-theme/src/model/theme.rs).
    hint = ", ".join(f"{name}: {value / 255:.6f}" for name, value in zip(("red", "green", "blue"), _hex_rgb(accent_hex)))
    (out / "cosmic-theme-hint.ron").write_text(f"Some(({hint}))\n")

    # Niri branding files.
    (out / "niri-branding.kdl").write_text(
        f'spawn-at-startup "swaybg" "-m" "fill" "-i" "/usr/share/niri/{wallpaper_name}"\n'
        'spawn-at-startup "mako"\n'
        "hotkey-overlay {\n"
        "    skip-at-startup\n"
        "}\n"
        "layout {\n"
        "    focus-ring {\n"
        f'        active-color "{accent_hex}"\n'
        "    }\n"
        "}\n"
    )
    (out / "niri-waybar-config.jsonc").write_text(_niri_waybar_config(project["name"]))
    (out / "niri-waybar-style.css").write_text(_niri_waybar_style(accent_hex, f"/usr/share/niri/{stem}.png"))
    (out / "niri-fuzzel.ini").write_text(
        "[colors]\n"
        f"selection={accent_nodash}ff\n"
        "selection-text=ffffffff\n"
        f"match={accent_nodash}ff\n"
        f"border={accent_nodash}ff\n"
    )
    (out / "niri-mako.conf").write_text(f"border-color={accent_hex}\nbackground-color=#14161ce0\ntext-color=#f4f4f6\n")

    red, green, blue = _hex_rgb(accent_hex)
    (out / "kdeglobals").write_text(f"[General]\nAccentColor={red},{green},{blue}\n")

    os_release = {
        "VENDOR_NAME": project["name"],
        "HOME_URL": urls["homepage"],
        "DOCUMENTATION_URL": urls["documentation"],
        "SUPPORT_URL": urls["support"],
        "BUG_REPORT_URL": urls["bug_report"],
        "LOGO": stem,
        "ANSI_COLOR": f"38;2;{red};{green};{blue}",
    }
    (out / "os-release.env").write_text("".join(f'{k}="{v}"\n' for k, v in os_release.items()))

    wall_src = f"wallpaper{wall_suffix}"
    logo_src = f"logo{logo_suffix}"
    hicolor_dest = f"usr/share/icons/hicolor/scalable/apps/{stem}{logo_suffix}"

    # Into the snaps Snapper rebuilds (snapper/ci.sh brand_snap). The GNOME
    # dock's show-apps button draws the icon theme's
    # view-app-grid-ubuntu-symbolic, so the project logo takes that name; a
    # symbolic icon is drawn as a mask.
    #
    # Xfce and Niri take the logo as a PNG: GTK 3 in a snap draws no SVG. Its
    # loader, glycin-svg, needs librsvg, which the base does not have, and it
    # does not get the snap's LD_LIBRARY_PATH (#5652).
    rows = [
        # GNOME
        ("gnome-desktop-runtime", f"usr/share/backgrounds/{wallpaper_name}", wall_src),
        ("ubuntu-desktop-session", f"usr/share/backgrounds/{wallpaper_name}", wall_src),
        ("gnome-desktop-runtime", f"usr/share/backgrounds/{logo_name}", logo_src),
        ("gnome-desktop-runtime", "usr/share/icons/Yaru/scalable/actions/view-app-grid-ubuntu-symbolic.svg", logo_src),
        ("gnome-desktop-runtime", "usr/share/glib-2.0/schemas/95_branding.gschema.override", "95_branding.gschema.override"),
        # Pantheon
        ("pantheon-desktop-session", f"usr/share/backgrounds/{wallpaper_name}", wall_src),
        ("pantheon-desktop-session", "usr/share/backgrounds/elementaryos-default", wall_src),
        ("pantheon-desktop-session", f"usr/share/pixmaps/{logo_name}", logo_src),
        ("pantheon-desktop-session", hicolor_dest, logo_src),
        ("pantheon-desktop-session", "etc/gtk-4.0/settings.ini", "pantheon-gtk4-settings.ini"),
        ("pantheon-desktop-session", "usr/share/glib-2.0/schemas/zz_pantheon_branding.gschema.override", "zz_pantheon_branding.gschema.override"),
        # Xfce
        ("xfce-desktop-session", f"usr/share/xfce4/backdrops/{wallpaper_name}", wall_src),
        ("xfce-desktop-session", "usr/share/xfce4/backdrops/xubuntu-wallpaper.png", wall_src),
        ("xfce-desktop-session", f"usr/share/pixmaps/{stem}.png", "logo.png"),
        ("xfce-desktop-session", "etc/xdg/xfce4/panel/default.xml", "xfce-panel-default.xml"),
        ("xfce-desktop-session", "etc/xdg/gtk-3.0/gtk.css", "gtk3-branding.css"),
        # COSMIC
        ("cosmic-desktop-session", f"usr/share/cosmic/{wallpaper_name}", wall_src),
        ("cosmic-desktop-session", f"usr/share/pixmaps/{logo_name}", logo_src),
        ("cosmic-desktop-session", hicolor_dest, logo_src),
        ("cosmic-desktop-session", "usr/share/cosmic/com.system76.CosmicBackground/v1/all", "cosmic-bg.ron"),
        ("cosmic-desktop-session", "usr/share/cosmic/com.system76.CosmicBackground.Dark/v1/all", "cosmic-bg.ron"),
        ("cosmic-desktop-session", "usr/share/cosmic/com.system76.CosmicBackground.Light/v1/all", "cosmic-bg.ron"),
        # Niri
        ("niri-desktop-session", f"usr/share/niri/{wallpaper_name}", wall_src),
        ("niri-desktop-session", f"usr/share/niri/{stem}.png", "logo.png"),
        ("niri-desktop-session", f"usr/share/pixmaps/{logo_name}", logo_src),
        ("niri-desktop-session", hicolor_dest, logo_src),
        ("niri-desktop-session", "usr/share/niri/branding.kdl", "niri-branding.kdl"),
        ("niri-desktop-session", "etc/xdg/waybar/config.jsonc", "niri-waybar-config.jsonc"),
        ("niri-desktop-session", "etc/xdg/waybar/style.css", "niri-waybar-style.css"),
        ("niri-desktop-session", "etc/xdg/fuzzel/fuzzel.ini", "niri-fuzzel.ini"),
        ("niri-desktop-session", "etc/xdg/mako/config", "niri-mako.conf"),
        # Tuna
        ("tuna-desktop-session", f"usr/share/backgrounds/{wallpaper_name}", wall_src),
        ("tuna-desktop-session", f"usr/share/pixmaps/{logo_name}", logo_src),
        ("tuna-desktop-session", hicolor_dest, logo_src),
        ("tuna-desktop-session", "etc/xdg/gtk-4.0/gtk.css", "gtk4-branding.css"),
        ("tuna-desktop-session", "usr/share/glib-2.0/schemas/95_tuna_branding.gschema.override", "95_tuna_branding.gschema.override"),
    ]
    for mode in ("Dark", "Light"):
        rows.extend([
            ("cosmic-desktop-session", f"usr/share/cosmic/com.system76.CosmicTheme.{mode}.Builder/v2/accent", "cosmic-opt-accent.ron"),
            ("cosmic-desktop-session", f"usr/share/cosmic/com.system76.CosmicTheme.{mode}.Builder/v2/window_hint", "cosmic-opt-hint.ron"),
            ("cosmic-desktop-session", f"usr/share/cosmic/com.system76.CosmicTheme.{mode}/v2/accent", "cosmic-theme-accent.ron"),
            ("cosmic-desktop-session", f"usr/share/cosmic/com.system76.CosmicTheme.{mode}/v2/accent_text", "cosmic-opt-accent.ron"),
            ("cosmic-desktop-session", f"usr/share/cosmic/com.system76.CosmicTheme.{mode}/v2/window_hint", "cosmic-theme-hint.ron"),
        ])

    (out / "snap-files.tsv").write_text("".join(f"{snap}\t{dest}\t{src}\n" for snap, dest, src in rows))
    return {"wallpaper": wallpaper_name, "logo": logo_name, "accent": accent_hex}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=HERE.parent)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--image-id", default="snapper")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = generate(args.root, args.config or args.root / "tunaos.toml", args.image_id, args.out)
    print(f"branding: {result}")


if __name__ == "__main__":
    main()
