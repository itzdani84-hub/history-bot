"""Run once on your own computer to give the bot the wider YouTube permission.

    pip install google-auth-oauthlib
    python get_token.py client_secret.json
"""
import sys
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]
creds = InstalledAppFlow.from_client_secrets_file(sys.argv[1], SCOPES).run_local_server(port=0, prompt="consent")
print("\nNew refresh token (put it in your GitHub secret, never share it):\n")
print(creds.refresh_token)
