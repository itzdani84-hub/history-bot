# What is new, and how to switch it on

## Step 1: put the new files on GitHub
1. Open your reel-bot repository on GitHub.
2. Press "Add file" then "Upload files". Drag in everything from this folder, including the `music` folder. Press "Commit changes".
3. The `.github` folder is hidden on many computers. So open `.github/workflows/daily.yml` on GitHub, press the pencil, delete all, paste the new `daily.yml`, and commit.
4. This zip has no history files on purpose. Keep the ones you already have, so stories are not repeated.

## Step 2: test before it uploads
Actions tab > daily-history > Run workflow. Tick "Short preview only". Download the result and watch it.

## Step 3: playlists, subtitles and learning (needs a new YouTube permission)
Videos and Shorts upload fine without this step.
1. In Google Cloud Console (same project as before) enable "YouTube Data API v3", "YouTube Analytics API" and "YouTube Reporting API".
2. You need an OAuth client of type "Desktop app". Download its JSON file.
3. On your computer: `pip install google-auth-oauthlib` then `python get_token.py client_secret.json`.
4. Sign in and pick the English channel. Put the token in the GitHub secret `YT_REFRESH_TOKEN_EN`.
5. Run it again, pick the Hindi channel, and put that token in `YT_REFRESH_TOKEN_HI`.
6. If you made a new OAuth client, also update `YT_CLIENT_ID` and `YT_CLIENT_SECRET`, and make both tokens with that same client.

## Step 4: after each upload
In YouTube Studio, open each Short and set "Related video" to the long video. YouTube does not let the bot do this.

## Settings (GitHub > Settings > Secrets and variables > Actions > Variables)
- `VIDEO_WORDS`: 2100 is about 15 minutes (default). 1400 is about 10 minutes.
- `CAPTIONS`: set to `on` to bring back the big word-by-word captions on long videos.

- `CLIPS_AI`: set to `off` to stop the two moving AI clips at the start of each video.

## Make a legend on purpose
Run workflow and type `legend` in the "story" box.
On normal days a legend is used only when no good true story is found, which should be rare.

## Things to watch
- Your YouTube channels must be phone verified (youtube.com/verify) to upload videos longer than 15 minutes.
- 15 minute videos take much longer to make. A private GitHub repository has 2,000 free minutes a month, and this can use more. Public repositories do not have that limit.
- Pictures are now bigger and there are more of them, so Modal will cost more. Check your Modal bill in the first week.
- Longer videos need more Gemini voice requests. If the free limit runs out, the Hindi video is not made that day.
