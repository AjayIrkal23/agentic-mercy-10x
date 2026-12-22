## Files

- `scripts/prep.sh` transcode + voice loudnorm
- `scripts/transcribe.py` whisper (PATH, or `--backend mlx` on Apple silicon) → words json + take table; decodes without
  conditioning on earlier text, so retakes stay separate
- `scripts/build.mjs` reel.json → HyperFrames index.html, SFX mixing and rules
- `scripts/qa.py` render QA with SFX stem level check, A/V lengths (`--av-only`), matte, transitions, shader flicker
- `scripts/broll_qa.py` B-roll and motion QA (budgets, grade, graphics motion, captions via `ocr_text.js` / macOS Vision,
  faces covered, stock inside a frame, own footage only the speaker, no posed stock models, people rules and line match
  (`broll_vision.py`, Gemini), the speaker's face as shot, 1080p sources, one world and shot pace for B-roll-led styles, freezes,
  HDR, keyframes); `scripts/broll_vision.py` the people / line check and the pick sheet;
  `scripts/own_footage.py` the user's own footage (index + Gemini tags, face check, confirmation sheet; library/me/ stays local);
  `people-rules.json` the configurable B-roll people rules (empty by default; `people-rules.example.json`);
  `recipes/<style>/house.json` the fixed house look per style (`scripts/house_look.py` measures; never applied to the face); `scripts/insert_prep.py` + `scripts/grade_lib.py` insert cut + SDR + fps +
  grade conform; `scripts/cover_windows.py` / `plan_cut.py` keep-or-cover verdict per off-lens window; `references/broll.md`
- `scripts/sfx_fetch.py` build/refresh the SFX kit (Mixkit), normalized, manifest
- `scripts/meme_add.py` add a meme clip/still (key, crop, alpha WebM, preview)
- `scripts/meme_find.py` shortlist memes and meme sounds for a line
- `scripts/trends.py` trending meme names not yet in the library
- `scripts/audition.py` HTML soundboard + meme wall
- `scripts/doctor.sh` checks tools, key and library, with fixes
- `scripts/reference_study.py` reverse-engineer a reference edit (sheet, frames, Gemini edit log)
- `references/reference-study-prompt.md` the edit-log prompt (improve it here)
- `examples/` real reel.json files from shipped reels (English): one per preset in `examples/gallery/`, two motion edits
- `README.md` install, agent setup (Claude Code / Codex / any agent), quick start
- `scripts/lib/motion.mjs` scenes (card, stats, fly3d, image, sentence), scene transitions, editorial captions, music bed
- `scripts/autocut.py` pause-trimmed takes for a single clean take
- `scripts/broll_gen.py` AI still B-roll with Gemini (9:16), needs GEMINI_API_KEY
- `scripts/tts_elevenlabs.py` narrator voiceover with word timings (ElevenLabs, takes by seed)
- `scripts/denoise.sh` DeepFilterNet3 speech denoise, capped at 20 dB (sets up its own py3.11 venv)
- `recipes/<name>/` named styles beyond the presets (README + SYSTEM.md + scripts; an English worked example in a
  recipe's `example/` where it has one; Face RESULT's is `recipes/result-podcast/example-face/`; the lemo-opuscar ports
  carry their MIT licence and CREDITS.txt)
- `docs/PLAYBOOK.md` every style, toolkit and rule in one place (the shareable inventory)
- `library/music/` licensed music beds + manifest
- `library/sfx/` kit + manifest.json; `library/memes/<id>/` clips + meta.json
- `templates/fonts/` Geist, Inter, Inter Tight, Playfair Display, Montserrat, Oswald, Unbounded, JetBrains Mono, Caveat (OFL, latin + cyrillic woff2)
- `scripts/lib/facereel.py` the shared base of the custom talking-head builders (Face RESULT `recipes/result-podcast/faceresult.py`,
  Whiteboard `recipes/whiteboard/board.py`, Clean OS `recipes/clean-os/cleanos.py` + its parts `kit.py`; `--api` prints each one's calls): plate as shot + held tail, word refs, GSAP timeline, SFX by role, ducked bed,
  face zones and the face guard, the talking-head budgets, build/{beats,plan,sfx_events}.json
- `references/reel-json.md` the spec and beat types
- `references/take-selection.md` choosing takes (adapted from mariagorskikh/talking-head-reel, MIT)
- `references/sound-and-memes.md` mixing, sources, licences, dead ends
- `scripts/lib/caption-templates.mjs` (+ `metrics.json`, `ai-tag.mjs`) six caption templates; `scripts/font_metrics.py` regenerates the metrics
- `scripts/lib/stan.mjs` stan style blocks (panel, hook, diagram, step, cta, aside) and the chest captions
- `scripts/lib/kinetic.mjs` textfx blocks; `scripts/lib/shader-layer.mjs` + `templates/vendor/hf-paper.js` shader looks; `scripts/lib/emoji-pop.mjs` + `scripts/emoji_fetch.py` Fluent emoji
- `scripts/transitions.py`, `scripts/film_look.py`, `scripts/gen_luts.py` transitions and film stocks (LUTs in library/luts)
- `scripts/matte.py` BiRefNet person matte; `scripts/vad_pauses.py`, `scripts/voice_enhance.py` audio QA
- `scripts/cutout_fx.py` BiRefNet effects (cutout beats, look.cutout, covers, model demos on stills); `references/cutout-fx.md`;
  `tests/test_cutout_fx.py` (fake model, no GPU: every effect, the frame grid, release); `tests/test_decode_levels.py`
  (RGB decode matches the BT.709 spec, a decode -> Writer round trip keeps the levels)
- `scripts/approval_sheet.py`, `scripts/render_report.py`, `scripts/taste.py` (+ `lib/taste.mjs`, `taste.json`), `scripts/save_style.py` workflow
- `scripts/finals.py` previews -> final render -> QA -> delivery into the user's library of finished videos, per reel or a batch
- `scripts/allframes_qa.py RENDER.mp4 --fps 24 --rules people` one Gemini Flash call on every frame of a finished reel (~7 cents):
  the people rules anywhere on screen, not only in declared B-roll layers (a warning, never a pass: recall ~8/10, times ~1 s)
- `templates/briefs/build-one-reel.txt` / `finish-one-reel.txt` the two hand-offs of one reel (Opus builds to the preview,
  Sonnet finishes after the user's OK); `scripts/reel_usage.py` sums a reel's helper transcripts (turns, tools, tokens, images)
- `scripts/broll_fetch.py` stock B-roll originals (Pexels by link, Mixkit search) + manifest.json
- `scripts/wikimedia_fetch.py` Wikimedia Commons pictures (search, categories, licence + author in the manifest); `scripts/google_images.py` Google Images via Apify; `scripts/image_sources.py` the shared order, EN+RU queries and size rule; `scripts/image_pick.py` brief -> candidates -> vision scores -> pick or flag -> contact sheet
- `scripts/HF_VERSION` the one HyperFrames version; `scripts/hf.sh` / `scripts/hf_version.py` call it pinned
- `scripts/toolchain.py` this machine's toolchain fingerprint vs another machine's (doctor.sh runs it); `scripts/venvs/*.txt` exact venvs
- Raw cut of a scripted multi-take recording (references/take-selection.md): `scripts/rawcut_prep.sh` voice wavs + frame-exact proxy,
  `scripts/islands_tx.py` per-island transcripts,
  `scripts/takes.py` every attempt per script sentence, `scripts/facescan.py` (`--pts`: true frame times) head and eyes per
  frame, `scripts/plan_cut.py` frame-exact pieces + keep/cover, `scripts/subcheck.py` hidden restarts,
  `recipes/clean-os/assemble.py --plan [--alt]` plates, `scripts/voice_smooth.py --plan` voice, `scripts/qa_cut.py` raw-cut
  QA, `scripts/gem_audit.py` Gemini attempt log / audit / gaze, `scripts/eyestrip.py` eye close-ups to check a flag
- `scripts/setup_{captions,looks,matte,audioqa}.sh` the optional venvs; `docs/THIRD_PARTY/` sources and licences per pack
