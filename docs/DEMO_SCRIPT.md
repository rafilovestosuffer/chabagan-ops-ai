# DEMO SCRIPT — written FIRST (by `/hack-plan`, about 12:40), rehearsed LAST

> Demo-driven development: we build only what this script needs, in the order it needs it.
> Final round = 3:00 presentation + live demo, then 2:00 judge Q&A. Stop at 3:00 sharp. Do not end with "any questions?" — end with the close line and stop.

## The 3:00 final (one speaker presents, one drives the laptop)
| Time | Who | Say / show |
|---|---|---|
| 0:00–0:15 | BIZ | **What it is + who it is for, in one sentence**, joined to one hard local fact. "X is a ___ for ___. In Sylhet, ___ (source)." |
| 0:15–0:35 | BIZ | The painful moment today (one user, one story, ≤2 sentences). |
| 0:35–2:25 | driver + narrator | **Live hero flow**, start already logged in on seeded data. Steps 1→5. Pause on the AI moment and the visual wow. Say what the AI is doing in plain words. |
| 2:25–2:50 | AI lead | How it works in one line + one honest number (accuracy / latency / cost) + one named limitation and how we handle it. |
| 2:50–3:00 | BIZ | Close: impact for the hero user + what we'd do next. Stop. |

## Hero flow click-path (the exact clicks; nothing else is shown)
1.
2.
3.
4.
5.

## Never show
Login/signup screens · terminal or code editor · lorem ipsum · loading spinners longer than 3 s without progress · architecture slides during the demo · "it never breaks".

## Fail-safe rules
- Wi-Fi: phone hotspot already paired; AI demo path has a cache (`cached: true` badge visible, say so if asked).
- Something breaks: retry once, then switch to the backup video and narrate it live. Never debug in front of judges.
- Demo laptop: charged, notifications off, browser zoom 110–125 %, tabs pre-opened, seed reset script run 5 min before.

## Checkpoint walkthroughs (table-side, assume ~3–4 min per team)
| Checkpoint | Show in this order (≤60 s talk, rest demo + questions) |
|---|---|
| CP1 16:00 — understanding, plan, initial dev | requirements checklist (R1..Rn) → hero user + one-sentence solution → architecture sketch → board with owners and CP targets → the vertical slice clicking through (mock data is fine, say so) |
| CP2 22:00 — core functionality, technical progress | hero flow on real data end to end → the AI moment live → what changed since CP1 (board + commit graph) → plan for the night |
| CP3 08:00 — completion, integration, testing | full hero flow → edge/error handling → the bonus feature → test evidence (tests run, offline mode) → repo + README |
