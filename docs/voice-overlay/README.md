# Antshiv Voice on X11

The overlay runs on the desktop user’s Linux session. AwesomeWM supplies the shortcut. GTK 3 and Cairo draw the card. CKE Whisper Base transcribes locally by default. [View the running preview](preview.png) or compare the [design concepts](design.md).

## Try the overlay

From the LinuxUtilities checkout, use `./voice preview` for a simulated waveform without microphone access, then `./voice doctor` to check prerequisites. Use `./voice setup` if you need the local Whisper model. Model preparation downloads the engine and weights separately.

With the LinuxUtilities AwesomeWM bindings installed, enable Super+V for this user.

```bash
mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/linuxutilities"
touch "${XDG_CONFIG_HOME:-$HOME/.config}/linuxutilities/voice-overlay"
```

Focus the destination and press **Super+V**. Wait for **Listening**. Check the name and the action above the keyboard hints. Speak, then press **Enter** once. The recognizer finishes the last phrase before delivering. **Escape** cancels until delivery. Audio and any completed transcript can remain in private folders under `~/VoiceNotes`. The overlay times out after 15 minutes of recording.

**Tab** stops and opens the [final transcript](final-transcript.png). Use ↑ ↓, Page Up, Page Down, Home and End to read it. The text while speaking is provisional. Enter confirms the final text, Esc cancels. The review is read-only.

**F1** stops the current take and opens [CKE speech recognition](models.png). Highlight a model with ↑ ↓ or the listed letter, then press Enter to start a new take. W uses local Whisper Base live, B uses local Whisper Base in batch mode. M, C and P use the existing SSH connection to Ryzen for Cohere Nano, Cohere 2B and Parakeet. Only the new take goes to the selected engine. Installed local alternatives appear automatically. The next Super+V starts locally again. The wordmark uses Oswald SemiBold when available.

- **Send to agent** sends a single line to the verified foreground agent in the originating Terminator pane. CKE can read the agent's summary aloud. Super+Shift+V keeps the existing summary command.
- **Insert text** writes at an accessible editing caret without submitting. The Firefox path uses a temporary X11 clipboard selection and can replace the previous clipboard contents. Keep focus and the caret still. Apps that do not expose usable accessibility information may need to be reopened or may only support copying.
- **Paste only** inserts a single line in a verified Bash, Zsh, Fish or SSH prompt in Terminator. You decide when to execute it.
- **Copy only** puts the transcript on the clipboard for manual paste. This covers unrecognized fields and unverified terminals. Do not dictate passwords or secrets. Password detection depends on the application exposing the role.
- **F2** inside the Terminator overlay cancels capture and opens the original pane picker for other models and SSH. Use `./voice pane` to invoke it directly.

To restore the previous shortcut, remove just the opt-in file.

```bash
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/linuxutilities/voice-overlay"
```

## Debian package

From the checkout run `./install-voice --build-only` to create a local .deb and `./install-voice --check` to simulate APT resolution. The installer `./install-voice` installs locally and prepares Whisper for the current user. There is no public package repository yet.

On a separate X11 desktop, bind `cke-voice overlay` to a shortcut. For example, add this entry to the AwesomeWM global keys list if Super+V is free.

```lua
awful.key({ modkey }, "v", function()
    awful.spawn({ "/usr/bin/cke-voice", "overlay" })
end, { description = "Dictate with CKE", group = "accessibility" }),
```

The package does not change your window manager. Picom is optional. Without a compositor, only the centered panel is shown. The live input meter displays recent audio levels. The preview animation uses simulated samples.

## Verification

Run `/usr/bin/python3 -m unittest discover -s tests -p 'voice*test.py'`. The overlay tests use simulated key events, mocked delivery and temporary documents. For a desktop smoke test, use a disposable X11 session, its own XDG runtime directory **before starting the session bus**, and a disposable Firefox profile. Test Enter auto-repeat, cancellation, a changed field and a changed pane before trying a real agent. Inspect saved transcripts on a delivery error before retrying.
