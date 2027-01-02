# LinuxUtilities on a new laptop

To keep your existing desktop, follow the [portable APT or source installation guide](https://antshiv.github.io/LinuxUtilities/portable.html).

The full desktop targets Ubuntu 24.04 and Linux Mint 22 on X11. Run as your normal user with sudo, Git, a working PipeWire session, systemd user services, Internet access and several GB available. For local speech use an x86-64 CPU with AVX2 and FMA and Python 3.11–3.13. An Awesome login session is required for its global shortcuts.

## First install

```bash
mkdir -p "$HOME/Workspace" &&
git clone https://github.com/antshiv/LinuxUtilities.git "$HOME/Workspace/LinuxUtilities" &&
"$HOME/Workspace/LinuxUtilities/install-desktop" --install
```

If already cloned, run `./install-desktop --install` from that directory. To simulate the APT plans first, run `./install-desktop --check`. For just the desktop use `./install-desktop --install --without-voice`. This skips the speech package and model setup and preserves an existing speech installation.

APT installs the desktop dependencies. LinuxUtilities builds Control Center and installs the CKE voice client. Setup installs the native Whisper worker when the distribution includes a compatible [release inventory](https://antshiv.github.io/LinuxUtilities/native-worker-delivery.html). Existing registered workers are kept. No compiler or ML framework is needed for worker inference. Setup stages and validates the Awesome configuration before switching. Your old configuration is retained next to it under `~/.config/awesome.backup-*`. Managed files are rc.lua, linuxutils and icons. Other files are copied forward. Keep the checkout at its installed path. If you move it, rerun setup from the new path.

Choose Awesome at login. In an existing Awesome session, press **Start+Ctrl+R** to reload after saving work. The installer leaves the running session alone. The default login session and system Awesome files are unchanged.

| Command or key | Result |
| --- | --- |
| `~/.local/bin/linuxutilities` | Control Center |
| `linuxutilities notes` | Day Notes with calendar and scratchpad |
| `linuxutilities --panel printers` | Printer setup, print queue and scanner |
| `linuxutilities --panel layout` | Configure workspaces and startup |
| `linuxutilities center` | Live workspace tree, fullscreen inspection and terminal preview |
| `linuxutilities doctor` | Check dictation prerequisites in X11 |
| `linuxutilities hands-free` | Start hands-free commands. Say “stop listening” to exit. |
| Start+S / Start+R | Shortcut guide / launcher |
| Start+V / Start+Shift+V | Dictation / speech in supported apps |

If the shell has not picked up the new PATH, use the full path under `~/.local/bin`. Your documents, passwords, SSH keys, profiles, printer pairings and remote agent accounts stay on their own machine. Set up the new laptop's destinations in Awesome Layout and Printers. No personal startup profile is enabled by default.

## Building software locally

Desktop setup and deployment create these folders in your home directory. Keep an existing checkout in its current location. To create just the folders without installing packages or configuring Awesome, run `linuxutilities folders init` (or `./linuxutilities folders init` from a checkout). Repeat it to restore missing directories. Open the shortcuts with `linuxutilities folders`.

| Folder | Use |
| --- | --- |
| `~/Workspace` | Projects you actively develop, including LinuxUtilities |
| `~/Software` | Third-party source trees and build directories |
| `~/Programs` | User installation prefix for binaries, libraries and shared files |

APT continues to manage system packages. For a trusted CMake project, download or clone its source under `~/Software`, enter that project directory and run the following commands with CMake and the project dependencies installed.

```bash
cmake -S . -B build -DCMAKE_INSTALL_PREFIX="$HOME/Programs"
cmake --build build
cmake --install build
```

For an Autotools project use `./configure --prefix="$HOME/Programs"` before `make` and `make install`. These user installs need no sudo. Check each project's installation instructions. Setup leaves your shell profile unchanged. If the installer reports a missing PATH entry, add `export PATH="$PATH:$HOME/Programs/bin"` to `~/.profile` and sign in again.

## Inspect running workspaces

Use **Awesome Layout** to design startup windows on the primary display. Select Terminator and **2 × 2 grid** to fill four panes using the selected connection. Drag a pane onto another pane to swap them, or drag a workspace onto another workspace to exchange their startup layouts. The move buttons and **Move / swap** menu work from the keyboard. **Save layout** updates the profile without moving running windows. **Connected displays** shows the active workspace and window count per display when AwesomeWM provides them. Click a display to open its settings.

![Awesome Layout with four example SSH panes](../assets/images/awesome-layout.png)

Press **Start+C** from any workspace to open or return to the center, even after **Focus and stay**. You can also open **Awesome Layout → Command Center** or run `linuxutilities center`. W1–W9 show each window on its first Awesome tag. The numbers after S identify screens. Terminator windows come first in each workspace, ordered by screen and X11 window ID. Pane numbering follows the split tree within each tab. The live tree is independent of the saved startup layout.

- **Live Routes** maps the workspace to each destination. Click a pane, process or status to select its row in gold. Double-click to inspect. Choose **All** for a graph across workspaces. Zoom with **+**, **−** or **Ctrl+wheel**, drag the background to pan and use **Fit** to reset. Blue Accessible nodes use the desktop accessibility fallback. Green indicates a detected process, an open window or a successful exit. Observed nonzero exits appear in red.
- Select a pane, then choose **Inspect fullscreen** or double-click its tree row. **Start+C** restores the previous fullscreen state and returns to the center. Escape stays available to the active application.
- In `linuxutilities hands-free`, try “open command center” or “workspace two window one tab one pane three” and say “confirm.” “Workspace two pane three” defaults to the first Terminator and first tab. These commands navigate only. Existing “window two shell three” uses the older global voice numbering.
- Existing Terminator processes use desktop accessibility where the process and title match one window uniquely. The default **Ctrl+Shift+X** binding isolates a split. A custom zoom binding requires manual zoom. If the match is ambiguous, only the application window is shown.
- Setup installs **LinuxUtilitiesLive** in the user Terminator plugins directory, backing up the config before enabling it. Use **+ Terminal** to start a separate process with the plugin without closing existing sessions. It uses the local session bus, even though this process skips Terminator’s shared window service. The plugin adds individual split zoom, foreground process group IDs and one-shot command delivery. Disable it in Terminator preferences to opt out.
- **Live preview** reads up to 12 lines of the selected visible terminal buffer. It starts off, can include sensitive output, and is not written to disk. A foreground shell does not establish that a prompt is empty. At an empty local prompt, right-click and enable **Allow one command**, select the pane in the center, review the command and confirm. Permission expires after 90 seconds or one send. The plugin sends one printable line to that pane through VTE. A delivery acknowledgement does not imply success. Exit codes appear only for observed terminal child exits when the profile holds the pane open.

## Read a script while recording

Start dictation from your destination with **Start+V**. Once listening, press **Start+V** again, press **F4**, or click **Minimize**. A small recording bar stays visible. Drag it out of the way and use your mouse, keyboard and workspace shortcuts normally. The microphone keeps recording. Enter and Escape now go to the app you are reading.

Press **Start+V** with a window focused or click the bar to restore the same take. The overlay tries to return to the original window and Terminator pane. **Tab** stops for review, **Enter** confirms delivery and **Esc** cancels. If the destination changes, delivery checks still apply. The 15-minute limit ends recording for review without automatically sending. For longer scripts, record in sections.

## Dictate to a selected pane

In **Start+C**, select a pane from the tree or graph. Press **Start+V**, **Ctrl+V** or **Dictate**. The center activates the target and opens the CKE voice overlay showing workspace, terminal, tab, pane and prompt type. Ctrl+V pastes normally in editable fields. Check the route before speaking. Tab reviews the draft, Escape cancels and Enter submits to a verified local agent or pastes without Enter at shell and SSH prompts. F3 toggles reply speech for supported agents. Use **Start+C** to return. If a destination cannot be verified, delivery stops.

**Eye Comfort** temporarily enlarges the center text to at least 140% and enables spoken break reminders every 20 minutes or sooner. Toggle it again to restore your settings. Say “my eyes are tired” in hands-free mode or run `linuxutilities center --comfort`.

## Screen breaks, text and audio

The **Text** selector in Control Center and Workspace Command Center defaults to 125%. Both save the same per-user setting (90–150%) in `~/.config/linuxutilities/text-percent`. Control Center reads the preference when it opens. This leaves the rest of the desktop and terminal font preferences unchanged.

**Snapshots** reads up to seven recent lines per pane across the current view, including inactive tabs. Choose **All** first to include every workspace. Click a card's heading to select that pane. Terminal output can include private information. The snapshot is discarded when you close the dialog.

One Linux Utilities timer runs in your desktop session. Awesome starts it at login. Opening Control Center or Workspace Command Center also starts it if needed. Both show the same countdown, which continues after you close them. Click the countdown to choose a mode and press **Save**.

- **Continuous** (default) counts reading, video and time away.
- **Active only** pauses after the selected time without keyboard or pointer input. The next input resumes the remaining time.
- **Adaptive** treats that much inactivity as a completed break, clears snoozes and waits for input before starting a full interval.

Both idle modes count the first few quiet minutes. Set the threshold from 1 to 30 minutes (default 10). Reading without input can look like time away. If X11 idle data is unavailable, the countdown displays **No idle data** and continues. Only elapsed idle time is queried. No key contents are collected. System suspend pauses the timer. Turning reminders off is saved across logins.

Click the countdown in either window or use **Accessibility → Break settings**. Select an interval, or turn reminders off. **Test reminder** shows a sample without resetting the clock or darkening the screen. **Restart interval** begins a fresh interval. Each normal reminder can be skipped or snoozed for five minutes. Spoken prompts and automatic darkening are opt-in. A ten-second warning offers Escape to cancel. **Rest now** covers the screens for up to 20 seconds. Click or press a key to resume. The cover is not a screen lock.

During **Start+V** overlay dictation, the countdown keeps running. A due or interrupted reminder shows **Break pending** in the dashboard. The warning returns with its full countdown about two seconds after the overlay releases the keyboard and finishes sending the transcript. Dictation counts as activity in both idle modes. Fully covered or unmapped warnings wait for visibility. With automatic darkening enabled, click the warning to restore focus if needed.

Use `linuxutilities breaks status` to check the live timer, `linuxutilities breaks settings` to change it, `linuxutilities breaks test` to preview a reminder or `linuxutilities breaks start` to start an offline service. Repeated starts leave the running timer alone. On systemd desktops, `systemctl --user status linuxutilities-breaks.service` reports process health. The service runs in the current desktop session and is started again at the next Awesome login.

The agent selector checks local foreground Codex, Copilot and Qwen processes about every four seconds. CPU activity cannot establish whether the task finished. **Listen** reads the list via Speech Dispatcher. **Ask for summary** switches to the confirmed Terminator agent and submits a request with Enter, so check the prompt is empty. This needs the Terminator session bus. The voice window and shell numbering can differ from workspace numbering in older sessions. **Hear reply** plays the most recent verified summary for that pane using the local reader. An earlier summary may precede the current task.

Run `linuxutilities center --rest`, `linuxutilities center --breaks` or `linuxutilities center --speak` for direct access. In hands-free mode say “rest my eyes” or “read agent status” and confirm.

## Updating and restoring

For a GitHub checkout on main, open **Updates** at the bottom of the Control Center sidebar. **Check now** compares your revision with public GitHub main. Enable **Check GitHub when opening** to check automatically. **Install update** downloads the reviewed revision, builds a temporary copy and advances only by fast-forward. Reopen the app afterward. Overlapping edits, staged changes or a failed build can block the update. This app-only path leaves system packages and installed AwesomeWM configuration alone.

Run `~/.local/bin/linuxutilities update` for a Git install. This requires a clean tracked tree, pulls fast-forward changes from the checkout's upstream and reruns setup. It remembers a desktop-only install. To add speech later run `~/.local/bin/linuxutilities setup`. Models already prepared are reused. Save local changes to managed Awesome files separately before updating.

To restore your old Awesome setup, rename the current configuration directory, move the desired timestamped backup back to `~/.config/awesome` and reload Awesome. Use your XDG configuration directory if customized. This restores the configuration only. To stop the optional voice service run `systemctl --user disable --now cke-kokoro.service`.

## Local Debian package

A build machine with the GTK 4, X11 and XRandR development libraries, pkg-config, build-essential and dpkg can run `./install-desktop --build-deb`. The GitHub checks also produce the **linuxutilities-desktop** artifact. Install the resulting package on a compatible system with `sudo apt install ./linuxutilities_*.deb` from a folder containing one matching package. Run `linuxutilities setup` as the desktop user for the Awesome configuration and voice client. For updates install the newer package with APT and repeat user setup. There is no public LinuxUtilities APT index configured by these commands.
