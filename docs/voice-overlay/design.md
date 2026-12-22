# Antshiv Voice for AwesomeWM

Concepts only. [Listening](listening.png) · [Review](review.png)

Super+V captures the originating X11 client before drawing anything. Use one translucent, non-focusing AwesomeWM wibox per output with one card centered on the originating screen. Keep the destination visible. Render a live microphone envelope in Cairo at 30 Hz, with partial text from the existing CKE recognizer. Use a solid card without dimming if compositing is unavailable.

## Interaction contract

- Start with a preview using simulated audio and no injection. Keep the existing voice pane available throughout rollout.
- Use a temporary keygrabber. Enter stops recording once, waits for the final transcript and initiates exactly one paste. Ignore repeated Enter events until release. Escape cancels pending delivery. Always release grabs on timeout, cancellation or failure.
- Validate the original destination again before delivery. Keep the existing Terminator pane identity. Only send automatically to a confirmed agent. Generic terminals and editors get paste only. Suppress capture in identified password fields. If the destination changes or cannot be verified, keep the transcript for manual copy.
- Firefox needs tab and field identity beyond the window ID. Try accessibility events first. Never infer a field from a title. Review shows a preview only, even though the concept illustration repeats text in the underlying editor.
- Preserve Super+Shift+V for spoken summaries. Share the overlay for speaking, pause and stop. Stop playback before enabling the microphone. Introduce explicit command mode separately from dictation.

## Acceptance checks

Test both monitors independently, fullscreen, tab changes, split panes, closed targets, denied mic, delayed final text, Enter auto-repeat, Escape during recognition, and compositor off. Verify no accidental submit, duplicate paste, lost transcript on delivery failure or focus theft. Measure keypress to first visible feedback and final transcript to paste.
