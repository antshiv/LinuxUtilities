# Voice workspace

[All guides](../README.md) · [LinuxUtilities](../../README.md)

## Talk to your terminal

On **Linux Mint, Ubuntu or Debian** with Git, sudo and a working PipeWire desktop, start in a directory without an existing LinuxUtilities checkout.

```bash
git clone --depth 1 https://github.com/antshiv/LinuxUtilities.git && LinuxUtilities/install-voice --build-tools --desktop
```

On X11, this installs Terminator and Pavucontrol, prepares Whisper Base and opens a practice note once the local CKE server is ready. From an extracted Debian bundle, simply run `bash start.sh` instead. For Parakeet use `bash start.sh parakeet`.

Press **Enter**, speak, then press **Enter** again. Audio and text stay in `~/VoiceNotes`. Type **COPY** and press Enter, then paste with **Ctrl+Shift+V** in your editor or agent. Nothing is submitted automatically.

Keep the server terminal open. **Super+V** opens a fresh note in the focused Terminator window. If AwesomeWM already owns the shortcut, use `cke-voice note`. Ctrl+C in the server terminal ends the session. Restart with `cke-voice desktop`.

For listening and speaking together, run `./install-voice --model parakeet --build-tools --full` in the checkout. This installs the package and starts both services. From a second terminal, try `cke-voice demo` for a synthetic speech round trip without a microphone. Then use `cke-voice connect` to dictate. The model downloads and native build happen under your account. An existing managed CKE checkout without the resident server is fast-forwarded from the official repository.

Kokoro uses a separate environment with Python 3.11–3.13 and the pinned CKE source revisions for Kokoro and Misaki. The tested CPU configuration is x86-64 with AVX2 and FMA. Install the matching Python venv package if your distro ships another Python version. Allow several GB for models, conversion tools and build output.

For the standalone recorder with local PyTorch conversion, run `./install-voice --build-tools`. APT installs the desktop and build dependencies after you approve the transaction. The installer then runs as your regular user, fetches C-Kernel-Engine and Whisper Base, compiles the CPU runtime, checks it and opens the picker. Allow several minutes and several GB on first use. Press Enter to record and Enter again to stop.

To start with a different model, run `./install-voice --model parakeet --build-tools`. Choose `cohere-nano` or `cohere-2` for Cohere Transcribe 2 on an AVX-512 BF16 host. Original `cohere` uses the [cstr community GGUF](https://huggingface.co/cstr/cohere-transcribe-03-2026-GGUF). Check the model terms before downloading. The installer fetches just the requested model. Allow extra build time for oneDNN with Transcribe 2.

Next time, open **CKE Voice** from the applications menu or run `cke-voice` from any folder. The standalone recorder saves a file without submitting text to an agent. For an existing speech server, use `./install-voice --client` followed by `cke-voice connect studio` with your SSH alias.

[Package download, removal and manual setup](../_pages/voice-workspace.html#quickstart). The commands below also work from a checkout with the prerequisites installed. After package installation, replace `./voice` with `cke-voice`.

| Command | What it does |
| --- | --- |
| `./voice setup --build-tools` | Prepare Whisper Base without opening the microphone |
| `./voice models` | List models and local installation status |
| `./voice setup --build-tools --model cohere-nano` | Add a verified local option to the picker |
| `./voice --build-tools --model parakeet` | Prepare Parakeet if needed and record locally |
| `./voice serve --model cohere-2` | Serve installed models on loopback with Cohere 2 as the default |
| `./voice connect` | Record using the server on this computer |
| `./voice serve --tts` | Start CKE ASR on 8110 and Kokoro speech on 8111 |
| `./voice demo --output sample.wav` | Synthesize a sentence and transcribe it back without using a microphone |
| `./voice speak --text "Hello there."` | Stream Kokoro to PipeWire. Use `--output hello.wav` to save instead |
| `./voice connect studio --model parakeet` | Select an installed model per request through SSH |
| `./voice connect studio` | Use the server on your SSH host named studio |
| `./voice pane` | Open dictation beside a supported Terminator prompt |
| `./voice pane studio` | Use that SSH speech host for pane dictation |
| `./voice recover` | Review and copy a recent saved transcript |

Press **Super+V** in a supported Terminator pane. Choose a speech model, speak, then press **Enter** to stop and review the transcript. You can use your own speech recognition even when your terminal agent has no voice mode.

![Super+V demo. Search for Parakeet, watch live drafts appear and review the completed transcript.](../assets/voice/super-v.gif)

*Recorded with sample speech in an isolated terminal. The demo uses Parakeet on a second computer over SSH and stops before sending anything to an agent.*

- **Keep audio on your laptop.** Press Enter on Whisper Base for local transcription with [C-Kernel-Engine](https://github.com/C-Kernel-Engine/C-Kernel-Engine).
- **Use a second computer.** With the optional Ryzen setup, type `/para` for Parakeet or `/nano` for Cohere Transcribe 2 Nano. The picker shows the destination before recording.
- **Bring your own model.** For a self-hosted assistant, run `python3 scripts/voice_note.py --live --allow-default-mic` and use the saved text as input. Automatic pane delivery requires a supported target. The agent you choose determines where submitted text goes.

[Setup, keyboard controls and screenshots](../_pages/voice-workspace.html#live-dictation) · [Download MP4](../assets/voice/super-v.mp4) · [Static preview](../assets/voice/picker.png)

Press **Super+Shift+V** to hear a fresh status update. You can also dictate a long note to disk or navigate by controller. Start by checking the microphone.

```bash
/usr/bin/python3 scripts/voice_microphone_check.py
```

The [voice workspace guide](https://antshiv.github.io/LinuxUtilities/voice-workspace.html) covers setup, local CKE Whisper, optional Kokoro speech, shortcuts and recovering a take. The [guide source](../_pages/voice-workspace.html) travels with this checkout. Recordings and transcripts are saved under `~/VoiceNotes/`.
