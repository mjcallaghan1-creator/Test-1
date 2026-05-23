# Dean's Swing Coach

A baseball swing analyzer that uses Claude's vision to coach Dean's swing against Alex Bregman's mechanics as the reference model.

## How it works

1. Dean uploads a swing video or a few photos.
2. For video, the app extracts 8 frames client-side (no server-side ffmpeg needed) covering setup → load → stride → foot plant → launch → contact → extension → finish.
3. Frames are sent to Claude Opus 4.7, which compares against a detailed Bregman swing reference and returns structured coaching feedback, streamed back to the UI.

## Setup

```sh
npm install
cp .env.example .env.local   # then paste your ANTHROPIC_API_KEY
npm run dev
```

Open http://localhost:3000.

## Tips for good video

- **Side angle.** Camera perpendicular to Dean's stance, roughly hip height.
- **Full body in frame** from feet to bat tip.
- **Slow-mo is great** — 120fps or 240fps if your phone supports it.
- 5–10 seconds is plenty; the app samples 8 frames across the clip.

## Architecture

- `app/page.tsx` — client UI, video frame extraction via HTMLVideoElement + canvas
- `app/api/analyze/route.ts` — Anthropic SDK call, streams text deltas back
- `lib/bregman.ts` — the swing reference + coaching system prompt (cached for cost savings on repeat calls)

Stack: Next.js 15 (App Router), React 19, Claude Opus 4.7 with adaptive thinking and prompt caching.
