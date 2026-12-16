"""Run ONCE on your own computer to get the YouTube refresh token for GitHub secrets.
1) Google Cloud Console -> new project -> enable 'YouTube Data API v3'
2) OAuth consent screen (External, add yourself as test user, then 'Publish app' so the token doesn't expire in 7 days)
3) Credentials -> OAuth client ID -> Desktop app -> download JSON as client_secret.json next to this file
4) python get_refresh_token.py  -> log in with the channel's Google account -> copy the 3 values into repo secrets
"""
import json
from google_auth_oauthlib.flow import InstalledAppFlow

flow = InstalledAppFlow.from_client_secrets_file("client_secret.json",
                                                 ["https://www.googleapis.com/auth/youtube.upload"])
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
info = json.load(open("client_secret.json"))
info = info.get("installed") or info.get("web")
print("\nAdd these GitHub repo secrets:")
print("YT_CLIENT_ID     =", info["client_id"])
print("YT_CLIENT_SECRET =", info["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
