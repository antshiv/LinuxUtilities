# Antshiv Voice on X11

The overlay runs on the desktop user’s Linux session. AwesomeWM supplies the shortcut. GTK 3 and Cairo draw the card. CKE Whisper Base transcribes locally by default. [View the running preview](preview.png) or compare the [design concepts](design.md).

## Personal AI Lab

Open **System → Personal AI Lab** or run `linuxutilities lab`. [Preview the vocabulary editor](ai-lab.png). The AI Inspector shows live system CPU load, memory usage and free space on the home filesystem. Toggle it with **Inspector**. A− and A+ adjust the Lab's font size.

Use **Home** to return to the Control Center and **Workspace** to switch to the command graph. The main header has **AI Lab** and **Workspace** shortcuts. On a session bus these tools reuse one window each. Navigation minimizes the previous tool so in-memory work stays open. **Focus** hides the Control Center tabs or both Lab sidebars. In Workspace toggle **Tree** and **Runner** individually.

* [**Dashboard**](ai-lab-overview.png) lets you search six tools, open their datasets and check recent activity. The CKE badge checks for the local library file at launch. The illustrations are decorative. CPU history uses live measurements. The screenshot uses sample data.
* **Activity** shows up to 100 approvals and the latest command evaluation. **Experiments** compares the inputs and saved counts for each tool.
* [**Speech recognition**](ai-lab-comparison.png) opens saved Start + V recordings from `~/VoiceNotes/overlay_*/`. Click the waveform to seek or drag across it to select a range, then press Play. Full clip clears the range. Playback and selection use the local 16-bit PCM WAV and GStreamer. Drag the editor divider or use Editor only and Show both. Expand Vocabulary improvements to review replacements. Approve transcript saves the entire recording and corrected text, even when a short range is selected. Changes appear in coral and green as you type. Select an entire highlighted replacement on the left and choose **New word rule** to review both phrases. Unapproved edits are temporary.
* **Dictionary** lets you approve a phrase for future final dictation. The suggestions only fill the form. A rule such as Horizon → Ryzen affects ordinary speech too. Use a longer phrase when possible. Remove unwanted rules here. Rules live in `~/.config/linuxutilities/voice-vocabulary.json`.
* [**OCR & documents**](document-studio.png) opens PNG or JPEG images, a selected PDF page or a screenshot. Scan opens Document Scanner separately. Save and import the scan. Read text runs Tesseract when installed, with an optional local CKE fallback. Only Tesseract supplies word boxes here. Amber boxes indicate word scores below 80. Invoice and receipt fields are suggestions based on text patterns. Review the full transcript and fields separately. Approving copies the displayed page and labels to Datasets. Export JSON saves text and labels without the image.
* [**My voice**](voice-studio.png) accepts 16-bit PCM WAV files or a microphone take of up to 30 seconds with PipeWire. Record only with permission. Check the entire clip and script before approval. The audio inspector measures peak level and counts samples at full scale. Generate preview uses local eSpeak NG with the preview text or script. It does not train or imitate the recorded voice. Both screenshots use demonstration data.
* [**Training Studio**](training-studio.png) uses local CKE CPU kernels and NumPy to fit a nine-action classifier from written examples. Try a phrase to preview its action. The score measures recognition of 18 held-out written commands. The Lab does not dispatch commands or fine-tune Whisper, OCR or speech synthesis models.
* **Datasets** opens Discovery for public previews or local CSV, JSON and JSONL files. Map the phrase and action columns, review Cleaning and Compatibility, then create and verify a private snapshot. Send it to Training Studio for an optional local command model run. Library previews, removes or exports approved examples. Each ZIP includes `examples.jsonl` and corresponding media where applicable. Treat these archives as private. Removing a sample leaves the original file and existing exports intact. Retrain to update the command model after removing an example.

### Compare command models

Open **Training Studio** and choose **Train command model**. Simple mode runs 100 AdamW steps at a learning rate of 0.04 with the 36 built-in phrases and your approved commands. Advanced mode allows 10–1,000 steps, a learning rate from 0.0001 to 0.1, and a built-in-only run.

Hover over the plots to inspect measured steps. The dashed orange line shows held-out loss on the left and the saved model’s final accuracy on the right. Throughput counts repeated training phrases and includes periodic evaluations in the measured loop. Very short runs can finish before the first screen refresh. The same 18 written phrases are used throughout, so repeated comparisons on them cannot establish accuracy on new speech.

Select **Candidate** or **Saved** and try a phrase with **Predict action**. **Use candidate** replaces the Lab’s saved preview model. **Keep saved** discards the candidate. The first run offers **Discard candidate** instead. Pending candidates survive restarts and must be resolved before another run. Legacy models can be scored but have no historical training curves. The inspector’s last evaluation includes runs you discarded.

The default data directory is `~/.local/share/linuxutilities/ai-lab/`. The Lab respects XDG data and config directories. It does not upload examples or schedule training.


## Local Whisper latency

Super+V starts drafting after about 1.3 seconds of captured audio. Subsequent drafts use overlapping windows of about 12 seconds, refreshed after at least three more seconds of audio. The card shows recent words and holds the last usable draft when a long window collapses to a few words.

Press **Tab** to stop and review the full text, then **Enter** to send. Press **Enter** while listening to finish and send directly. Local Whisper Base decodes the entire recording independently of drafts. Short notes use the warm decoder. From 28 seconds onward, the full-file decoder runs after stop, using timestamp seeking above 30 seconds. This can take longer. The recording's `asr.json` marks a planned full-file pass with `full_final: true`. Choose **F1** and the batch option for recording without previews.

The local encoder and decoder stay in memory for three idle minutes after dictation. They process recorded audio and do not open the microphone themselves. A private per-user Unix socket carries audio windows from the recorder. No network port is opened. If that connection fails, the current window can still run in isolated workers. To disable worker reuse, set `VOICE_KEEP_WARM=0` in the launcher environment before starting dictation. The desktop session must inherit the setting for Super+V.

Remote models, the HTTP service and batch transcription keep their existing behavior. Check the recording’s `asr.json` under `~/VoiceNotes` for `finish_seconds` and `fallback_reason`. This measures work after recording ends, before delivery to the target.

For comparison, `VOICE_FULL_FINAL=0` enables the earlier segmented mode. In that mode, an unsafe split triggers a full pass unless experimental relative pauses are enabled with `VOICE_RELATIVE_PAUSES=1` and a relative pause is found.

## Personal vocabulary

The final text can use a local dictionary in `~/.config/linuxutilities/voice-vocabulary.json` (or under `$XDG_CONFIG_HOME`). For example, `{"seek unl engine": "C-Kernel-Engine"}` replaces a spoken name regardless of capitalization. Longer matches take priority. The dictionary does not train Whisper or modify recordings. Drafts may differ from the final text. If wording changes, the original is in `transcript.raw.txt` beside the recording. Use `voice_note.py --verbatim` to skip vocabulary corrections.

Local Whisper Base can also use an optional `voice-hint.txt` in the same directory. Use a single short line of ordinary technical names. For recordings up to 30 seconds, CKE can recheck an unusually sparse result. If the hint includes both P3 and Ryzen, hearing both B3 and horizon also triggers a second decode. This adds latency only for suspect recordings. An alternative must pass consistency checks. When accepted, the first report remains in `whisper.first.json`. Removing the hint file disables this second decode. Sparse segments can still trigger shorter-window recovery. Use Tab to verify names before sending a command.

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

## ASR regression checks

Run `/usr/bin/python3 scripts/asr_benchmark.py` for the public cases or add `--private` for a personal suite. Use `--mode batch` or `--mode live` to isolate a path. Both run by default. The default engine is `~/.local/share/voice-cke/current`. For a kit installed by `./voice setup`, pass `--engine ~/.local/share/linuxutilities/voice/cke --run-dir ~/.local/share/linuxutilities/voice/run`.

The benchmark feeds a growing WAV to the live worker at recording speed, then runs the same finalization as Start+V. It also decodes each complete recording independently. It never opens a microphone or sends text. The public suite uses fixed eSpeak NG 1.51 recordings (en-us, 145 words per minute, mono PCM16 resampled to 16 kHz). The reference sentences are the synthesis input. Baselines are measured Whisper Base outputs. A changed recording, a higher word error count on any reference, a missing required phrase, a collapsed result, an unexpected live fallback or a missing preview on a clip of four seconds or longer fails the run. Timing is reported separately because machine load varies.

The GitHub workflow uses only the public fixtures in `tests/asr`. It runs on voice changes, manual dispatch and daily at 10:17 UTC on the default branch. Download `asr-public-metrics` or inspect `build/asr-public.json`. The workflow pins CKE and Whisper weights. To update the baseline, inspect changed words against the reference before editing the baseline. Never replace a reference with decoder output.

Keep personal recordings outside the repository. The local manifest is `~/.local/share/linuxutilities/asr-benchmark/cases.json`. Use the public schema with absolute audio paths. Each case needs an ID, WAV SHA-256, and baseline transcript. If a human has checked the spoken words, add a `reference`. Otherwise specify `required` phrases and/or a `min_words` floor. For those cases the report measures changes and checks the anchors without claiming a word error rate. The private report is `latest.json` in the same folder. Reports omit transcripts. Never commit the personal manifest or audio.

Only GitHub-hosted Ubuntu runners run the scheduled benchmark. Personal recordings stay on the laptop and are tested manually. Full private runs save timestamped metrics under `history/`. A case with a known successful fallback can explicitly allow its original reason, for example `"allowed_fallback": "sparse_transcript"`. Every output check still applies.

Read the local results with `python3 scripts/asr_review.py`. To make a clip count towards word error rate, listen to it and write a checked reference in a separate plain text file. Preserve the spoken wording, including repeated words. Register an existing case with `python3 scripts/asr_review.py --case sample --reference ~/checked.txt`. To add a new case, include `--note ~/VoiceNotes/NAME_OF_FOLDER` and choose a new ID. The command freezes the original transcript as the baseline, checks for duplicate audio and backs up the previous manifest. Use short case IDs without personal details because they appear in the local journal.
