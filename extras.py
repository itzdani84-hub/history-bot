"""Playlists and subtitles. They need the wider YouTube permission (see SETUP_NEW.md); without it they are skipped."""
import json, time
from pathlib import Path


def _stamp(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def srt(scenes, path):
    blocks, n = [], 0
    for s in scenes:
        words = (s.get("caption") or s["say"]).split()
        wt = s.get("wt") if len(s.get("wt") or []) == len(words) else [(s["end"] - s["start"]) * k / max(len(words), 1) for k in range(len(words))]
        for i in range(0, len(words), 9):
            a = s["start"] + wt[i]; b = s["start"] + wt[i + 9] if i + 9 < len(words) else s["end"]
            n += 1; blocks.append(f"{n}\n{_stamp(a)} --> {_stamp(max(b, a + 0.5))}\n{' '.join(words[i:i + 9])}\n")
    Path(path).write_text("\n".join(blocks), encoding="utf-8")
    return path


def add_captions(yt, vid, scenes, channel, path="out/subs.srt"):
    try:
        from googleapiclient.http import MediaFileUpload
        srt(scenes, path)
        yt.captions().insert(part="snippet", body={"snippet": {"videoId": vid, "language": "hi-Latn" if channel == "hi" else "en", "name": ""}},
                             media_body=MediaFileUpload(str(path), mimetype="application/octet-stream")).execute()
        print("subtitles uploaded"); return True
    except Exception as e:
        print("subtitles skipped:", str(e)[:200]); return False


def add_to_playlist(yt, vid, name, tries=5):
    """YouTube can refuse for a moment, above all when the playlist was made seconds ago, so this tries for about two minutes.
    Before every try it looks whether the video is already in the playlist, so it is never added twice."""
    if not name: return False
    found = None
    for n in range(tries):
        try:
            page = None
            while not found:
                r = yt.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=page).execute()
                found = next((p["id"] for p in r.get("items", []) if p["snippet"]["title"].strip().lower() == name.strip().lower()), None)
                page = r.get("nextPageToken")
                if not page: break
            if not found:
                found = yt.playlists().insert(part="snippet,status", body={"snippet": {"title": name}, "status": {"privacyStatus": "public"}}).execute()["id"]
                print("made a new playlist:", name); time.sleep(10)
            try: there = yt.playlistItems().list(part="id", playlistId=found, videoId=vid).execute().get("items")
            except Exception: there = None                    # a brand new playlist may not be readable yet
            if there: print("in playlist:", name); return True
            yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": found, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
            print("added to playlist:", name); return True
        except Exception as e:
            print(f"playlist try {n + 1} failed:", str(e)[:200])
            if n < tries - 1: time.sleep(10 * (n + 1))
    return False
