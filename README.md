# AuraShorts auto-pipeline

Makes and uploads "Ranking Funniest/Best X Fails/Moments" Shorts, 3 per day, via GitHub Actions.

**Pipeline:** topic (Gemini) -> find clips (yt-dlp search, Pexels fallback) -> auto-trim each clip to its peak moment
(motion + loudness) -> Gemini "director" looks at one frame per clip and writes the label, emoji, funny-score, description, tags
-> rank by score, reveal order shuffled with #1 always last -> render 1080x1920 (title bar, filling ranking list, label pop,
punch-zoom, synthesised whoosh/pop/impact/riser/ding, loudnorm -12 LUFS) -> YouTube upload. No watermark.

## Setup (once)
1. Push this folder to a GitHub repo.
2. **Gemini key** (free): https://aistudio.google.com/apikey -> secret `GEMINI_API_KEY`.
3. **YouTube OAuth**: follow the header of `get_refresh_token.py`, run it locally, add secrets
   `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`. Publish the OAuth app (else the token dies after 7 days).
4. Optional clip-source secrets (all free; each one you add becomes an extra fallback if YouTube fails):
   `GIPHY_API_KEY` (developers.giphy.com - lots of fail/reaction loops), `PIXABAY_API_KEY` (pixabay.com/api/docs),
   `PEXELS_API_KEY` (pexels.com/api), `COVERR_API_KEY` (coverr.co/developers), and `YT_COOKIES` (see below).
   Internet Archive needs no key. Order is set by env `SOURCE_ORDER` (default `youtube,giphy,pixabay,pexels,coverr,archive`);
   providers without a key are skipped, one failing never stops the run, and clips are topped up provider by provider.
5. Repo Settings -> Actions -> allow workflows read/write (the job commits `state/history.json` so topics/clips never repeat).
6. Actions tab -> "AuraShorts - make & upload" -> Run workflow with **no_upload = true** first and download the `rendered-short` artifact.

## Clip length and relevance
Sources up to `MAX_CLIP_SECONDS` (12) are used whole. Longer ones are trimmed to about `CLIP_SECONDS` (9), at least
`MIN_CLIP_SECONDS` (6). With a Gemini key, each candidate is watched first: off-topic ones are dropped and the full
moment is picked. Fewer than `MIN_CLIPS` (4) usable clips means no video and no upload.
The Internet Archive is the last fallback. Its matches are often unrelated, so its clips are only used when Gemini
has watched them.
If fewer than `MIN_CLIPS` match the topic, the closest and funniest complete clips fill the gap (searching general
funny clips if needed) and the video is titled "Ranking Funniest Random Moments".

## If YouTube says "confirm you're not a bot"
The block is mainly on the IP address of GitHub's servers. The workflow runs a PO token provider, which may help but
cannot guarantee it. The stronger options are a self-hosted runner on your own Linux/WSL machine (repo variable
`RUNNER=self-hosted`, needs ffmpeg, Node, Docker and fonts-noto-color-emoji) or a residential proxy (`YTDLP_PROXY` secret).

## Run locally
    pip install -r requirements.txt   # + ffmpeg and a Noto Color Emoji font on the system
    export GEMINI_API_KEY=...
    python -m aurashorts.main --no-upload
    python -m aurashorts.main --no-upload --local-clips ./my_clips --topic "Funniest|Tattoo|Fails|tattoo fails funny"

## Things to know
* **Stock sites (Pixabay/Pexels/Coverr) are mostly calm footage, not fails.** They keep the pipeline alive but a "Funniest Tattoo Fails"
  video built only from stock will look off. Giphy is the best non-YouTube fit for fail/reaction content. Best quality: fix YouTube with cookies.
* **YouTube blocks datacenter IPs.** yt-dlp on GitHub runners often gets "confirm you're not a bot". Fix: export cookies from a
  throwaway Google account's browser (cookies.txt extension) into the `YT_COOKIES` secret. If still blocked, the run aborts
  *without* uploading (never posts a half-empty video).
* **API quota:** an upload costs 1,600 of the 10,000 daily units -> 3/day is fine. New/unaudited API projects may force uploads to
  *private* until audited (set `YT_PRIVACY=private` env to test deliberately).
* **Sounds** are synthesised in `aurashorts/sfx.py` (no licences). Edit there to change whoosh/impact character.
* **Look** lives in `config.py` (sizes, colours) and `render.py` (`PALETTES` = occasional colour twists, `LX/STEP` list layout).
* Cron times in the workflow are UTC and can drift 5-30 min.
