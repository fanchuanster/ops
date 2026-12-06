import logging
import os
from collections.abc import Iterator
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from listing import merged_snippet, merged_status, new_video_body, split_changes

logger = logging.getLogger("ytb.youtube")

SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]
SECRETS_DIR = Path(os.environ.get("YTB_SECRETS_DIR", Path(__file__).parent / ".secrets"))
CLIENT_SECRET = SECRETS_DIR / "client_secret.json"
UPLOAD_CHUNK = 8 * 1024 * 1024
PAGE_SIZE = 50
VIDEO_PARTS = "snippet,status,statistics,contentDetails"


class NotAuthorized(RuntimeError):
    pass


def token_path(profile: str) -> Path:
    return SECRETS_DIR / f"token_{profile}.json"


def authorize(profile: str) -> Credentials:
    if not CLIENT_SECRET.exists():
        raise NotAuthorized(f"no OAuth client at {CLIENT_SECRET}; see others/ytb/README.md, Setup")
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
    credentials = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    token_path(profile).write_text(credentials.to_json())
    token_path(profile).chmod(0o600)
    return credentials


def stored_credentials(profile: str) -> Credentials:
    path = token_path(profile)
    if not path.exists():
        raise NotAuthorized(f"profile {profile} is not signed in; run: ytb.py --profile {profile} auth")
    credentials = Credentials.from_authorized_user_file(str(path), SCOPES)
    if credentials.valid:
        return credentials
    if not credentials.refresh_token:
        raise NotAuthorized(f"profile {profile} has no refresh token; run auth again")
    credentials.refresh(Request())
    path.write_text(credentials.to_json())
    return credentials


class YouTube:
    def __init__(self, credentials: Credentials):
        self.api = build("youtube", "v3", credentials=credentials, cache_discovery=False)

    def channel(self) -> dict:
        items = self.api.channels().list(part="snippet,statistics,contentDetails,status", mine=True).execute()["items"]
        if not items:
            raise NotAuthorized("the signed-in account has no YouTube channel")
        return items[0]

    def uploads_playlist(self) -> str:
        return self.channel()["contentDetails"]["relatedPlaylists"]["uploads"]

    def playlist_video_ids(self, playlist_id: str, limit: int | None) -> Iterator[str]:
        request = self.api.playlistItems().list(part="contentDetails", playlistId=playlist_id, maxResults=PAGE_SIZE)
        count = 0
        while request is not None:
            response = request.execute()
            for item in response["items"]:
                if limit is not None and count >= limit:
                    return
                count += 1
                yield item["contentDetails"]["videoId"]
            request = self.api.playlistItems().list_next(request, response)

    def videos(self, video_ids: list[str]) -> list[dict]:
        found: dict[str, dict] = {}
        for start in range(0, len(video_ids), PAGE_SIZE):
            batch = video_ids[start:start + PAGE_SIZE]
            for item in self.api.videos().list(part=VIDEO_PARTS, id=",".join(batch)).execute()["items"]:
                found[item["id"]] = item
        return [found[video_id] for video_id in video_ids if video_id in found]

    def video(self, video_id: str) -> dict:
        videos = self.videos([video_id])
        if not videos:
            raise LookupError(f"no video {video_id} visible to this account")
        return videos[0]

    def my_videos(self, limit: int | None) -> list[dict]:
        return self.videos(list(self.playlist_video_ids(self.uploads_playlist(), limit)))

    def upload(self, path: Path, snippet: dict, status: dict, notify_subscribers: bool) -> str:
        body = new_video_body(snippet, status)
        media = MediaFileUpload(str(path), chunksize=UPLOAD_CHUNK, resumable=True)
        request = self.api.videos().insert(part="snippet,status", body=body, media_body=media, notifySubscribers=notify_subscribers)
        response = None
        while response is None:
            progress, response = request.next_chunk()
            if progress:
                logger.info("uploaded %d%%", int(progress.progress() * 100))
        return response["id"]

    def update(self, video_id: str, changes: dict) -> dict:
        snippet_changes, status_changes = split_changes(changes)
        current = self.video(video_id)
        body: dict = {"id": video_id}
        parts = []
        if snippet_changes:
            body["snippet"] = merged_snippet(current["snippet"], snippet_changes)
            parts.append("snippet")
        if status_changes:
            body["status"] = merged_status(current["status"], status_changes)
            parts.append("status")
        if not parts:
            return current
        return self.api.videos().update(part=",".join(parts), body=body).execute()

    def set_thumbnail(self, video_id: str, image: Path) -> None:
        self.api.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(image))).execute()

    def insert_captions(self, video_id: str, srt: Path, language: str) -> None:
        body = {"snippet": {"videoId": video_id, "language": language, "name": "", "isDraft": False}}
        media = MediaFileUpload(str(srt), mimetype="application/octet-stream")
        self.api.captions().insert(part="snippet", body=body, media_body=media).execute()

    def delete(self, video_id: str) -> None:
        self.api.videos().delete(id=video_id).execute()

    def playlists(self) -> list[dict]:
        request = self.api.playlists().list(part="snippet,status,contentDetails", mine=True, maxResults=PAGE_SIZE)
        found = []
        while request is not None:
            response = request.execute()
            found.extend(response["items"])
            request = self.api.playlists().list_next(request, response)
        return found

    def create_playlist(self, title: str, description: str, privacy: str) -> str:
        body = {"snippet": {"title": title, "description": description}, "status": {"privacyStatus": privacy}}
        return self.api.playlists().insert(part="snippet,status", body=body).execute()["id"]

    def in_playlist(self, playlist_id: str, video_id: str) -> bool:
        request = self.api.playlistItems().list(part="id", playlistId=playlist_id, videoId=video_id, maxResults=1)
        return bool(request.execute()["items"])

    def add_to_playlist(self, playlist_id: str, video_id: str) -> None:
        if self.in_playlist(playlist_id, video_id):
            return
        body = {"snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}
        self.api.playlistItems().insert(part="snippet", body=body).execute()

    def remove_from_playlist(self, playlist_id: str, video_id: str) -> int:
        request = self.api.playlistItems().list(part="id,contentDetails", playlistId=playlist_id, videoId=video_id, maxResults=PAGE_SIZE)
        items = request.execute()["items"]
        for item in items:
            self.api.playlistItems().delete(id=item["id"]).execute()
        return len(items)

    def categories(self, region: str) -> list[dict]:
        items = self.api.videoCategories().list(part="snippet", regionCode=region).execute()["items"]
        return [item for item in items if item["snippet"].get("assignable")]
