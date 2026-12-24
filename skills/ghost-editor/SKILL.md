---
name: ghost-editor
description: 'Turn a phone recording of someone talking into a finished reel or Short: best take per sentence, pauses out, captions on the spoken word, motion scenes, sound effects and a check of all frames. Use when the user hands over a talking recording, or names one of its styles. Not for screen recordings.'
---

> **In this setup** `$S` is `~/.claude/skills/ghost-editor`. It is made for upright talking-head reels; for other films take its parts (choosing takes, trimming pauses, captions on the word, sound effects against the voice, checking all frames) and leave cutting and delivery to `ffmpeg-skill`.
>
> - The machine's own `node` and `ffmpeg` may be too old (HyperFrames needs Node 22; a phone's rotation and the transitions need a current FFmpeg). Run every command of this skill, its recipes and its references that starts a script, `node`, `ffmpeg` or `ffprobe` through `~/.claude/bin/mercy-run`, which puts the package's Node and FFmpeg first on the PATH.
> - `GEMINI_API_KEY` and `ELEVENLABS_API_KEY` come from the environment. If one is missing, skip that step and say which; keys are never asked for in chat.
> - Pictures come from the user's footage or from generation, not from stock, image search, trends or memes, unless the user asks.
> - Renders are single commands through `scripts/hf.sh`. `hyperframes preview` and `--open` start a server and a browser: send file paths instead.
> - Files the skill writes into its own folder hold the user's taste and people rules, and that folder is in a public repository: never stage them. Give `save_style.py` a `--verify-dir` inside the project.
> - On Linux the caption reader in `broll_qa` reports "OCR unavailable"; that is normal.

# ghost-editor

One recording in, one reel out. The creative work is choosing takes and
planning beats. The scripts do everything else the same way every time: cut
math, zoom tweens, captions, SFX levels, asset copying, QA. Nothing on
screen says anything the speaker did not say. A meme is a reaction, so it
lands ON or just AFTER the punchline, never before it.

Skill dir: `~/.claude/skills/ghost-editor` (below: `$S`). A reel project is any
directory (`$P`); `build.mjs` copies what it needs into `$P/assets` so the
project renders on its own.

## Cost: one fresh helper per reel, the right model per step
Measured on a batch of 21 reels: looking at frames was ~5 % of the Claude usage. The cost is context re-read on every
turn (one helper that built 3 reels in a row re-read 212 M cached tokens over 464 turns) and new generator code written
per reel (two helpers per style each wrote their own lib). Numbers: docs/PLAYBOOK.md "Cost".
- **One reel = one FRESH helper** (Agent tool). Never one helper for several reels or a wave. The session that talks to
  the user orchestrates: fill `templates/briefs/build-one-reel.txt` (build -> preview -> stop), send them the preview,
  and on their OK fill `templates/briefs/finish-one-reel.txt` for a new helper. Changes after their notes go to a fresh
  helper with the reel's `reel.py` and their words (the generator is the state, not the old transcript); SendMessage the
  old helper only for a one-line fix. Spawn helpers as `reel-helper` when the session lists it
  (`templates/agents/reel-helper.md`, copied to ~/.claude/agents/; shell and file tools only): a general-purpose helper
  starts at ~85 k tokens of tool and skill lists and re-reads them on every call. Long jobs run in one blocking call,
  never a background job polled per turn.
- **Model per step:** Opus (the default) plans and judges: takes, hook, beats, components, `reel.py`, snapshots, the
  user's notes. Sonnet (Agent tool `model: "sonnet"`) runs fixed recipes: preview / final renders, `finals.py` qa /
  deliver, `components.py record`, file moves and, only when the user asks, commits. It stops on a hard QA fail and reports; the fix goes back to
  Opus. Many frames are Gemini Flash's job (broll_vision / broll_qa), not Claude's.
- **Little code per reel:** a named style's reel is a short generator on its recipe's builder (`clean-os/cleanos.py` +
  `kit.py`, `result-podcast/faceresult.py`, `whiteboard/board.py`, `seoul-list/seoul.py`); read `<builder> --api`, not
  old generators, and never write a per-batch lib. A part two reels needed goes into the builder's kit.
- **Small context:** grep / `sed -n`, not cat; one overview sheet per look (`snap.py beats` -> overview.jpg), not single
  frames; never re-read what you just wrote. Measure a reel with `scripts/reel_usage.py <helper transcripts>`.

## Pipeline

```
prep.sh        -> $P/assets/talk.mp4        1080x1920 30 fps, voice at -16 LUFS
transcribe.py  -> $P/build/words.whisper.json + take table (all takes)
face_track.py  -> $P/build/face.json          (captions and cards never cover the face)
choose takes   -> $P/reel.json takes        (references/take-selection.md)
  a scripted recording with many takes: rawcut_prep.sh -> vad_pauses.py -> islands_tx.py -> facescan.py --pts -> takes.py -> plan_cut.py -> subcheck.py
  -> assemble.py --plan -> voice_smooth.py --plan -> qa_cut.py: the clean raw cut every style builds on (take-selection.md)
plan beats     -> $P/reel.json beats/zoom   (references/reel-json.md; taste.py prompt first)
film_look.py / transitions.py reel           optional: graded plate, transition windows (after takes are final)
build.mjs      -> $P/index.html             + SFX table + rule and taste warnings
approval_sheet.py -> build/approval.html    lint, a frame at every cut and beat; WAIT for the user's yes
own_footage.py -> the user's own clips for the lines (face-checked: only them); `sheet` -> show the picked frames, WAIT for yes
broll_fetch.py -> $P/broll/: stock originals (Pexels by link, Mixkit search) + manifest.json; when to use which: references/broll.md 3
pictures: wikimedia_fetch.py (archival first) -> google_images.py; EN + RU, >= 1080 px, people-checked (references/broll.md 3)
brand_kit.py pull <tool URL> --dir $P/brand -> a reel about a named tool/app/company: its real logo (light + dark), icon, brand colour, nearest Cyrillic Google font, people-checked product shots; LOOK at brand/sheet.jpg
image_pick.py brief/pull/score/pick/sheet -> per line 6-10 candidates scored 0-5 (says the line at a glance >= 4 or FLAG); the scores sheet goes next to the preview
insert_prep.py -> every B-roll insert: people + line check, cut, SDR, fps conform, graded onto the speaker's plate as shot (never the reverse)
components.py plan/check -> new components per reel for a named style (catalog.json); record after the user's yes
broll_vision.py picks -> build/broll-picks.jpg: every B-roll shot + stock image, its line, the people check; WAIT for the user's yes
finals.py preview -> "<name> (preview).mp4": 720x1280 at ~4.5 Mbit/s for the user's phone (+ a frame-0 still); WAIT for their OK
finals.py render  -> "<name>.mp4": delivery master -> Instagram H.264 (refuses a reel with no current preview)
finals.py qa      -> render_report.py + broll_qa.py per reel, one summary line each; fix and re-render, at most 3 rounds
qa.py             -> SFX-vs-voice on a stem, A/V lengths, contact sheet
finals.py deliver -> optional: -14 LUFS into the user's library of finished videos (CONTENT): NOT POSTED, _moves.tsv,
                     TRACKER; taste.py log-reel; save_style.py if the user loved it
```

### 0. Check the toolchain once per session
`~/.claude/bin/mercy-run bash $S/scripts/doctor.sh`: tools, GEMINI_API_KEY and the media library,
each with its fix. The Gemini key is needed for the B-roll checks (the free tier is enough), and doctor proves it with
one test call: insert_prep.py, broll_vision.py and broll_qa.py's people / match checks ask Gemini, and with people rules
set a shot nobody could check fails the QA. On a fresh machine run `~/.claude/bin/mercy-run python3 $S/scripts/library_restore.py`
first (SFX, memes, music and the animated emoji aren't in git). Say what is missing; don't
improvise around it. Lines marked `opt` are optional tools with their own `scripts/setup_<x>.sh`
(BiRefNet matte, audio QA, film-look LUTs, caption metrics); the core works without them.

### 1. Prep and look

Read `pipeline.md` for this part (2. Transcribe everything; 2b. Track the face; 2c. Noisy outdoor audio?; 3. Choose takes (`references/take-selection.md`); 3b. A single clean take?; 4. Pick a style, plan beats (`references/styles.md`, `references/reel-json.md`); 5. Build; 6. The approval gate (before the slow render); 7. Previews, final render, QA (at most 3 fix rounds); 8. Deliver; 9. Library work; 10. Every correction is taste).

## Rules that came from getting it wrong

- B-roll is the user's world, framed and graded, or nothing (an audit of 29 reels; references/broll.md).
  Reels went wrong in these ways:
  - forced covers on every glance (one reel: 31 windows, speaker on screen 33 %);
  - full-screen stock strangers 15-44 b* colder than the plate;
  - one 0.5 s clip per noun;
  - static graphic scenes;
  - small, low-contrast captions on a light hoodie;
  - panels opening over the speaker's face;
  - stan without screen recordings, and a Seoul list filled with unrelated posed stock models in three light worlds.
  The UI animation was fine; what went on screen, and how often, was not.
- One reel at a time through approval_sheet.py; never batch-render a wave of styles without a sheet per reel (7 styles
  rendered from one template in 7 minutes came out with 0-2 approval files). Custom builds with no reel.json have no
  approval sheet: there the user's OK on the `finals.py preview` copies is the gate, and nothing renders at delivery
  quality before it.

- The speaker's plate must cover the whole reel: a talking-head clip that ends at the voice's length leaves the reel's
  tail (music fade, 0.3-0.5 s) black, which flashes at Instagram's loop point. Give the plate a held
  last frame (`tpad=stop_mode=clone`) and run it to the end; check the last 0.4 s of every render.
- Run `hyperframes render` as a tracked background job, never `nohup ... &` from a tool shell: when the parent shell exits
  the render cancels itself (`render_cancelled_parent_exited`). Masters with animated grain can come out as 10-bit HEVC at
  ~50 Mbit/s: `finals.py render` re-encodes every master to H.264 8-bit (CRF 16, capped at 20 Mbit/s).
- A style is a SYSTEM, not a template. When breaking down a reference, write the invariants (what makes it the style),
  the house look (`house.json`: what stays fixed reel to reel), the content slots (what follows the script), a
  generator per slot, and a catalog of used components (`catalog.json`, read and written by `scripts/components.py`;
  see recipes/clean-os/SYSTEM.md section 5).
  - The default is one fixed house look per style, with small variation per reel.
  - Pasting the previous reel's scenes where the script doesn't call for them still reads as "the same edit".
  - Reusing the house's look is the point.

- Transcribe the whole recording; choose takes from the table, never by scrubbing.
- Cut on word times, never whisper segment times.
- Snap zooms, not crossfades, between takes of the same sentence.
- Voice loudness is fixed in prep, before SFX. Never lift the finished mix.
- SFX level is relative to this voice (build measures it). Never hand-tune `data-volume`.
- A meme sound never sits on top of a word. Give it a pause.
- No meme sound twice in one reel. Meme sounds: 1 to 3 per minute.
- One card in the band and one thing in the reaction slot at a time.
- No em dashes in on-screen text.
- Meme sounds and green-screen clips from the internet are usually other people's media: the user adds them at their
  own risk (fine for many IG and TikTok reactions, not for YouTube Content ID). Say so if the user mentions YouTube.

- Shoot or prefer 4K: one camera gives a wide and a tight shot with no upscaling. No 720p B-roll; on Mixkit only clips offered
  in 2160p carry the free commercial licence. Your own unused frames are often the best B-roll.
- HyperFrames: anything tweened more than once gets `fromTo` with explicit values (a bare `to()` locks a stale start value
  depending on the renderer's seek order). Grow SVG shapes with `attr`, not scale transforms. Every `<video>` needs an id.
  Lint, then snapshot every beat and look at it, before every render.
- Light accent colours (lime, yellow) need dark text on pills and tags: `brand.onAccent`.
- Music ducks under every spoken line (`music.duck`); under a freeze it nearly disappears. The QA SFX stem excludes the bed.
- Calibration (6 top reels): 113 of 119 transitions are hard cuts, median shot ~3 s, audible SFX 0.4-0.9 per 10 s on graphics
  (not on cuts), B-roll 20-35 % of runtime. Default to restraint.
- Hide jump cuts with short dissolves (0.2 s) or a shot-size change, not a zoom on every cut; the user found per-cut zooms annoying
  (at most three comic punch-ins per reel). Before cutting, build an attempt log of the WHOLE raw take with Gemini 2.5 Pro.
- Hide each caption with an explicit `fromTo` placed after its fade-in; a bare `set` inside the fade gets overridden.
- The person matte rebuilds itself when talk.mp4 or the behind beats change (signature in assets/talk-matte.json). On the u2net
  fallback (no matte venv), delete assets/talk-matte.webm after a re-cut or old cut-outs float over the new footage.
- Cutting picture and voice separately (Clean OS, POV montage): snap every segment to the frame grid and cut both at the same
  snapped times; otherwise each piece rounds to whole frames and the voice drifts early (43-54 ms by the end of a 23-piece cut).
  `qa.py --av-only` checks lengths; `tests/test_assemble_sync.py` is the regression test.
- HyperFrames clip times for footage (takes, holds, matte, transition and cutout windows) are frame counts / fps TRUNCATED
  to 6 decimals (`fgrid` in build.mjs), never rounded: the renderer snaps a start only within 0.001 frame and samples a
  video at floor((t - start) x fps), so `0.067` for 2/30 shows the clip a frame late and `0.066667` repeats its first frame.
  An ffmpeg window cut to match (cutout_fx.py) takes `-ss` as the exact frame time to 6 decimals and `-t` half a frame short.
- Per-letter or per-shader motion is a pure function of the timeline time (painters, the hf-seek event), never rAF or a
  chain of tweens. Animated emoji are WebM `<video>`, never APNG `<img>` (APNG animates on the wall clock).
- APIs: ElevenLabs through the direct key in .env (the MCP connector's grant budget runs out); Gemini 2.5 Pro for long video
  (Flash truncates), key checked with one call first; yt-dlp >= 2026.08.19 for YouTube; never pass Instagram cookies.

## Files

Read `files.md` for this part.
