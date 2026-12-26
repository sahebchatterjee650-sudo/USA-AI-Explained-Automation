# USA AI Explained — Project Plan

## Channel
- Name: USA AI Explained
- Audience: United States
- Language: American English
- Topics:
  1. AI & Technology Explained
  2. Mystery & Untold Stories
- Start with one channel and separate YouTube playlists.

## Publishing targets
- Shorts: target 4 per day (2 AI/technology and 2 mystery), 30–60 seconds, vertical 9:16.
- Long videos: target 3 per week, 8–12 minutes, 1080p landscape 16:9.
- Long-form draft cadence: Monday (AI), Wednesday (Mystery), Friday (AI).

These are goals, not guaranteed output. Free-tier quotas, generation quality, source reliability, rights, and YouTube limits may reduce output. The pipeline must skip a video rather than publish weak, unverified, or uncleared material.

## Architecture
- GitHub Actions: scheduler/controller only; keep runs short to conserve free minutes.
- Cloud AI services: research assistance, outline and script generation, subject to API availability, pricing, quotas, and terms.
- Optional Colab/Hugging Face experiments: GPU availability is not guaranteed.
- Voice: evaluate permitted TTS options and their current terms.
- Visuals: rights-cleared Pexels/Pixabay footage or generated assets where available.
- FFmpeg: assemble video, audio, captions, and output formats.
- YouTube Data API: private test uploads first; public publishing only after approval.

## Mandatory quality and safety gates
1. Verify factual claims against reliable sources; include source URLs in production metadata.
2. Reject uncertain, unsupported, misleading, or outdated claims.
3. Check usage rights and attribution requirements for every visual/audio asset.
4. Avoid copyrighted clips, unlicensed music, and reused-content shortcuts.
5. Prevent duplicate topics, scripts, and uploads.
6. Validate narration, captions, audio levels, aspect ratio, duration, and render integrity.
7. Upload privately during testing; require manual approval before public release.
8. Never store API keys, OAuth tokens, or client secrets in the repository. Use GitHub Actions Secrets.

## Cost policy
Target budget: ₹0/month. Use free tiers only unless the owner explicitly approves a paid service. Never assume free GPU, unlimited API calls, or unlimited cloud storage. Add quota checks and safe fallbacks.

## Build phases
1. Repository scaffold and secure configuration.
2. Research and script pipeline with source tracking.
3. Rights-cleared visuals, narration, captions, and FFmpeg rendering.
4. Private YouTube test upload.
5. Quality review, scheduling, and controlled rollout.
