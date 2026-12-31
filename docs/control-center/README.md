# LinuxUtilities on AwesomeWM

**Start** is the Super or Windows key. Open **Start+R**, type the name of a page and press Enter on its result. **Start+Shift+R** keeps the classic Awesome prompt. **Start+S** shows shortcuts.

## Awesome Layout

[Edit workspace assignments, Terminator panes and startup settings](../workday.md) from **Start+R → Awesome Layout**.

## Shortcut guide

[Working guide](shortcuts.png) · [Speech search at 120%](shortcuts-search.png) · [Concept](shortcuts-concept.png)

**Start+S** opens a normal window that stays open when focus changes. **Ctrl+F** searches the shortcut tables by key, group or action. Try “move windows”, “unplug”, “TTS” or “wheel”. Use **Ctrl+wheel** or **Ctrl+plus/minus** for 80–240% and **Ctrl+0** to reset. Size is saved in `$XDG_CONFIG_HOME/linuxutilities/shortcut-zoom` (normally under `~/.config`). The guide reads [the shortcut reference](../guides/SHORTCUTS_CHEATSHEET.md). **Start+Shift+S** opens Awesome’s live popup for bindings from your current session.

**Start+Shift+W** moves windows after an HDMI cable change. The connection determines the direction. Unplugging merges matching workspace numbers onto the laptop. Plugging back in restores the windows previously marked by monitor-sync. This helper currently expects eDP-1 and HDMI-1.

## Audio

[Working panel](audio.png) · [Concept from the original screenshot](audio-concept.png)

Check the output, default input and headset cards before switching devices. Hover for full device names. Volume changes as you drag the slider. Use **Test sound** for a short chime. Select an output to move current playback. Select an input for new recordings. The five percent buttons apply immediately. **Open mixer** adjusts individual apps. **Pair or connect** opens Bluetooth Manager. Call mode uses the headset microphone and Music mode prioritizes playback. **Update running apps** moves active recording streams to your current input. Expand **Technical details** for repair, help and the full device report.

## Connections and shared folders

[Wi-Fi](connectivity.png) · [Bluetooth](bluetooth.png) · [Power warning](confirm.png)

These screenshots use simulated devices. Select a connection card for details. Wi-Fi reports the advertised access point rate, which differs from measured internet throughput. Mounted SMB shares open through the file manager. Turn off requires a second click. Cancel keeps the current connection. Bluetooth keyboards and mice can disconnect when Bluetooth turns off. Pairing opens Blueman. Wi-Fi selection opens NetworkManager’s terminal picker.

Samba lets you use a folder shared by another computer or network drive. Enter `smb://nas/Team Files` or `\\nas\Team Files` and press Enter. The file manager handles sign-in and can bookmark the share. Browse network opens server discovery. Use a direct address when discovery is unavailable. This panel opens existing shares. Use Drives for the existing mount helpers.

## Installation

From `~/Workspace/LinuxUtilities` on a Debian or Ubuntu AwesomeWM desktop with systemd user services, run `./install-desktop --check` to simulate the package changes. Run `./install-desktop --install` for the combined installation. This downloads several GB, installs the system packages, builds Whisper and Kokoro for the user, enables the local Kokoro service at login, installs Control Center and monitor-sync, and backs up and replaces the user Awesome configuration. Reload with **Start+Ctrl+R**. Setup records the checkout path automatically. See [installation and updates](../desktop-install.md).

For the standalone voice server, use `./install-voice --full`. The Awesome installer uses `./install-voice --awesome` to configure the login service. The Kokoro build requires AVX2, FMA and Python 3.11–3.13 with venv. The service listens on loopback port 8111 and the installer checks a short audio response. Check logs with `journalctl --user -u cke-kokoro`. An existing reader-host setting or LINUXUTILS_KOKORO_SSH_HOST can still route speech to a remote host. Day Notes opens this same reader. Check the displayed host before pressing Space to play.

## Calendar and notes

[Installed calendar](calendar.png) · [Day Notes editor](day-notes.png) · [Split preview](day-notes-split.png) · [Notepad concept](day-notes-concept.png) · [Proposed calendar design](calendar-concept.png)

Press **Start+Shift+N** for a note editor with a calendar that stays above other windows across workspaces. Use **Unpin** to return to normal window behavior. Pick a date, click in the note and use **Start+V** with a local model. Press Enter to insert the transcript. You can also use **Talk** inside the note. Use **Read aloud** for a selection or the whole draft.

The calendar calculates dates locally. Daily notes autosave to `~/.local/share/linuxutilities/notes/YYYY-MM-DD.txt` under the default XDG data directory. **Ctrl+N** creates a separate draft for the date. **Ctrl+S** saves immediately. These are plain text files. Back up the notes folder and remember that the voice tools can also retain recordings and transcripts under `~/VoiceNotes`. GNOME Calendar manages its own events separately.

Use the 3, 5 or 7 day planner and select a date to open the [Daily Workspace](daily-workspace.png). The timeline shows overlaps and buffers alongside priorities, appointment notes, takeaways and a scratchpad shared with pinned notes. The optional local model suggests a takeaway from the focused section. Pin it to keep it.

Under `$XDG_DATA_HOME/linuxutilities` (default `~/.local/share/linuxutilities`), appointments live in `calendar/events.ini`. Sections, tags and attachment copies live under `calendar/days/YYYY-MM-DD/`. Back up both `calendar` and `notes`. Calendar export produces an iCalendar file for manual import without the private note files. There is no automatic sync.

## Control Center tour

| Page | Practical use |
| --- | --- |
| [Night Light](night-light.png) | Mouse button 9 opens brightness, contrast and warmth together. |
| Audio | Check levels and route a headset microphone. |
| [Connectivity](connectivity.png) | Check Wi-Fi and Bluetooth and open their managers. |
| [System](system.png) | Watch CPU, memory, disk and memory-heavy processes. Open a terminal monitor for more detail. |
| [Calendar](calendar.png) | Pick a date, open Day Notes and compare local, Vancouver and Mumbai clocks. |
| Folders and Drives | Open frequent locations and manage external storage or network shares. |
| Accessibility | Open voice tools. |
| [Utilities](utilities.png), Commands and Shortcuts | Use **Ctrl+K** in Utilities to search the selected category. Clear the category with **All tools**. |
| [Screenshot Studio](studio.png) | Capture a region or paste an image. Add arrows, callouts or numbered steps. |
| Dependencies | Check for missing tools. |

In Screenshot Studio use **Ctrl+V** to import, **Ctrl+Z** to undo, **Ctrl+Shift+Z** to redo, **Ctrl+C** to copy the annotated image and **Ctrl+S** to save PNG. If the current canvas has annotations, look in the browser for the imported image. SVG export normally keeps a raster background with vector annotations. Images with Blur region or Solid cover use a flattened SVG to avoid embedding the original under removable layers. Blur is cosmetic. Use Solid cover for private details and verify the exported copy.

A future Artcraft integration could expose the selected image through MCP on explicit request. Preview proposed vector shapes or a replacement raster layer and accept them as one undoable edit. Keep originals intact.

## What to borrow for Start+R

| Reference | Useful idea | Fit for Awesome |
| --- | --- | --- |
| [Omarchy utilities](https://github.com/basecamp/omarchy/blob/master/default/hypr/bindings/utilities.conf) | A launcher, a bindings guide and focused menus | Keep Start+S for discovery. Group capture actions under one result. |
| [PowerToys Command Palette](https://learn.microsoft.com/windows/powertoys/command-palette/overview) | Pinned actions, recents and settings shortcuts | Direct page searches are available now. Let users choose their own favorites next. |
| [Spotlight](https://support.apple.com/en-gb/guide/mac-help/mh26783/26/mac/26) | Categories and Quick Look | Try a filter for files, windows or settings and a preview key for the selected file. |

Keep the first search fast. Generate expensive previews only for the selected item. Avoid indexing private notes or recording clipboard history by default.


### Edit a capture

In Screenshot Studio, a new mark stays selected. Change its color, stroke or preset in the inspector. Press **1** and click an earlier mark to edit it. Drag the middle to move, or the cyan handles to resize lines, arrows and boxes. **Shift** snaps a line or arrow to a multiple of 45°. **Alt+click** samples an original pixel. Double-click a caption to edit it. **Esc** deselects. Use the Shortcuts menu beneath the canvas for more.

Use **Save style defaults** to remember the ink, stroke, arrow head, shadow and blur size in `~/.config/linuxutilities/studio-ink.ini`. Export before opening a different image. The editable objects and undo history are held in memory for the active image only. A PNG copy combines the marks and original pixels. Export does not include the alignment grid or handles.

### Headset recovery

Both Audio and Connectivity → Bluetooth have a [Headset recovery panel](headset-recovery.png). Reconnect checks the current paired devices. If BlueZ reports a stale device, it scans and retries. For an unpaired headset or multiple options, use Pair or connect. Reset manager reopens Blueman. Repair audio interrupts streams, Restart adapter disconnects Bluetooth devices, and Reload USB driver needs administrator approval and can disconnect input devices. Use these last three only when needed.

## Printers and scanners

Open **Start+R → Printers**. Choose **Add or manage printers**, use **Add** in the system printer settings, then **Refresh**. USB driverless queues may appear only while the device is connected. Select the queue and PDF, check the paper and colour choices, then choose **Print 1 copy**. This submits one single-sided copy. Use **Open queue** for progress or cancellation and **Open Document Scanner** for scans.

![Printers page with a demonstration queue](printers.png)

The panel uses CUPS and python3-cups. Printer settings use system-config-printer and scanning uses simple-scan. For matching local ipp-usb services, ipptool checks reported tray media before printing. When the tray is unreported, check it manually. Queue acceptance does not prove paper came out.

Run `linuxutilities hands-free` and say “open printers”, then confirm. The listener opens this page without submitting a job.


## Day Notes

Press **Start+R → Day Notes** or open a day from Calendar. Choose a date in the left sidebar to open its daily note, drafts and local schedule. Bold dates have a note or appointment. **Open calendar** opens the selected day in Control Center for editing appointments. Returning focus to Day Notes refreshes the schedule from the same local calendar file.

Drag the dividers to resize the left and right sidebars, the outline above the scratchpad and the Markdown split preview. Click a section heading to fold it, or use the two sidebar buttons beside the tabs to hide a whole side. Sizes and visibility are saved locally. Narrow windows temporarily hide sidebars to keep writing space available.

Closing a tab keeps its file. **Ctrl+N** creates a draft, **Ctrl+F** searches the current note, **Enter** finds the next match, **Ctrl+S** saves, and **Ctrl+W** closes a tab when several are open.

New notes start in **Plain text**. Switch to **Markdown** to show the outline and formatting tools. The mode is remembered per note. Older notes with Markdown headings initially open in Markdown. Switching modes leaves all characters intact.

Use the **− / percentage / +** controls, Ctrl+wheel or Ctrl+plus/minus to zoom the editor, preview and scratchpad. Ctrl+0 resets to 100%. Zoom persists across launches. Use **F11** or **Start+F** for fullscreen and **Esc** to exit. Start+Space still cycles Awesome layouts.

**Talk** or **Start+V** opens the review overlay at the cursor. **Read aloud** or **Start+Shift+V** opens the shared reader for a selection or the focused text. The scratchpad can be targeted by focusing it first. Press Space in the reader to start playback. Your configured reader may use a remote host. Direct local recording remains available with **Ctrl+Shift+D**. Regular clipboard shortcuts are unchanged.

[Plain text at 140%](day-notes-plain.png) · [Markdown](day-notes.png) · [Split preview](day-notes-split.png)

Use **Edit**, **Split**, or **Preview** for headings, lists, tasks, quotes, inline code, bold and italic. Click a heading in the outline to jump to it. The two sidebar buttons free up writing space. Line numbers, current-line highlighting and undo use the optional GTK 3 binding `gir1.2-gtksource-4`.

Notes remain UTF-8 text files under `$XDG_DATA_HOME/linuxutilities/notes` (normally `~/.local/share/linuxutilities/notes`). The scratchpad autosaves to `scratchpad.txt` and stays shared across dates.
