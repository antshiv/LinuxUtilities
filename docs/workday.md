# Workday for Awesome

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

Each numbered tag on the primary screen gets one window. Terminator panes fill the left column first. Use unique names across the profile. Start+V displays the focused pane name. Voice delivery still checks which program has focus. Copilot uses the local CLI login. SSH requires a known host and noninteractive authentication. A failed or closed SSH session leaves a clearly labeled local shell. Existing Terminator windows on those tags and existing Firefox or Utilities windows anywhere are left alone. Close a partial window before rerunning if you want its layout rebuilt.

The template opens new terminals without replaying commands or restoring running processes. For an optional Terminator layout snapshot menu see `scripts/install_terminal_layout.py`. Test the template in isolation with `bash tests/workday_test.sh`.
