#!/usr/bin/env python3
"""
Phase 2 Opt-In YouTube Shorts Auto-Publisher (YouTube Data API v3)
Disabled by default during Phase 1 manual posting.
To enable later: add YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, and YOUTUBE_REFRESH_TOKEN
to GitHub Actions Secrets and set repository variable ENABLE_YOUTUBE_AUTOPOST=true.
"""
import json
import os
import sys
from pathlib import Path
import requests


def upload_latest_short(dist_dir: Path, manifest_file: Path):
    cid = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    csec = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    privacy = os.environ.get("YOUTUBE_PRIVACY_STATUS", "unlisted").strip()  # start safely as unlisted or public
    if not (cid and csec and rtok):
        print("YouTube OAuth secrets not set; skipping Phase 2 auto-upload.")
        return

    mp4s = sorted(dist_dir.glob("*.mp4"))
    if not mp4s or not manifest_file.exists():
        return
    mp4_path = mp4s[0]
    meta = json.loads(manifest_file.read_text(encoding="utf-8"))[0]

    # Exchange refresh token for access token
    tok_res = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": cid,
        "client_secret": csec,
        "refresh_token": rtok,
        "grant_type": "refresh_token",
    }, timeout=20)
    tok_res.raise_for_status()
    access_token = tok_res.json()["access_token"]

    # Initiate resumable YouTube video upload
    body = {
        "snippet": {
            "title": meta["youtube_title"][:100],
            "description": meta["youtube_description"],
            "categoryId": "27",  # Education
            "tags": ["Quran", "QuranTranslation", "Shorts", "DivineGuidance"],
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
    init_res = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(mp4_path.stat().st_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        data=json.dumps(body),
        timeout=30,
    )
    init_res.raise_for_status()
    upload_url = init_res.headers["Location"]

    with open(mp4_path, "rb") as vf:
        up_res = requests.put(
            upload_url,
            headers={"Authorization": f"Bearer {access_token}", "Content-Type": "video/mp4"},
            data=vf,
            timeout=180,
        )
        up_res.raise_for_status()
    vid_id = up_res.json().get("id")
    print(f"Uploaded to YouTube Shorts ({privacy}): https://youtube.com/shorts/{vid_id}")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    upload_latest_short(root / "dist", root / "docs/queue.json")
