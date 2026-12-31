# Control Center and GTK development

[All guides](../README.md) · [LinuxUtilities](../../README.md)

## Shortcut Cheat Sheet

For the full list of shortcuts (AwesomeWM keys, gromit/presenter controls, mouse side buttons, widget clicks, shell navigation, and interactive browse controls), use:

- File: [Shortcut reference](SHORTCUTS_CHEATSHEET.md)
- Utility tab button: `Shortcut Cheat Sheet`

## Desktop GUI Control Center

For a new AwesomeWM desktop on Debian or Ubuntu, run `./install-desktop --check`
to simulate package installation. The optional `./install-desktop --install`
downloads several GB, installs CKE with Whisper and Kokoro, enables a user speech
service and backs up and replaces the Awesome configuration. Read the
[setup notes](../control-center/README.md#installation) first.

See the [Control Center tour and calendar concept](../control-center/README.md).

Mouse button 9 opens **Night Light** by default. You can also run
`~/Programs/bin/linux_control_center --panel night-light`.

![Night Light with Reading selected](../night-light-reading.png)

Use the three sliders together. The brightness slider dims the image on top of
the hardware backlight, so 100% leaves your brightness keys in control. Contrast
changes midtones while keeping black and white fixed. Check the grayscale strip
to see how much detail you can distinguish.

| Preset | Temperature | Software brightness | Contrast |
| --- | ---: | ---: | ---: |
| [Daylight · Reset](../night-light-daylight.png) | 6500 K | 100% | 100% |
| Evening | 4200 K | 80% | 100% |
| Reading | 3200 K | 60% | 90% |
| [Late night](../night-light-late-night.png) | 2200 K | 40% | 85% |

Manual changes replace the XRandR color curves on all active displays. Reset
restores a neutral curve. Automatic warmth hands control to Redshift and uses
its own brightness and contrast. Moving any slider pauses automatic warmth.
Screenshots show the controls before the display applies the color curve.
Run `make night-display-test` to verify the curves under Xvfb.

### Control Center features

- `src/control-center/linux_control_center.c`: GTK4 desktop app with:
  - Screenshot browser (multi-select thumbnails, search, open folder, delete selected)
  - Event-controller annotation canvas (Select/Arrow/Line/Rect/Callout/Text/Step tools)
  - Top tool row + quick-style ribbon with horizontal scrolling
  - Right dock per-tool properties and save/export actions
  - Keyboard shortcuts: `Ctrl+A` select all, `Delete`, `Esc`, `Ctrl+Scroll` zoom
- `build_linux_control_center.sh`: Build helper for the GTK4 app.
- GTK4 migration notes: `docs/GTK4_MIGRATION_NOTES.md`

Build/run:

```bash
sudo apt install libgtk-4-dev libxrandr-dev pkg-config
./build_linux_control_center.sh
./build/bin/linux_control_center
# optional install target for AwesomeWM/global launchers
./build_linux_control_center.sh --install
~/Programs/bin/linux_control_center
# recommended explicit root argument
~/Programs/bin/linux_control_center ~/Workspace/LinuxUtilities
```

If screenshot icons/styles look missing after an update, restart using one explicit binary and reset UI state once:

```bash
pkill -f linux_control_center || true
~/Programs/bin/linux_control_center ~/Workspace/LinuxUtilities
mv ~/.config/linuxutilities/control_center_gtk4.ini \
   ~/.config/linuxutilities/control_center_gtk4.ini.bak.$(date +%s)
```

## GTK DSL Starter (Box/Grid Mapping)

- `src/gtk-dsl/gtk_dsl_demo.c`: A small declarative GTK4 runtime that reads a `.gdsl` file and maps:
  - `type=box` -> `GtkBox`
  - `type=grid` -> `GtkGrid`
  - `type=label|button|switch|scale|separator` -> matching GTK widgets
- `dsl/workbench.gdsl`: Example layout file you can edit for your own launcher/panels.
- `build_gtk_dsl_demo.sh`: Build helper.

Build/run:

```bash
sudo apt install libgtk-4-dev libxrandr-dev pkg-config
./build_gtk_dsl_demo.sh
./build/bin/gtk_dsl_demo dsl/workbench.gdsl
# optional install target
./build_gtk_dsl_demo.sh --install
~/Programs/bin/gtk_dsl_demo dsl/workbench.gdsl
```

DSL quick notes:

- Parenting/layout:
  - `parent=<id>` to attach under another widget.
  - Inside `box`: use `expand`, `fill`, `padding`.
  - Inside `grid`: use `left`, `top`, `width`, `height`.
- Styling and sizing:
  - `class=<css_class>`
  - `margin`, `margin_top`, `margin_bottom`, `margin_start`, `margin_end`
  - `hexpand`, `vexpand`, `halign`, `valign`
- Actions:
  - For buttons: `on_click=<shell command>`
  - For switches: `on_toggle_on=<cmd>`, `on_toggle_off=<cmd>`
