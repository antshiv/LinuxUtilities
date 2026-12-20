# Read the selection aloud

[Player concept](narration.png) · [Kokoro at 1×](kokoro-1x.wav) · [Playback at 1.5×](kokoro-1.5x.wav)
[Fast playback concept](fast-playback.png)

Select a timestamp to replay a sentence. Keep timestamps on the original audio timeline as speed changes. Show remaining listening time as (duration − position) / speed. At 01:20 in a four-minute recording, 2× leaves 80 seconds. While generating, mark the duration as an estimate and restrict seeking to buffered audio. Speeds above 2× are proposed and still need sustained playback testing.


Proposed interaction on AwesomeWM and X11. Select text in Firefox, Terminator, Codex or Copilot and press Super+Alt+V. Read the PRIMARY selection once, keep keyboard focus in the source window and show a small player. Leave Super+V for dictation. The new shortcut is a proposal.

Use the existing mpv controls for pause, sentence navigation and pitch-preserving speed changes. Begin at 1.25×. Highlight the current phrase using chunk boundaries. Word-level highlighting in the mockup would require additional alignment. Show the destination before enabling remote narration, send only explicit selections to a trusted machine via SSH and cancel pending chunks when playback stops.

## Kokoro CPU trials

35 words, eight prepared chunks, 16.625 seconds of 24 kHz speech with af_heart. Each warm CKE process has an eight-thread internal pool. Processes synthesize independent chunks, which the player must reassemble in order. CPU masks describe where Linux may schedule those threads. They do not measure continuous use of every core.

The times below are medians of three runs in seconds. First means a complete first WAV chunk. Total means all eight WAVs. Model loading, text planning, network transfer and audio device startup are excluded. P3 was busy with other jobs. This is a deployment test under current conditions, not a controlled hardware comparison.

| Host | CPU mask | Workers | First | Total |
|---|---|---:|---:|---:|
| ryzen | single | 1 | 2.068 | 22.948 |
| ryzen | physical-16 | 4 | 2.341 | 7.1 |
| ryzen | physical-16x8 | 8 | 2.781 | 4.596 |
| ryzen | SMT-32 | 4 | 2.275 | 7.091 |
| ryzen | physical-16x2 | 2 | 2.131 | 12.333 |
| ryzen | priority-6 | 6 | 2.36 | 6.25 |
| ryzen | SMT-32x8 | 8 | 2.452 | 4.314 |
| p3 | single | 1 | 4.306 | 47.715 |
| p3 | P-only | 4 | 6.62 | 20.049 |
| p3 | P+E | 4 | 5.975 | 19.4 |
| p3 | all-28 | 4 | 5.134 | 15.128 |

On Ryzen 9 9950X3D, physical masks use CPUs 0–15. SMT allows 0–31. The six-worker variant allocates four cores to each of the first two workers and two to each remaining worker. On Core i7-14700T, P-only uses one thread per performance core, P+E adds all twelve efficiency cores, and all-28 allows Linux to use every logical CPU.

Start with four warm Ryzen workers. A separate four-worker SSH test delivered the first WAV to the laptop in 2.258 seconds and all eight in 6.986 seconds at the median. Arrival times would sustain 2× playback from the first chunk in all three trials. This excludes text preparation and device latency. Eight workers offer more throughput for long selections at a higher memory cost. Use P3 as a fallback with extra buffering.

## Reproduce on these hosts

Copy the kokoro-bench directory to a fresh temporary workspace on the target. Set BUNDLE to the CKE Kokoro bundle containing native-kokoro-dispatch. Select HOST as p3 or ryzen. Check CPU numbering with lscpu first. These commands write WAVs in the current directory. Choose a specific case as a third argument to cores.py to limit memory use.

```sh
python3 native.py "$BUNDLE"
python3 cores.py "$HOST" "$BUNDLE"
```

[Trial data](kokoro-bench/results.json) includes chunk completion times, estimated minimum playback delay by speed and SHA-256 comparisons against the same machine's first serial pass. All 216 parallel chunks matched. The SSH results are a separate transport experiment.

## Try the GTK player

[Open a screenshot of the running player](reader.png)

Highlight text on X11 and press Super+A for Aloud. Check the preview and press Space to listen. No copy is needed when the app shares its selection. If the selection is missing, copy the text and choose **Use clipboard**. Run `./voice reader` or use Super+Alt+V with the updated AwesomeWM bindings. The player reads the PRIMARY selection and waits for Space before requesting CKE Kokoro speech. The local service on port 8111 is the default. To use a trusted SSH host, set LINUXUTILS_KOKORO_SSH_HOST or write its SSH alias to ~/.config/linuxutilities/reader-host. The alias appears before submission.

The first release verifies the complete response before playing. Try a short paragraph first. To try the bundled recording offline from the checkout, run `python3 scripts/voice_player.py --demo`. The recording starts paused.

Use Ctrl and plus or minus to change text size from 24 to 80 pixels. Scroll or use Page Down to read independently. F returns to the active phrase. Select a timestamp to seek. The timestamps follow Kokoro chunks, which can split sentences. Left and right skip ten seconds. Plus and minus change speed from 0.75× to 3×. Escape closes the player. The app saves only size and speed preferences. It removes temporary audio on normal exit.

## Mic-only jack adapter

The optional mic-adapter.json in the LinuxUtilities configuration directory identifies a source, its port, the laptop sink, its speaker port and a preferred Bluetooth headset prefix. Use the exact PipeWire names reported by pactl. The audio service uses this policy while the configured jack reports available. The hardware may report headphones even with only a mic attached. Rename the file before using a wired headset on the same jack and select the desired output. The policy never automatically unmutes speakers.

## Read a README or an agent response

Press Super+A or Super+Alt+V, choose **Open file**, and open a Markdown or plain text file. The standalone launcher also accepts `antshiv-reader README.md`. Read the preview before pressing Space. The selected Kokoro host receives each section as playback advances. Choose **eSpeak NG · offline** before pressing Space to keep the text on your device. This optional local synthesizer requires espeak-ng. Markdown parsing requires python3-markdown-it.

The reader keeps headings, prose, link labels, table cells and image descriptions. It skips fenced and indented code by default. Check **Include code blocks** when opening the file or run `antshiv-reader --include-code README.md` to read those too. The reader never executes a code block or loads linked content. Review sensitive text even when code blocks are skipped.

The reader splits documents into sections of up to 600 characters. Use the section buttons to browse, or let playback advance automatically. The waveform, seek bar and time display cover the current section. There can be a pause between sections while synthesis completes. Scroll or use Page Down to read ahead. **Follow voice** returns to the playing phrase.

**Super+Alt+X** closes all Antshiv reader windows, including the active agent reply, from any desktop. Use `antshiv-reader --stop` for the same action in a terminal. Escape stops the focused reader. Minimizing the player pauses playback. The global command leaves unrelated media players alone.

Desktop agent replies use the graphical reader when installed under ~/.local/share/linuxutilities/reader/scripts. Set LINUXUTILS_TERMINAL_PLAYER=1 to keep the terminal player. Press q in an interactive terminal player to exit.

## Compare Kokoro pauses

After validating the recording, the GTK reader builds a temporary playback copy. It shortens quiet padding where generated clips meet. It leaves silence inside a clip alone. The initial targets are 80 ms within a phrase, 170 ms at commas, 230 ms at clause breaks and 340 ms at sentence endings. Those values are listening preferences. The trimmer keeps a 40 ms guard on each side and never stretches a short pause.

Press **P** or click **Use original pauses** to compare the same phrase without regenerating speech. The switch restarts that phrase and recalculates the waveform and timestamps. To disable trimming, launch with `ANTSHIV_RAW_PAUSES=1`. The voice can still change intonation at clip boundaries.

### Optional parallel Kokoro

This setup requires trusted SSH hosts, a working CKE text planner and the same generated Kokoro bundle on both machines. Select the two-host entry in the voice menu to opt in. The planner receives the selected text. The renderer receives the plan, including that text. Both use SSH. No daemon or listening network port is added.

1. Place scripts/kokoro_parallel.py on both hosts. On the renderer use ~/.local/share/linuxutilities/kokoro_parallel.py and place the verified bundle at ~/.local/share/linuxutilities/kokoro-1063.
2. In ~/.config/linuxutilities/kokoro-parallel.json set `planner` to the configured reader host, `renderer` to the second SSH alias and `plan_command` to the trusted remote command that runs the helper with `plan CONFIG_PATH BUNDLE_DIRECTORY` inside the CKE Python environment. This setting executes as a shell command on the planner. Use only your own configuration.
3. The renderer starts up to six workers for one section at a time. A lock rejects concurrent jobs. Workers shut down at the end of the request. The client verifies the text spans and WAV data before starting playback. Time to start includes text preparation, worker startup, synthesis and transfer.
