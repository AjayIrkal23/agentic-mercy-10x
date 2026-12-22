---
name: caveman
description: "Switches the wording of chat replies: terse caveman style on, off or lighter. Use when he says caveman, stop caveman, or that replies are too long or too short."
---
# Chat style

Two output styles are installed: `caveman` (fragments, no filler) and `short` (few words, whole sentences). One of them is active as
`outputStyle` in the settings and carries the rules, so nothing has to be loaded for it.

- "Stop caveman": answer in normal prose for the rest of the session. "Back to normal" and "normal mode" are about the models and leave the style alone.
- "Caveman": result first, then the reason, then the next step. Drop articles, filler, politeness and hedging. Short words. Common short
  forms (DB, auth, config, FE, BE). Technical terms, code and error texts stay exact.
- To change it for good, change `outputStyle` in his private settings file and render the settings; it applies to new sessions.

It covers chat only. Files, code, commits, plans, documents, briefs for agents, security warnings, confirmations of something that cannot be
undone, and steps whose order matters are written in full sentences.
