# voice-typing user guide

The full reference behind the [README](../README.md): controls, settings, files, every config
key, and the per-OS details for Linux and macOS.

- [Controls](#controls) · [Settings window](#settings-window) · [Files and locations](#files-and-locations) · [Configuration](#configuration)
- [Linux](#linux) · [macOS](#macos) · [Troubleshooting](#troubleshooting) · [Start at login](#start-at-login)

## Controls

| Input | Effect |
|-------|--------|
| `Ctrl+Alt+Shift+1` | Arm / disarm (also via the tray menu **Armed**) |
| Hold **Right Ctrl** alone (armed) | Record; overlay shows "Listening…" and a live partial transcript |
| Release **Right Ctrl** | Transcribe, paste, press Enter (if `auto_enter`) |
| Hold the mouse side button **x1/back** (armed) | Same as Right Ctrl (see "Mouse side button") |
| `Esc` while holding | Cancel; nothing is pasted, the Esc is not forwarded (Linux: it is, see "Linux") |
| Any other key while holding | Abort silently; the combo (e.g. `Ctrl+C`) works normally |
| Disarmed | Right Ctrl behaves exactly as usual |
| Tray menu **Correct with local LLM** | Toggle LLM post-correction (remembered across restarts) |
| `Ctrl+Alt+Shift+2` | Flip **Only my voice** (same as the tray item); overlay says "Only my voice: ON/OFF" |
| Tray menu **Only my voice** | Transcribe only your enrolled voice (remembered across restarts) |
| Tray menu **Enroll my voice…** | 3 guided rounds (normal / close+loud / far+soft) that create or replace your voiceprints (click again to cancel) |
| Tray menu **Add more of my voice…** | One extra round appended to your voiceprints, e.g. with a cold (click again to cancel) |
| Tray menu **Reset my voice** | Delete your voiceprints (click twice within 5 s) |
| Tray menu **Settings…** | Change the push-to-talk key, mouse button and hotkeys by pressing them (see "Settings window") |
| Tray menu **Quit** | Exit |

The keys above are the defaults; all four bindings can be changed in the Settings window or in
`config.toml`.

### Settings window

Tray → **Settings…** lists the four bindings with their current value: push-to-talk key (hold),
push-to-talk mouse button, arm / disarm hotkey and the "Only my voice" hotkey.

- **Change**, then press the new key, combination or mouse side button. While the window waits,
  push-to-talk and the hotkeys are paused and the keys you press are not passed to other apps.
  `Esc` cancels; so does pressing nothing for 10 seconds.
- **Disable** switches off the push-to-talk key, the mouse button or the "Only my voice" hotkey.
  The arm / disarm hotkey cannot be disabled, and at least one push-to-talk trigger must stay.
- **Enrollment language** (Auto / English / Español) picks the language of the enrollment
  reading texts; it applies at once and is saved as `enrollment_language`.
- **Reset to defaults** restores Right Ctrl, the back button, `Ctrl+Alt+Shift+1` and
  `Ctrl+Alt+Shift+2`.

Rules: push-to-talk is a single key pressed without modifiers (a modifier such as Right Ctrl or
Right Alt is fine as the key itself); letters, digits, Space, Enter, Tab and Esc are refused
because holding them would break typing. A hotkey needs at least one modifier (Ctrl, Alt, Shift,
Win) plus a non-modifier key. The mouse trigger is the back (x1) or forward (x2) side button. A
key or combination already used by another binding is refused with a message naming it.

Changes apply immediately (no restart) and are saved to your `config.toml` (or the `--config`
file), rewriting only those four keys: your comments and other settings are kept. Editing
`config.toml` by hand still works; restart after a manual edit.

Tray colours: amber = loading, grey = disarmed, green = armed, red = recording, dark red = model failed,
blue with pause bars = paused (another tool owns the GPU, see "GPU sharing"). The tooltip says
"model unloaded" while whisper is out of VRAM.

## Behaviour notes

- Your clipboard is saved before pasting and restored afterwards. Dictations are marked
  to stay out of `Win+V` clipboard history. (Linux: text only, see "Linux".)
- Empty results and Whisper's silence hallucinations ("Subtítulos realizados por la
  comunidad de Amara.org", "Gracias por ver", …) are dropped. Newlines are flattened
  so a paste never submits early.
- Right Ctrl presses are always forwarded to the app, so holding it alone is harmless.
- Only one instance can run at a time. It also refuses to start while a build from before the
  rename (voice-typer) is running, so two copies never fight over the hotkeys.

## Files and locations

voice-typing keeps your settings and data in per-user folders, never in the repository:

| File | Windows | Linux | macOS |
|------|---------|-------|-------|
| `config.toml` | `%APPDATA%\voice-typing\` | `~/.config/voice-typing/` | `~/Library/Application Support/voice-typing/` |
| `state.json`, `voiceprint.npz` | `%LOCALAPPDATA%\voice-typing\` | `~/.local/share/voice-typing/` | `~/Library/Application Support/voice-typing/` |
| `voice-typing.log` | `%LOCALAPPDATA%\voice-typing\Logs\` | `~/.local/state/voice-typing/log/` | `~/Library/Logs/voice-typing/` |

- **First run:** when no config file exists, the example config shipped with the package
  (`src/voice_typing/data/config.example.toml`: fully commented, generic defaults) is copied to
  the config location. Edit that copy.
- **Upgrading from a version that kept files in the repository folder:** on the first start
  without a per-user config, an existing `config.toml`, `state.json` and `voiceprint.npz` next
  to `pyproject.toml` are copied (never moved or deleted) to the locations above, once, and the
  log says so. Afterwards the copies in the repository folder are ignored.
- **Upgrading from voice-typer (the previous project name):** on the first start without a
  `voice-typing` config, the files in the old `voice-typer` per-user folders (same table with
  `voice-typer` in place of `voice-typing`) are copied instead, once; they win over files in the
  repository folder, and the two sources are never mixed. Nothing is moved or deleted.
- **Overrides:** `--config <file>` or the `VOICE_TYPING_CONFIG` environment variable selects the
  config file; `--data-dir <folder>` or `VOICE_TYPING_DATA_DIR` moves `state.json`,
  `voiceprint.npz` and the log together; `--log <file>` moves only the log. Command-line flags
  win over environment variables. The old names `VOICE_TYPER_CONFIG` and `VOICE_TYPER_DATA_DIR`
  still work when the new ones are unset; the log warns that they are deprecated.

## Configuration

Edit your `config.toml` (see "Files and locations"; all keys optional; restart to apply). The
key bindings can also be changed live from tray → **Settings…**.

| Key | Default | Meaning |
|-----|---------|---------|
| `engine` | `auto` | Speech engine: `auto` (mlx-whisper on Apple Silicon when installed, else faster-whisper), `faster-whisper` or `mlx` (see [macOS](#macos)) |
| `model` | `large-v3-turbo` | Whisper model name or local path (`large-v3` is slightly more accurate, slower and needs ~3 GB of VRAM); mlx-whisper maps the name to its `mlx-community` repo |
| `cpu_model` | `small` | Model used when CUDA is unavailable and the load falls back to the CPU; `""` = same as `model` |
| `language` | `auto` | Spoken language as an ISO code (`en`, `es`, `de`, …); `auto` or `""` = Whisper detects it |
| `enrollment_language` | `auto` | Language of the "Only my voice" enrollment texts: `en`, `es` or `auto` (follows `language` when it is `en`/`es`, else the OS UI language, else English); also in Settings |
| `device` | `cuda` | `cuda` or `cpu`; CUDA failures fall back to the CPU with `cpu_model` (logged). With `cpu`, `model` is used as is |
| `compute_type` / `cpu_compute_type` | `float16` / `int8` | Precision per device |
| `toggle_hotkey` | `ctrl+alt+shift+1` | Arm/disarm combo |
| `voice_toggle_hotkey` | `ctrl+alt+shift+2` | Flips "Only my voice"; `""` disables it (see "Only my voice") |
| `ptt_key` | `right_ctrl` (macOS: `right_cmd`) | Push-to-talk key (`right_alt`, `f13`…`f24`, `caps_lock`, …; macOS names `right_cmd`, `right_option`, … also work) |
| `ptt_mouse_button` | `x1` | Mouse side button as a second push-to-talk trigger: `x1` (back), `x2` (forward) or `none`; unknown values warn and mean `none` |
| `auto_enter` | `true` | Press Enter after pasting |
| `start_armed` | `true` | Start armed, so no toggle hotkey is needed after launch (a GPU-lock pause still wins) |
| `enter_delay` | `0.08` | Seconds between Ctrl+V and Enter |
| `inject_mode` | `auto` | Linux only: `auto` (type when reliable, else paste), `type` or `clipboard` (see [Linux](#linux)) |
| `paste_shortcut` | `""` | Linux only: paste shortcut, e.g. `ctrl+v`; `""` = per window on X11 (terminals `ctrl+shift+v`, other apps `ctrl+v`), `ctrl+shift+v` on Wayland |
| `live_preview` / `live_preview_interval` | `true` / `1.0` | Live partial transcript and its refresh period (s) |
| `incremental` | `true` | Transcribe (and correct) finished pieces while you speak, so release-to-paste stays short on long dictations; `false` = whole recording on release (see below) |
| `chunk_min_pause_s` / `chunk_max_s` / `commit_lag_s` | `0.5` / `25.0` / `1.5` | Pause that may end a piece; longest piece before it is cut at the best shorter pause; how far behind the live edge a cut must be |
| `overlay_hide_after` | `1.5` | Seconds a final status stays visible |
| `vocabulary` | tech terms list | Names Whisper should spell right (see below); `[]` disables |
| `initial_prompt` | `""` | Raw Whisper prompt; when set it replaces the one built from `vocabulary` |
| `[replacements]` | none | Post-transcription fixes, `"wrong" = "right"` |
| `log_transcripts` | `true` | Log each dictation's Whisper text, LLM reply and pasted text (see Troubleshooting) |
| `[llm]` `enabled` | `false` | Correct the final transcript with a local LLM (see below) |
| `[llm]` `base_url` / `model` | `http://127.0.0.1:1234/v1` / `qwen/qwen3-4b-2507` | LM Studio server and model id |
| `[llm]` `timeout_s` / `load_timeout_s` | `5.0` / `60.0` | Timeout (s) for a loaded model / for a request that may wait for a model load |
| `[llm]` `ttl_s` | `600` | Idle seconds before LM Studio unloads the model (frees VRAM) |
| `[llm]` `autostart_server` / `prewarm` | `true` / `true` | Start the LM Studio server if it is down; start loading the model on key press |
| `[llm]` `max_tokens` | `512` | Reply cap |
| `[whisper]` `idle_unload_min` | `15` | Unload whisper after this many minutes without dictation; `0` = never |
| `[speaker]` `enabled` | `false` | Only my voice (the tray toggle wins, see below) |
| `[speaker]` `threshold` | `0.6` | Minimum cosine similarity to your best-matching voiceprint for speech to be kept |
| `[speaker]` `max_prints` | `12` | Most voiceprints kept; beyond it the oldest *added* print is dropped (enrollment prints stay) |
| `[speaker]` `append_min_similarity` | `0.3` | "Add more of my voice" is refused when the new print is below this vs. every stored print |
| `[speaker]` `min_segment_s` / `max_window_s` / `merge_gap_s` | `0.7` / `3.0` / `0.3` | Shortest window that is checked; longest window; pauses that do not split speech |
| `[gpu]` `lock_path` / `poll_interval_s` | `""` / `2.0` | GPU lock file (empty = the per-OS default below; Windows: `%LOCALAPPDATA%\AI-Tools\gpu-lock.json`) and how often it is read |

### Incremental transcription while speaking

Without it, releasing the key transcribes the whole recording from scratch (90 s of speech:
~6 s of Whisper plus ~2 s of LLM), and the live preview re-transcribes the whole growing
buffer every second. With `incremental = true` (default):

- **Pieces are committed while you speak.** Every preview tick looks for a pause of at least
  `chunk_min_pause_s` (Silero VAD) that sits at least `commit_lag_s` behind the live edge and
  ends a piece of 2 s to `chunk_max_s`; it cuts in the middle of that pause (the latest one
  that qualifies). A long stretch without such a pause is cut at its longest shorter pause
  once it passes `chunk_max_s` (hard cut at `chunk_max_s` if there is none at all).
- **Each piece is transcribed once** (full quality) on a single Whisper worker, with the
  vocabulary prompt plus the last ~200 characters of the previous piece as `initial_prompt`
  (capped at 600 characters, so the vocabulary is never pushed out). With LLM correction on,
  each piece is corrected in the background as soon as it is transcribed (same prompt,
  guardrails and email repair; LLM gate, cooldown, warm-up and GPU-lock pause respected).
- **The live preview** shows the committed text (corrected once available) plus a fast
  transcription of only the uncommitted tail, never the whole buffer.
- **On release** only the tail (usually a few seconds) is transcribed and corrected; pieces
  still in flight are waited for. The texts are joined with clean seams (Whisper's `...` at
  a cut is dropped, a sentence-case capital that continues a sentence is lowercased unless it
  is a `vocabulary` term).
- **Correctness first:** if any piece fails, the captured audio does not match what was
  committed, or the microphone records at a different rate (resampled capture), the release
  falls back to the whole-recording transcription. Esc, disarm and a GPU-lock pause discard
  the pending pieces.
- **Only my voice** filters each piece on its own audio before Whisper (cuts sit inside a
  pause longer than `merge_gap_s`, so a committed piece's windows and decisions are final);
  the preview filters the tail the same way.
- The log shows, per dictation, every piece (`transcript chunk 2/5 12.3-20.1s whisper: ...`,
  its LLM reply and final text), how many pieces were committed while recording, and the
  release-to-paste split (`release->paste 0.9s (incremental: chunk wait ..., tail whisper
  ..., tail llm ..., paste ...)`); the whole-recording path logs the same split.

Trade-off: Whisper and the LLM see one piece at a time (plus the previous text as context)
instead of the whole dictation, so a seam can occasionally change punctuation or casing.
Set `incremental = false` to compare.

### Mouse side button

With `ptt_mouse_button = "x1"` (default; `"x2"` = forward button, `"none"` = off) holding
the side button behaves exactly like holding Right Ctrl: press records (and prewarms the
LLM), release transcribes, pastes and sends, `Esc` while held cancels.

- While armed, the configured button's press and release are swallowed so the browser does
  not go back/forward. Disarmed, the button works normally.
- Both triggers share one session: the trigger that started it owns it, only its release
  ends it, and the other one is ignored meanwhile (the other's press/release is still
  swallowed if it is the mouse button).
- Typing other keys while holding the mouse button does not abort (the "other key aborts"
  rule exists for Right Ctrl combos); `Esc` still cancels.
- **Razer Synapse (or any mouse software):** if it remaps the side buttons to keystrokes or
  macros, Windows never sees an XButton and this trigger will not fire. Restore the buttons'
  default function (Back/Forward) in Synapse. Injected events are ignored.

### Vocabulary and replacements

`vocabulary` is turned into a short, punctuated prompt that depends on `language`:

- `es`: `Hola. Trabajo con GitHub, Python, JavaScript y TypeScript. Uso Docker, ...`
- `en`: `Hello. I work with GitHub, Python, JavaScript and TypeScript. I use Docker, ...`
- `auto` and every other language: a neutral list, `GitHub, Python, JavaScript, ...`, so the
  prompt never pushes Whisper toward a language you are not speaking.

Whisper copies the spelling of those terms and the punctuation style of the prompt. It is
passed as `initial_prompt` to both the final transcription and the live preview (the term
list is capped at ~400 characters to respect Whisper's ~224-token prompt limit). faster-whisper's
`hotwords` option is deliberately not used: it injects extra tokens into the same prompt slot
and is redundant when an `initial_prompt` is set.

**Names and surnames:** add the ones you dictate (your own, colleagues', product names) to
`vocabulary`, spelled exactly right, e.g. `"Ferretti"`. Whisper otherwise hears common words
("Ferretti" → "feretto") or drops a letter ("Feretti"), and the LLM correction uses the same
list to respell names inside email addresses. Keep the list short: the prompt is capped.

`[replacements]` is a plain text fix applied after transcription (and in the live preview):
whole-word, case-sensitive, keys exactly as written, e.g. `"Antropic" = "Anthropic"`.

`large-v3` is slightly more accurate than `large-v3-turbo` but the live preview refreshes
slower and it needs about twice the VRAM.

### Local LLM correction (optional)

Whisper mishears names and cannot assemble dictated emails. With LLM correction on, the
final transcript (after the filters and `[replacements]`) is sent to a small local model in
[LM Studio](https://lmstudio.ai) that fixes only transcription errors: misheard names and
tech terms (built-in list plus your `vocabulary`), spoken emails/URLs
(`martín ferretti arroba gmail punto com` → `martinferretti@gmail.com`), punctuation and
capitalisation. It is told never to translate, rephrase, or answer the text.

1. Download the model once: `lms get qwen/qwen3-4b-2507@q6_k` (Qwen3 4B Instruct 2507,
   3.3 GB, non-thinking, multilingual; about 3.5 GB of VRAM while loaded, next to Whisper).
2. Tick **Correct with local LLM** in the tray menu (or set `[llm] enabled = true`).
   You do not load the model yourself; keep LM Studio installed and, ideally, open.

**How the model is loaded and freed (VRAM is free when you are not dictating):**

- **Server autostart:** at startup, and when you tick the tray item, voice-typing checks
  `base_url`; if the server is down it runs `lms server start` once in the background
  (`autostart_server`). That only starts the server, it never loads a model. The outcome
  is logged. (LM Studio's own options for this are *Settings → "Run LLM server on login"*
  and *Developer → Server Settings → start the server on app launch*; voice-typing does not
  change them.)
- **On-demand load (JIT):** LM Studio loads the model on the first request that names it.
  This needs *Developer → Server Settings → Just-in-Time model loading* on (the default;
  `justInTimeModelLoading` in `~/.lmstudio/.internal/http-server-config.json`).
- **Prewarm:** pressing Right Ctrl fires a one-token background request, so the model loads
  while you speak (observed: ~2 s cold load). It is skipped if one is already running, if
  the model answered in the last 60 s, or during the failure cooldown. The key hook is
  never blocked.
- **Idle unload:** every request carries `ttl = ttl_s` (600 s), so LM Studio unloads the
  model after 10 minutes without dictation; each request resets the timer. `lms ps`
  shows the remaining TTL.
- **Timeouts:** the correction waits for a running prewarm, then uses `timeout_s` when the
  model is known to be loaded and `load_timeout_s` when it may still have to load, so a
  cold first dictation is corrected instead of falling back.

- **Toggle persistence:** the tray item writes `state.json` (user data folder, see "Files and locations");
  a value there wins over `[llm] enabled`. `config.toml` is never rewritten (its comments
  stay intact). Delete `state.json` to fall back to the config value.
- **Fallback:** any error, timeout (`timeout_s`), unreachable server, or a reply that fails
  the sanity checks (empty, leftover `<think>`, length far from the original, looks like an
  answer, too few original words kept) pastes the uncorrected Whisper text and logs a warning.
  After a network/HTTP failure the LLM is skipped for 60 s, so a stopped server does not
  add its ~2–4 s connection delay to every dictation (toggling the item retries at once).
- **Latency:** the overlay shows "Correcting…" while the model runs; with the model loaded a
  correction took 0.15–0.2 s on an RTX 5070, a cold load plus correction ~2.4 s. The live
  preview never uses the LLM.
- **Emails:** after the model assembles an address, a deterministic check fixes small typos
  in its local part against the words you dictated before "arroba"
  (`martonferretti@…` → `martinferretti@…`), strips accents the model kept
  (`martínferretti@…` → `martinferretti@…`) and respells a word one letter away from a
  single-word `vocabulary` term (`martinferetti@…` → `martinferretti@…` when `Ferretti` is
  listed). An address that matches no dictated words closely is left alone.
- **Emails Whisper already wrote with "@":** Whisper often hears "arroba" and writes the
  `@` itself, leaving the name split: `mi correo es Martín Feretti@gmail.com`. The model is
  taught (with examples) to join name words before the `@` into the address
  (`Mi correo es martinferretti@gmail.com`) but not prepositions or verbs
  (`escríbele a Juan@gmail.com` → `Escríbele a juan@gmail.com`), and to leave well-formed
  addresses unchanged. The deterministic check above also uses the words before that `@`.
  If Whisper drops a word entirely (`martin@gmail.com`) nothing can bring it back.
- Do not point `[llm] model` at `qwen3.8-27b-uncensored`: it is a speculative-decoding
  *draft* GGUF that crashes when loaded on its own. The 27B model does not fit next to
  Whisper.

### Only my voice (speaker verification)

When someone else talks while you hold push-to-talk (your partner asks you something, people
talk behind you), only your own speech is transcribed.

1. **Enroll:** tray → **Enroll my voice…**. Three guided rounds of about 20 s each; the
   overlay shows **Round N/3**, the instruction, a short text to read (each round has its own,
   in English or Spanish, with a few numbers and common tech words) and a countdown (3 s to get ready, 20 s to read):
   - Round 1 — *Normal: your usual distance and tone.*
   - Round 2 — *Closer to the mic and louder / more energetic.*
   - Round 3 — *Further from the mic and softer.*

   The text language follows `enrollment_language` (`auto`: your `language` if it is `en` or
   `es`, else the OS UI language, else English; set it in Settings or `config.toml`).
   Each round needs at least 8 s of speech. A round with too little speech says why and
   restarts (up to 3 attempts, then the enrollment fails). Click the tray item again to cancel.
   Your previous voiceprints are kept until all three rounds succeed; then they are replaced.
   Enrollment is refused while recording or paused.
2. **Turn it on:** tick **Only my voice** in the tray. Ticking it before you have enrolled
   starts the enrollment and turns the filter on when it succeeds.
   **Hotkey:** `Ctrl+Alt+Shift+2` (`voice_toggle_hotkey`) flips the same setting from anywhere,
   armed or disarmed, and the overlay says "Only my voice: ON/OFF". Unlike the tray item it never
   starts the enrollment: with no voiceprint it shows "Enroll your voice first (tray → Enroll my
   voice…)" and stays off. It is swallowed (the focused app never sees it), one flip per press
   (auto-repeat ignored), and ignored while recording (swallowed, no notice) or enrolling (no
   notice, logged). While paused (GPU lock) it still flips the preference, like the tray item.
   Another app on this PC may already own a Ctrl+Alt+Shift combo: if it does not respond, change
   `voice_toggle_hotkey` in your `config.toml` and restart.
3. **When it misses you** (a cold, tired voice, another room): tray → **Add more of my
   voice…** and speak in that condition. One ~20 s round is *added* as a new print; nothing is
   deleted. If the new print is unlike every stored one (below `append_min_similarity`, 0.3)
   it is refused with "Sounds like a different voice" — that is usually the TV or someone else
   talking — and nothing is saved. At most `max_prints` (12) prints are kept: beyond that the
   oldest *added* print is dropped; the three enrollment prints are never dropped.
4. **Reset my voice** deletes the voiceprint file and turns the filter off. It asks for a
   second click within 5 s.

How it works: after you release push-to-talk, voice-typing finds the speech in the recording
(Silero VAD, the one that ships with faster-whisper), merges pauses shorter than `merge_gap_s`,
cuts long speech into windows of at most `max_window_s` (3 s), and computes a speaker embedding
of each window on the CPU. Each window is scored against **every** stored print and keeps the
**highest** cosine similarity; windows whose best score is below `threshold` are dropped; the rest are joined with 0.2 s of silence and only that goes to
Whisper. If nothing is kept, nothing is pasted and the overlay says **Not your voice**.
Windows shorter than `min_segment_s` (0.7 s) are too short to judge: they follow the nearest
checked window (a tie keeps them); if no window is long enough to check (a lone "sí"),
everything is kept. The check took about 0.05–0.16 s for 7–20 s of audio. If the filter itself
fails, the audio is transcribed unfiltered and the error is logged.

**The live preview is filtered too.** While "Only my voice" is on, each preview tick runs the
same check on the audio recorded so far and transcribes only the kept speech, so the overlay
shows what will be pasted. When the latest window was dropped it adds a short
`· ignoring other voice` hint. Scores are cached per dictation, keyed by the window's sample
range plus a digest of its samples: a window whose speech has ended is embedded once and reused
by later ticks **and by the final pass** (a hit means byte-identical input, so the result is the
same as recomputing; a changed or resampled window simply misses). Windows of the speech still
being spoken are re-cut and re-scored on each tick, so the preview's decision for the newest
window, or for a short window that follows a neighbour not heard yet, can still change; the
pasted text always comes from the final pass. Ticks never overlap: one preview thread per
dictation runs them back to back, so a slow tick only delays the next one. If the filter fails
during the preview, the preview stops instead of showing unfiltered text.

**Why the best of several prints and not one average:** the same voice close and loud vs. far
and soft lands in different places of the embedding space (in the synthetic check below the
"far" print had a similarity of only 0.08 to the "normal" one). One averaged voiceprint sits
between them and can be far from both, so far/soft speech scored 0.39 against it and was
dropped, but 0.62 against the "far" print. Scoring against the nearest print keeps each
condition you recorded. The price: every extra print is one more chance for a similar voice
to match (in the synthetic check a *far, reverberant* other voice reached 0.61 against the
far print), which is why prints are capped and dissimilar additions are refused.

**Model:** [WeSpeaker ResNet34-LM](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM)
(VoxCeleb2, CC BY 4.0, 26.5 MB ONNX, 256-dim embeddings), run with onnxruntime on the CPU
(no GPU memory, no PyTorch). It is downloaded once, on first use, into the Hugging Face cache
(`%USERPROFILE%\.cache\huggingface\hub\models--Wespeaker--wespeaker-voxceleb-resnet34-LM`),
pinned to one revision. Features follow WeSpeaker's ONNX example exactly: 80-bin Kaldi fbank
(25 ms / 10 ms, hamming, no dither) via `kaldi-native-fbank`, mean-normalised per window.

**Tuning the threshold:** every dictation logs a line like
`speaker filter in 0.10s (threshold 0.50): kept 2/3: 0.03-2.83s sim=0.812 normal kept | 3.40-5.10s sim=0.231 normal dropped`
(the label is the print that matched best). Each enrollment round logs how similar its own
chunks are to its print and to the prints already stored
(`Round 3/3 (far-soft) attempt 1: ... chunk similarity min=... mean=..., vs stored prints: normal=..., close-loud=...`).
If your own windows get dropped, lower `[speaker] threshold` (e.g. 0.4) and restart; if other
voices get through, raise it. The default 0.5 comes from a synthetic check (same TTS voice
0.87–0.91, other TTS voices 0.25–0.50); real voices through a real mic vary more, so check
your log after a few dictations.

**Limits:**

- Overlapping speech is not separated: a window where you and someone else talk at the same
  time is kept or dropped as a whole, so their words can come through (or yours be lost).
- Someone talking right after you with no pause shares at most one 3 s window with you.
- Your voice changes (a cold, whispering, a different mic or room) lower the similarity:
  use **Add more of my voice…** in that condition, or lower the threshold.
- The dissimilar-addition guard only stops clearly different voices: in the synthetic check
  an other-speaker addition scored 0.30, the same as a heavily muffled addition of the owner.
- Very similar voices may pass. It is a convenience filter, not a security feature.

**Privacy:** the voiceprints are 256-number vectors (one per round, with its label and date) in
`voiceprint.npz` in your user data folder (see "Files and locations"; never uploaded). A single-voiceprint file
from the previous version is read as one print labelled `legacy` and rewritten in the new
format the next time you enroll or add. No audio is saved: the enrollment recording and the dictations
stay in memory, and the log holds only timings and similarity scores. **Reset my voice** (or
deleting `voiceprint.npz`) forgets your voice.

### Whisper loading and idle unload

The Whisper model holds VRAM while loaded (about 1.6 GB for `large-v3-turbo`, 3 GB for
`large-v3`), so it is not kept forever:

- **Loads:** at startup (as before), when you arm, and when you press push-to-talk while it
  is unloaded. In that last case recording starts immediately (audio capture needs no GPU),
  the overlay shows "Loading model… (listening)", and the transcription waits for the load.
  If the load fails the overlay says so and the utterance is dropped.
- **Idle unload:** after `[whisper] idle_unload_min` minutes (15) without a dictation the model
  is unloaded (`0` = never). The next arm or push-to-talk reloads it.

### GPU sharing with other local tools

voice-typing can yield the GPU to another local tool through a small lock file (nothing
happens if no tool writes it). Every ~2 s it reads the shared lock file, by default:

| OS | Default lock file |
|----|-------------------|
| Windows | `%LOCALAPPDATA%\AI-Tools\gpu-lock.json` |
| Linux | `$XDG_RUNTIME_DIR/AI-Tools/gpu-lock.json`; without `XDG_RUNTIME_DIR`: `${XDG_STATE_HOME:-~/.local/state}/AI-Tools/gpu-lock.json` |
| macOS | `~/Library/Application Support/AI-Tools/gpu-lock.json` |

Every tool sharing the GPU must use the same path (or set `[gpu] lock_path`). The lock is **valid** when the file
parses, `owner` is neither `voice-typing` nor `voice-typer` (the previous name, also treated as self), `pid` is a live process and `heartbeat_at` (UTC ISO-8601)
is less than 30 s old (5 s of clock jitter into the future tolerated; a missing `version` is
read as 1). Anything else means the GPU is free, so a crashed holder blocks for at most ~30 s.

While a valid lock exists voice-typing is **paused**:

- A recording in progress is cancelled (nothing is pasted). A dictation already being
  transcribed finishes and is pasted, but without LLM correction.
- Whisper is unloaded (after that dictation), then voice-typing's own LM Studio model
  (`[llm] model`, all its instances) is unloaded with `lms unload <identifier>`. Other models
  you loaded in LM Studio are never touched; if the server is down nothing is attempted. Prewarm
  is off while paused. Failures are only logged.
- The tray turns blue with pause bars, tooltip "Paused: meeting in progress".
- Right Ctrl, the mouse side button, the arm hotkey and the tray **Armed** item only show
  "Paused: meeting in progress". The mouse button is not swallowed while paused (back/forward
  work). The tray item **Correct with local LLM** still flips the preference but loads nothing.

When the lock disappears or goes stale voice-typing resumes in its previous armed/disarmed state;
whisper reloads lazily on the next arm or push-to-talk. Typical unload latency after the lock
appears: up to one poll (2 s) plus any dictation already being transcribed, plus about a second
to unload.

## Linux

Linux works on X11 and Wayland, with a few differences from Windows that come from the OS. It
was developed against WSLg (Ubuntu 22.04 under Windows) and unit tests; real desktops (GNOME,
KDE, Sway) are expected to work as described here but were not all tested.

### Setup

1. System packages (the same lists, machine-readable, are in `packaging/linux-deps.toml`):

   | | Debian / Ubuntu | Fedora | Arch |
   |---|---|---|---|
   | Always | `libportaudio2` | `portaudio` | `portaudio` |
   | X11 session | `xdotool xclip` | `xdotool xclip` | `xdotool xclip` |
   | Wayland session | `wl-clipboard wtype` (+ `ydotool` on GNOME/KDE) | same | same |

2. Global hotkeys read the keyboard and mouse directly from `/dev/input`, which needs the
   `input` group: `sudo usermod -aG input $USER`, then log out and back in. (Any program of
   yours can then read every keystroke; that is what a global hotkey requires on Linux.)
3. `uv sync`, then `uv run voice-typing` (or `uv run python -m voice_typing`).

The first log lines say what was picked, for example
`linux: session=x11 hotkeys=evdev typing=xdotool keys=xdotool clipboard=xclip`.

### How it differs from Windows

- **Hotkeys are observed, not swallowed.** Linux has no way to swallow a single key without
  grabbing the whole device from every other app, so Right Ctrl, the arm/disarm combo and
  `Esc` (cancel) also reach the focused app. Right Ctrl alone is harmless; a combo the focused
  app uses itself will trigger there too. The mouse side button also does its usual job:
  browsers go back on `x1`. Set `ptt_mouse_button = "none"` (or `x2`) if that bothers you.
- **Hotkey backends.** `evdev` (the `input` group) works everywhere, X11 and Wayland, and also
  while the Settings window captures a key. Without the group, an X11 session falls back to the
  X RECORD extension (logged as a warning); on Wayland that fallback only sees keys typed into
  X11 (XWayland) apps, so the group is effectively required there. With neither, the app stops
  with a message naming the fix.
- **Typing vs pasting (`inject_mode`).** Terminals paste with Ctrl+Shift+V, most other apps
  only with Ctrl+V, so where it is reliable the text is typed as keystrokes instead:

  | Session | `auto` (default) | `type` | `clipboard` |
  |---|---|---|---|
  | X11 | xdotool types ASCII text; text with accents is pasted | xdotool types everything (accents may be dropped; they were under XWayland) | paste |
  | Wayland, wlroots (Sway, Hyprland, ...) | wtype types everything | same | paste |
  | Wayland, GNOME / KDE | paste (wtype is unsupported there) | ydotool types ASCII (US layout only), else paste | paste |

  Pasting uses `paste_shortcut`. Empty (default) means: on X11, Ctrl+Shift+V when the focused
  window is a terminal (by its WM_CLASS) and Ctrl+V otherwise; on Wayland, where the focused
  app cannot be identified, Ctrl+Shift+V (pastes in terminals and browsers, not in every
  native app: set `paste_shortcut = "ctrl+v"` if you mostly dictate into GUI apps). Keys are
  pressed with xdotool (X11) or wtype, then ydotool (Wayland). A missing tool shows a message
  naming the package. ydotool needs its daemon `ydotoold` running and access to `/dev/uinput`.
- **Clipboard:** text only. The previous text is restored after a paste; an image or file on
  the clipboard is not kept (the clipboard is cleared instead).
- **Tray.** pystray uses AppIndicator when PyGObject is importable, else an X11 tray icon
  without a menu (a click toggles Armed). With no tray at all (GNOME without the AppIndicator
  extension, WSLg) the app runs without an icon. Either way, `voice-typing --settings` opens
  the Settings window of the running instance (or starts one with it open) and
  `voice-typing --quit` stops it; they talk to a per-user socket in `$XDG_RUNTIME_DIR`. For the
  full menu: install the `tray` packages from `packaging/linux-deps.toml`, then
  `uv pip install PyGObject` and start with `uv run --no-sync voice-typing` (a plain `uv sync`
  removes packages that are not in the lock file).
- **Overlay:** a Tk window (X11 or XWayland) that stays on top without taking focus; it is
  shown and hidden rather than faded, and clicks do not pass through it.
- **GPU:** the pip CUDA libraries (`nvidia-cublas-cu12`, `nvidia-cudnn-cu12`) are preloaded
  before CTranslate2 starts, so no `LD_LIBRARY_PATH` is needed. Without an NVIDIA driver this
  is skipped and the CPU fallback applies.
- **Single instance:** lock files in `$XDG_RUNTIME_DIR`, freed by the kernel when the app exits.

## macOS

macOS (Apple Silicon, macOS 14 Sonoma or newer) works like Windows: the hotkeys are swallowed,
the text is pasted with Cmd+V and the clipboard is restored. It was written without a Mac at
hand: the macOS-specific code is unit-tested on Windows/Linux, and the hardware parts (event
taps, permissions, menu bar, Metal) have had little testing on real Macs so far. Intel Macs are not
supported by the current dependency set (onnxruntime, used by faster-whisper's voice detector,
publishes no Intel macOS wheels).

### Setup

1. Install [uv](https://docs.astral.sh/uv/) (`brew install uv` or the installer script).
   Nothing else: the microphone library (sounddevice) ships its own PortAudio, and uv's
   Python includes Tk. (With Homebrew's Python instead, also `brew install python-tk@3.13`.)
2. `uv sync --extra mlx` (Apple GPU engine, recommended; it also installs PyTorch) or plain
   `uv sync` (faster-whisper on the CPU with the `small` model).
3. `uv run voice-typing`. The first start asks for the permissions below and stops with the
   exact steps if one is missing; grant it, then start again.

### Permissions

macOS grants these to the app that starts voice-typing (Terminal, iTerm2, Visual Studio
Code, ...), not to Python. After switching one on, quit and restart voice-typing.

| Permission | Where | Why |
|---|---|---|
| Accessibility | System Settings → Privacy & Security → Accessibility | Global hotkeys that can be swallowed (an active event tap) and posting Cmd+V / Enter |
| Input Monitoring | System Settings → Privacy & Security → Input Monitoring | Reading the keyboard; some macOS versions ask for it too (a warning is logged if missing) |
| Microphone | System Settings → Privacy & Security → Microphone | Recording; macOS asks the first time you dictate |

If you revoke Accessibility while voice-typing runs, it removes its event tap at once (an
active tap without the permission can freeze input system-wide) and the hotkeys stop.

### Defaults and differences

- **Push-to-talk: Right ⌘ Command.** Most Mac keyboards (every MacBook) have no Right Ctrl, and
  Right Option types characters such as `@` on Spanish or German layouts. Like Right Ctrl on
  Windows, Right Command alone is never swallowed and Cmd shortcuts typed with it still work
  (they just abort the dictation). Change it in Settings or with `ptt_key = "right_shift"`,
  `"f13"`…`"f20"`, ... The arm/disarm and "Only my voice" hotkeys stay
  `Ctrl+Option+Shift+1` / `2`. In `config.toml`, `cmd`/`command` and `option`/`opt` are
  accepted spellings of `win` and `alt`; the Settings window writes the macOS names.
- **Menu-bar icon** with the full menu (Armed, LLM correction, Only my voice, Settings…,
  Quit). The app has no Dock icon. `voice-typing --settings` / `--quit` also work from a
  terminal (per-user socket in the temp dir).
- **Overlay:** floats above every window and Space, never takes focus, lets clicks through.
- **Speech engine:** `engine = "auto"` uses mlx-whisper on the Apple GPU when it is installed
  (`--extra mlx`), loading the `mlx-community` version of `model`
  (`large-v3-turbo` → `mlx-community/whisper-large-v3-turbo`; a Hugging Face repo id is used
  as is). Otherwise faster-whisper runs on the CPU (it has no Metal backend) with `cpu_model`.
  mlx-whisper has no beam search and no voice-activity filter: previews are one greedy pass,
  and long silences can occasionally produce a stray word.
- **Paste** is always Cmd+V (`inject_mode` and `paste_shortcut` are Linux-only). It is posted
  as the key at the V position, which is right for QWERTY, QWERTZ, AZERTY and Spanish
  layouts but not for Dvorak/Colemak. The clipboard keeps every type (text, images, files)
  and the transcript is marked transient so clipboard managers skip it.
- **Only my voice, the LLM correction, GPU-lock pausing** work as on Windows (the GPU lock lives
  in `~/Library/Application Support/AI-Tools/`; there is no CUDA to prepare).

### 5-minute smoke checklist

1. `uv sync --extra mlx`, then `uv run voice-typing --selftest` from Terminal. The first run
   asks for Accessibility: allow Terminal in System Settings, quit, run it again. Expect
   `selftest: PASS` and `device=mlx` in the output (the first model download takes a while).
2. `uv run voice-typing`. A microphone icon appears in the menu bar (amber → green when
   armed); no Dock icon.
3. Open TextEdit, hold **Right ⌘**, say a sentence, release: allow the microphone the first
   time, then the text appears followed by Enter, and whatever you had copied before is still
   on the clipboard (Cmd+V elsewhere).
4. Same in Terminal; then try the mouse back button (if your mouse has one) as push-to-talk.
5. `Ctrl+Option+Shift+1` disarms/arms (icon grey/green); `Esc` while holding cancels.
6. Menu bar → **Settings…**: change push-to-talk to F13 or Right ⇧Shift and back with **Reset**.
7. Menu bar → **Quit voice-typing** (or `uv run voice-typing --quit`). Logs:
   `~/Library/Logs/voice-typing/voice-typing.log`; please send it with any failure.

## Troubleshooting

- **Logs:** `voice-typing.log` in the log folder (see "Files and locations"; rotated at 1 MB
  with 3 backups, so it never exceeds ~4 MB). The first lines name the config file in use.
- **Transcript debug log:** with `log_transcripts = true` (default) every dictation logs, at
  INFO, `transcript whisper:` (text after the filters/replacements), `transcript llm reply
  (accepted|rejected by guardrails):` (the model's raw reply, when LLM correction ran) and
  `transcript pasted:` (the final text). Use it to tell whether a wrong word came from Whisper
  or from the model. It stays on your PC; set `log_transcripts = false` to log only lengths
  and timings.
- **Health check:** `uv run python -m voice_typing --selftest` starts the model, keyboard
  and mouse hooks, tray and overlay, prints the device in use, and exits (`selftest: PASS`).
- **GPU:** developed on an RTX 5070 (Blackwell) with ctranslate2 4.9.4 and the
  `nvidia-cublas-cu12` / `nvidia-cudnn-cu12` wheels; their DLL folders are added to the
  search path automatically. If the log says "running on CPU fallback", check the NVIDIA driver.
- **Text not pasted into an elevated (admin) window:** Windows blocks input from a
  non-elevated process into elevated ones. Run voice-typing elevated too if needed.
- **Linux:** the log's `linux: session=... hotkeys=... typing=... keys=... clipboard=...` line
  says which backend and tools were picked; warnings name the package to install. See "Linux".

## Start at login

The installers ask whether to start voice-typing at login (`install.ps1 -Autostart`,
`install.sh --autostart`): a shortcut in the Windows Startup folder, an entry in
`~/.config/autostart/` on Linux, or the LaunchAgent `~/Library/LaunchAgents/io.github.voice-typing.plist`
on macOS. Delete that file (or run the uninstaller) to undo. With `start_armed = true` (the
default) it is ready to dictate right after login.

Manual setup on Windows from a checkout: `Win+R` → `shell:startup` → **New → Shortcut** with
target `<repo>\.venv\Scripts\pythonw.exe -m voice_typing` and **Start in** the repo folder.
