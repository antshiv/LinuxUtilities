# LinuxUtilities guides

[Back to LinuxUtilities](../README.md) · [Online manual](https://linuxutilities.antshiv.com/)

## Start here

- [Install, update or roll back the desktop](desktop-install.md)
- [Tour Control Center](control-center/README.md)
- [Look up a shortcut](guides/SHORTCUTS_CHEATSHEET.md)
- [Set up a repeatable workday](workday.md)

## Work with the desktop

| Task | Guide |
| --- | --- |
| Configure AwesomeWM, displays and overrides | [AwesomeWM](guides/awesome.md) |
| Import screenshots, choose default apps or check time zone rules | [Desktop tools](guides/desktop.md) |
| Dictate into a terminal, recover a take or listen to a reply | [Voice workspace](guides/voice.md) · [Kokoro reader](CKE_KOKORO_READER.md) |
| Switch a Bluetooth headset between music and microphone modes | [Microphone and audio routing](guides/MICROPHONE_HELP.md) |
| Reorder a script, draw on screen or record a presentation | [Presenting and recording](guides/presenting.md) |
| Understand the desktop design | [Why Linux](guides/WHY_LINUX.md) · [Example workflow](guides/WORKFLOW.md) |

## Build and maintain

- [Make targets and utility scripts](guides/commands.md)
- [Control Center and GTK development](guides/development.md)
- [GTK4 migration notes](GTK4_MIGRATION_NOTES.md)
- [Voice CLI](VOICE_CLI_FOUNDATION.md) · [Voice notes](VOICE_NOTE_CLI.md)

Run commands from the repository root unless a guide specifies another directory. The website uses [page sources](_pages/), [shared templates](_partials/) and [assets](assets/). Run `bash docs/build.sh` to regenerate the ignored `docs/build/` directory.
