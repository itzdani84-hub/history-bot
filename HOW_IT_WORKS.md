# How the bot works (2 runs a day: Hinglish 6 PM PKT, English 12 AM PKT)

1. Breaking news first: scans Google News (last 5 days) for plane/train crashes, ships, earthquakes, collapses, fires,
   floods, volcanoes, rescues. Covered only if: a Wikipedia article exists, 2+ outlets, 30,000+ recent Wikipedia views.
2. Otherwise history: 36 ideas -> ranked by real Wikipedia views (90 days) -> top 8 checked on YouTube -> score
   = 40% Wikipedia demand + 60% YouTube views. The ranking is printed in the run log. No repeats.
3. Script -> SEO (autocomplete + competitor titles/tags) -> images -> thumbnail -> voice -> Whisper caption timing -> render -> upload.

## Setup
- Phone-verify BOTH channels: https://www.youtube.com/verify (needed for custom thumbnails)
- Secret YT_API_KEY: Google Cloud Console -> enable YouTube Data API v3 -> Create API key
- For the best thumbnails: enable billing on the Gemini API key (about $0.05 per candidate, 3 per video)

## Test first
Actions -> daily-history -> Run workflow -> preview = true. Check thumb.jpg and reel.mp4 in the run's artifact.
Force a topic with the "topic" box (exact Wikipedia title).
