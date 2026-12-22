# LinuxUtilities on a new laptop

The full desktop targets Ubuntu 24.04 and Linux Mint 22 on X11. Run as your normal user with sudo, Git, a working PipeWire session, systemd user services, Internet access and several GB available. For local speech use an x86-64 CPU with AVX2 and FMA and Python 3.11–3.13. An Awesome login session is required for its global shortcuts.

## First install

```bash
git clone https://github.com/antshiv/LinuxUtilities.git && ./LinuxUtilities/install-desktop --install
```

If already cloned, run `./install-desktop --install` from that directory. To simulate the APT plans first, run `./install-desktop --check`. For just the desktop use `./install-desktop --install --without-voice`. This skips the speech package and model setup and preserves an existing speech installation.

APT installs the desktop dependencies. LinuxUtilities builds Control Center and sets up the CKE voice package, Whisper and the local Kokoro service. Model downloads run as your user. Setup stages and validates the Awesome configuration before switching. Your old configuration is retained next to it under `~/.config/awesome.backup-*`. Managed files are rc.lua, linuxutils and icons. Other files are copied forward. Keep the checkout at its installed path. If you move it, rerun setup from the new path.

Choose Awesome at login. In an existing Awesome session, press **Start+Ctrl+R** to reload after saving work. The installer leaves the running session alone. The default login session and system Awesome files are unchanged.

| Command or key | Result |
| --- | --- |
| `~/.local/bin/linuxutilities` | Control Center |
| `linuxutilities notes` | Day Notes with calendar and scratchpad |
| `linuxutilities --panel printers` | Printer setup, print queue and scanner |
| `linuxutilities --panel layout` | Configure workspaces and startup |
| `linuxutilities doctor` | Check dictation prerequisites in X11 |
| `linuxutilities hands-free` | Start hands-free commands. Say “stop listening” to exit. |
| Start+S / Start+R | Shortcut guide / launcher |
| Start+V / Start+Shift+V | Dictation / speech in supported apps |

If the shell has not picked up the new PATH, use the full path under `~/.local/bin`. Your documents, passwords, SSH keys, profiles, printer pairings and remote agent accounts stay on their own machine. Set up the new laptop's destinations in Awesome Layout and Printers. No personal startup profile is enabled by default.

## Updating and restoring

Run `~/.local/bin/linuxutilities update` for a Git install. This requires a clean tracked tree, pulls fast-forward changes from the checkout's upstream and reruns setup. It remembers a desktop-only install. To add speech later run `~/.local/bin/linuxutilities setup`. Models already prepared are reused. Save local changes to managed Awesome files separately before updating.

To restore your old Awesome setup, rename the current configuration directory, move the desired timestamped backup back to `~/.config/awesome` and reload Awesome. Use your XDG configuration directory if customized. This restores the configuration only. To stop the optional voice service run `systemctl --user disable --now cke-kokoro.service`.

## Local Debian package

A build machine with the GTK 4, X11 and XRandR development libraries, pkg-config, build-essential and dpkg can run `./install-desktop --build-deb`. The GitHub checks also produce the **linuxutilities-desktop** artifact. Install the resulting package on a compatible system with `sudo apt install ./linuxutilities_*.deb` from a folder containing one matching package. Run `linuxutilities setup` as the desktop user for the Awesome configuration and voice models. For updates install the newer package with APT and repeat user setup. There is no public LinuxUtilities APT index configured by these commands.
