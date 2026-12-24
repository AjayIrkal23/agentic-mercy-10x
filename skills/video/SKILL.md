---
name: video
description: "Make a finished video or film from parts: which tool renders titles and motion graphics, which cuts, which makes footage, sound and captions, and in what order. Use when the user wants a film, explainer, launch video, montage or reel put together, or names HyperFrames, Remotion or OpenMontage."
---

# Putting a video together

The project's own `CLAUDE.md` decides frame size, logo, caption limits, loudness and delivery. Read it first.

| Job | Tool |
|---|---|
| Footage and stills | OpenArt for film takes where the project says so, otherwise `higgsfield-generate` |
| Titles, charts, animated text, whole scenes from HTML | HyperFrames, below |
| Probe, cut, join, sound level, captions, delivery check | `ffmpeg-skill` |
| A person talking to the camera: best takes, pauses, captions on the word | `ghost-editor` |
| Narrated video from a topic, made entirely by the service | `higgsfield-faceless-video` |
| A long production with many stages | OpenMontage, below |

Work in this order: script and shot list, one approved still or take per scene, rough cut with the real voice, then picture, sound and
captions, then the delivery check. Look at frames from every scene before you call it done, and listen to the sound level at each cut.

Footage costs credits. Say the expected cost before a batch, make one take per shot first, and keep a list of what was generated so that
nothing is paid for twice. Keys are never asked for in chat; without a key, a provider is not available.

## HyperFrames (HTML to MP4)

```bash
export HYPERFRAMES_NO_TELEMETRY=1 HYPERFRAMES_NO_UPDATE_CHECK=1
~/.claude/bin/mercy-run npx -y hyperframes@0.10.46 init my-film --skip-skills --non-interactive </dev/null
~/.claude/bin/mercy-run npx -y hyperframes@0.10.46 check --json      # lint, runtime, layout, contrast
~/.claude/bin/mercy-run npx -y hyperframes@0.10.46 render --output out.mp4
```

- Node 22.19 or newer, FFmpeg and Chrome. The machine's own `node` and `ffmpeg` may be older; `~/.claude/bin/mercy-run` puts the
  package's first on the PATH. The version is exact because there are several releases a day; a 10-second sample at 1920 x 1080 took
  about 50 seconds here (December 2026).
- Animations are GSAP timelines the renderer can seek, registered on `window.__timelines`; anything that only plays by itself stays
  still. `~/.claude/bin/mercy-run npx hyperframes@0.10.46 docs` explains it, `catalog` lists about 450 ready blocks.
- `preview`, `play` and `present` start a server; `share` and `publish` upload the film. `usage` reads the user's Claude login. None of these
  is needed. `check` keeps a hidden Chrome for five minutes and then ends it.
- The `CLAUDE.md` that `init` writes asks for HeyGen's own skills; they are not installed, and this page replaces them.

Remotion does the same with React, but is free only for companies of up to three people. Use it when a project already has it.

## OpenMontage

A large pipeline system (AGPL-3.0, about 1.4 GB) outside this package. It is installed the first time a task needs it, which takes a few
minutes and needs git, make and npm (on Windows: WSL):

```bash
python3 ~/.claude/scripts/openmontage_engine.py          # install or repair; --check, --path
```

Read `AGENT_GUIDE.md` in the checkout, use its `.venv/bin/python`, work in `projects/<id>/` and copy the result to the user's project. What
differs here: no Backlot, studio or other server; no stock footage; footage from the table above; no change to tracked files; and none of
its source goes into another repository, because of the licence.
