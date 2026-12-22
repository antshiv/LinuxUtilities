# Workday for Awesome

## Edit the startup layout

Press **Start+R** and search for **Awesome Layout**. Select a workspace from 1 to 9. Choose Terminator, Firefox, Linux Utilities or leave it empty. **Move / swap** moves the entire assignment, exchanging the two layouts if the destination is occupied.

![Awesome Layout showing a four-pane Terminator window](control-center/awesome-layout.png)

Click a pane to name it, select a local folder, open Copilot there or specify an SSH alias. Add up to nine panes and choose a split pattern. Use **Move earlier** and **Move later** to change their order. Firefox and Linux Utilities each support one assignment.

- **Save layout** writes your changes to the local Workday profile. Enable **Start after reboot** to launch on the first Awesome login after boot with the Workday startup hook installed.
- **Reload saved** discards the draft. **Previous layout** previews the last backup from `workday.previous.json`. Save again to restore it.
- **Open missing windows** starts missing windows from the saved profile, including configured SSH connections. Existing windows keep their current layout. Save your work before closing a window you want to rebuild.

## Command line

Press **Start+R**, search **Workday**, or run `desk-start`. Use `desk-start --plan` to preview which windows are missing. The profile is opt-in at `~/.config/linuxutilities/workday.json`. Set `login` to false for manual launches only. The login check runs once per boot. Reloading Awesome preserves your current work.

Example profile (replace folders and the SSH alias with your own)

```json
{
  "login": false,
  "tags": {
    "1": {"Project": {"folder":"~/Workspace/Project", "copilot":true}},
    "2": {
      "Remote 1":{"ssh":"workstation"}, "Remote 2":{"ssh":"workstation"},
      "Remote 3":{"ssh":"workstation"}, "Remote 4":{"ssh":"workstation"}
    },
    "3": {"Code":{"folder":"~/Workspace"}, "Utilities":{"folder":"~/Workspace/LinuxUtilities"}},
    "4": "firefox",
    "5": "utilities"
  }
}
```

Each numbered tag on the primary screen gets one window. By default Terminator panes fill the left column first. The optional top-level `layouts` object maps workspace numbers to `grid`, `rows`, `columns` or `stack`. Use unique names across the profile. Start+V displays the focused pane name. Voice delivery still checks which program has focus. Copilot uses the local CLI login. SSH requires a known host and noninteractive authentication. A failed or closed SSH session leaves a clearly labeled local shell. Existing Terminator windows on those tags and existing Firefox or Utilities windows anywhere are left alone. Close a partial window before rerunning if you want its layout rebuilt.

The template opens new terminals without replaying commands or restoring running processes. For an optional Terminator layout snapshot menu see `scripts/install_terminal_layout.py`. Test the template in isolation with `bash tests/workday_test.sh`.
