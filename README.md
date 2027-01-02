<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/antshiv/antshiv-robotics-on-dark.svg">
    <img src="assets/antshiv/antshiv-robotics-on-light.svg" width="298" alt="Antshiv Robotics">
  </picture>
</p>

# LinuxUtilities

LinuxUtilities brings the Linux shell, local AI and networked compute into one desktop workspace. Our mission is to help more people use Linux by making everyday tools easy to discover, run and automate.

[Install](#install) · [Keyboard shortcuts](#keyboard-shortcuts) · [Guides](docs/README.md) · [Online manual](https://linuxutilities.antshiv.com/) · [Source map](#source-map)

![LinuxUtilities Control Center with the searchable sidebar and zoomable keyboard guide](docs/control-center/screenshots/shortcuts.png)

## Headless agent API

Build the standalone C binary with `./build_agent.sh`. Run `build/bin/linuxutilities-api get /v1/capabilities` for available JSON operations or `build/bin/linuxutilities-api serve` for local HTTP over a Unix socket. The binary uses libc and Linux interfaces and works without Python, GTK, a display or a desktop login. See the [agent API guide](docs/_pages/portable.html#agent-api).

## Explore the desktop

| Display comfort | Calendar and notes |
| --- | --- |
| [![Night Light with warmth, brightness and contrast controls](docs/control-center/screenshots/night-light.png)](docs/control-center/screenshots/night-light.png) | [![Calendar with a five-day timeline and a link to Day Notes](docs/control-center/screenshots/calendar.png)](docs/control-center/screenshots/calendar.png) |
| Adjust warmth, brightness and contrast together. [Set up break reminders](docs/desktop-install.md). | Pick a date, plan time blocks and [write or dictate notes](docs/control-center/README.md). |
| **Prompter** | **Personal AI Studio** |
| [![Prompter with two selected paragraphs and draggable markers](docs/control-center/screenshots/prompter.png)](docs/control-center/screenshots/prompter.png) | [![Personal AI Studio with speech, OCR and dataset tools](docs/assets/screenshots/studio/dashboard.png)](docs/assets/screenshots/studio/dashboard.png) |
| Drag a paragraph to reorder a script. Click a marker to jump the reader to that line. [Presentation guide](docs/guides/presenting.md). | Open `linuxutilities lab` to review dictation, try [OCR on a sample invoice](docs/assets/screenshots/studio/document.png) and explore datasets. |

## Install

### Keep your current desktop

[Portable installation guide](https://antshiv.github.io/LinuxUtilities/portable.html) · [Public signing key](https://antshiv.github.io/LinuxUtilities/apt/linuxutilities.asc)

For Debian 12+, Ubuntu 24.04+ and Mint 22+ with Python 3.11 or newer, add the project’s signed APT source once. Requires curl. The signing key is embedded in this repository’s source file.

```bash
(
  set -e
  tmp=$(mktemp -d)
  cd "$tmp"
  curl -fsSLO https://antshiv.github.io/LinuxUtilities/apt/linuxutilities.sources
  echo '6623ef0293cae3f9e57fb97aa3f82153797f7b8967ab18c8c7e710a143f40682  linuxutilities.sources' | sha256sum -c -
  sudo install -m 0644 linuxutilities.sources /etc/apt/sources.list.d/linuxutilities.sources
  sudo apt update
  sudo apt install linuxutilities
)
```

Open **LinuxUtilities** from Applications or run `linuxutilities`. Choose **Keyboard shortcuts** to copy a command and assign keys in your desktop settings. Choose **AI Engines** to prepare C-Kernel-Engine and your first model as your own user. Run `linuxutilities doctor` for dependency checks.

From a checkout on other distributions, run `./install-desktop --check-portable` and then `./install-desktop --portable`. This installs a launcher for your account and keeps the checkout in place. Fedora and Arch dependency suggestions are experimental. The portable profile runs GTK tools on X11 and Wayland. Global X11 overlays, window layouts and Terminator pane automation are specific to the full profile.

### Full AwesomeWM desktop

The full desktop targets **Linux Mint 22 or Ubuntu 24.04 on X11**. Use a regular account with Git, sudo, PipeWire and a systemd user session. The optional local speech stack needs an x86-64 CPU with AVX2 and FMA, Python 3.11–3.13 and several GB for models.

Setup installs APT packages and backs up your AwesomeWM configuration before replacing managed files. It creates `~/Workspace` for projects, `~/Software` for third-party source and `~/Programs` for local installations.

```bash
mkdir -p "$HOME/Workspace" &&
git clone https://github.com/antshiv/LinuxUtilities.git "$HOME/Workspace/LinuxUtilities" &&
cd "$HOME/Workspace/LinuxUtilities" &&
./install-desktop --install
```

The voice client installs without PyTorch or model downloads. Refresh reads local status. Use **Native ASR** for prepared workers. **Local build…** asks before downloading CPU PyTorch. For a headless source build, use `linuxutilities engines run MODEL --build-tools`. Debian source builds may require `python3-venv build-essential cmake libssl-dev`.

For a smaller install, use `./install-desktop --install --without-voice` in the checkout. To preview the package plan first, run `./install-desktop --check`.

Choose **Awesome** at login. If you're already using AwesomeWM, save your work and press **Super+Ctrl+R** to reload. Open Control Center with `~/.local/bin/linuxutilities`. Keep the checkout in place for updates.

[Installation, updates and rollback](docs/desktop-install.md) · [Voice-only setup](docs/guides/voice.md) · [Build the GTK apps](docs/guides/development.md)

## Keyboard shortcuts

These bindings ship with the AwesomeWM profile. Other desktops use their own shortcut settings.

**Super** is the Windows or Start key on most keyboards.

| Key | Action |
| --- | --- |
| **Super+S** | Open the searchable shortcut guide. Use Ctrl+wheel to zoom. |
| **Super+R** | Find an application, setting or command. |
| **Super+C** | Open or return to [Workspace Command Center](docs/desktop-install.md#inspect-running-workspaces). |
| **Super+V** | Start dictation. Press again to minimize or restore a live take. |
| **Super+Shift+W** | Move workspaces between the laptop and external monitor. |
| **Ctrl+K** | Search the Control Center sidebar. Press Enter to open the first match. |

[All shortcuts](docs/guides/SHORTCUTS_CHEATSHEET.md) · [Watch a dictation demo](docs/assets/voice/super-v.gif)

## Source map

| Directory | What lives here |
| --- | --- |
| [src/control-center](src/control-center/) | GTK4 application, sidebar, settings panels and editors |
| [src/cursor-spotlight](src/cursor-spotlight/) · [src/gtk-dsl](src/gtk-dsl/) | X11 spotlight and GTK layout demo |
| [linuxutils](linuxutils/) · [rc.lua](rc.lua) | AwesomeWM modules, key bindings and startup configuration |
| [scripts](scripts/) · [terminator_plugins](terminator_plugins/) | Voice, workspace, network, presentation and terminal integrations |
| [webapps](webapps/) | Presenter Canvas, Storyboard and browser teleprompter. Open with `linuxutilities web`. |
| [assets](assets/) · [icons](icons/) | Interface artwork, browser tools, fonts and [Antshiv Robotics logos](assets/antshiv/) |
| [config](config/) · [dsl](dsl/) | Configuration examples and interface layouts |
| [packaging](packaging/) · [android](android/) | Voice packaging and the Android companion |
| [tests](tests/) · [docs](docs/README.md) | Automated checks, guides and manual sources |

From the repository root, run `make help` to list build and deployment targets. Run `bash tests/run_fast.sh` for the local checks. See the [command reference](docs/guides/commands.md) for individual tools.
