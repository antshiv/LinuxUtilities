# Desktop tools

[All guides](../README.md) · [LinuxUtilities](../../README.md)

## Copy screenshots into a project

After desktop setup or `make linuxutils-install`, open a new Bash terminal in a project and run `i`. It copies new `Screenshot*.png` files from Downloads, Pictures, Pictures/Screenshots, ~/Screenshots and the Flameshot save directory into the project's `Screenshots/`. Originals stay in place. Identical imports are skipped and conflicting names get a suffix. The command prints an analysis prompt with absolute paths and copies it to the clipboard. Nothing is submitted.

Use `i --history` to list the five most recent copies or `linuxutilities i` if you already have a different `i` alias. The original `./import_screenshots.sh` still moves files by default.

## Default applications

Press **Start+R** and search for **Default Apps**, or run `linuxutilities --panel defaults`. Select a row such as **Folders**, choose an installed application and confirm **Set default**. This changes your account's association for that type. HTTPS, HTTP and saved HTML files have separate rows.

For other formats, select **Choose by file…** and pick a sample. The panel identifies the file type without launching the file. Confirm to change the default for every file of that type. **Advanced settings** opens Xfce’s `xfce4-mime-settings` when installed. Applications with their own preferences may override desktop defaults.

## Check time zone rules

Open **Calendar → Time zone**. LinuxUtilities checks the configured region offline when Calendar opens. **Check clock** indicates a discrepancy or a failed check. If your clock is wrong, **Update rules…** opens a terminal for confirmation and administrator authentication.

```bash
linuxutilities timezone
linuxutilities timezone check --zone America/Vancouver
linuxutilities timezone update
```

The check uses the system's IANA region. It compares hourly UTC offsets over 366 days when the installed rules predate the bundled reference. Newer system rules take precedence. The reference is a snapshot, so a matching result cannot rule out later government changes. To update the snapshot, copy the public-domain `/usr/share/zoneinfo/tzdata.zi` from a verified newer distribution package into `scripts/timezones/` and rerun the time zone tests.

The updater refreshes APT indexes and requests only the tzdata upgrade and its dependencies. It preserves your region and network time settings. If the distribution still lacks a correction, the check shows the expected offset and leaves system files untouched. Reopen Calendar to check again. Applications that cache time zones may need restarting. Check exit codes are 0 for agreement, 1 for a difference and 2 for an error.
