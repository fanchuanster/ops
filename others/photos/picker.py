import argparse
import json
import logging
import os
import pathlib
import time
from datetime import datetime

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

SECRETS = pathlib.Path.home() / "ws/ops/others/ytb/.secrets"
TOKEN = SECRETS / "token_dong_picker.json"
SCOPES = ["https://www.googleapis.com/auth/photospicker.mediaitems.readonly", "openid", "https://www.googleapis.com/auth/userinfo.profile"]
API = "https://photospicker.googleapis.com/v1"
STATE = SECRETS / "picker_session.json"
TIMEOUT = 60
DOWNLOAD_TIMEOUT = (TIMEOUT, 900)
DOWNLOADED_IDS = ".picker_downloaded_ids"
DEFAULT_POLL_SECONDS = 5.0
DEFAULT_PICK_SECONDS = 1800.0
logger = logging.getLogger("photos.picker")


class PickerError(RuntimeError):
    pass


def duration_seconds(value: str | None, default: float) -> float:
    if not value or not value.endswith("s"):
        return default
    try:
        return float(value[:-1])
    except ValueError:
        return default


def unique_name(filename: str, item_id: str, taken: set[str]) -> str:
    if filename not in taken:
        return filename
    path = pathlib.PurePath(filename)
    return f"{path.stem}_{item_id[:12]}{path.suffix}"


def creds() -> Credentials:
    c = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not c.valid:
        c.refresh(Request())
        TOKEN.write_text(c.to_json())
    return c


def hdr() -> dict:
    return {"Authorization": f"Bearer {creds().token}"}


def api_get(path: str, **params) -> dict:
    r = requests.get(f"{API}/{path}", headers=hdr(), params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def auth() -> None:
    flow = InstalledAppFlow.from_client_secrets_file(str(SECRETS / "client_secret.json"), SCOPES)
    c = flow.run_local_server(port=8765, open_browser=False, authorization_prompt_message="AUTH_URL {url}", prompt="consent", access_type="offline")
    TOKEN.write_text(c.to_json())
    r = requests.get("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": f"Bearer {c.token}"}, timeout=TIMEOUT)
    r.raise_for_status()
    logger.info("signed in as %s", r.json().get("name"))


def new_session() -> None:
    r = requests.post(f"{API}/sessions", headers=hdr(), json={}, timeout=TIMEOUT)
    r.raise_for_status()
    STATE.write_text(r.text)
    logger.info("%s", r.json()["pickerUri"])


def wait_for_pick(sid: str) -> None:
    session = api_get(f"sessions/{sid}")
    polling = session.get("pollingConfig", {})
    interval = duration_seconds(polling.get("pollInterval"), DEFAULT_POLL_SECONDS)
    deadline = time.monotonic() + duration_seconds(polling.get("timeoutIn"), DEFAULT_PICK_SECONDS)
    while not session.get("mediaItemsSet"):
        if time.monotonic() > deadline:
            raise PickerError(f"nothing was picked in session {sid} before it timed out; start a new one with `session`")
        time.sleep(interval)
        session = api_get(f"sessions/{sid}")


def picked_items(sid: str) -> list[dict]:
    items, token = [], None
    while True:
        params = {"sessionId": sid, "pageSize": 100} | ({"pageToken": token} if token else {})
        page = api_get("mediaItems", **params)
        items.extend(page.get("mediaItems", []))
        token = page.get("nextPageToken")
        if not token:
            return items


def download(item: dict, dest: pathlib.Path) -> None:
    f = item["mediaFile"]
    suffix = "=dv" if item["type"] == "VIDEO" else "=d"
    partial = dest.with_name(dest.name + ".part")
    with requests.get(f["baseUrl"] + suffix, headers=hdr(), stream=True, timeout=DOWNLOAD_TIMEOUT) as r:
        r.raise_for_status()
        with open(partial, "wb") as fh:
            fh.writelines(r.iter_content(1 << 20))
    partial.replace(dest)


def stamp_capture_time(path: pathlib.Path, created: str | None) -> None:
    if not created:
        return
    seconds = datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()
    os.utime(path, (seconds, seconds))


def is_processing(item: dict) -> bool:
    video = item["mediaFile"].get("mediaFileMetadata", {}).get("videoMetadata", {})
    return video.get("processingStatus") == "PROCESSING"


def ready_items(sid: str) -> list[dict]:
    deadline = time.monotonic() + DEFAULT_PICK_SECONDS
    items = picked_items(sid)
    while any(is_processing(item) for item in items):
        if time.monotonic() > deadline:
            raise PickerError("picked videos are still processing in Google Photos; run `fetch` again later")
        logger.info("waiting for %d video(s) to finish processing", sum(map(is_processing, items)))
        time.sleep(30)
        items = picked_items(sid)
    return items


def fetch(out: pathlib.Path) -> None:
    if not STATE.exists():
        raise PickerError("no picker session; start one with `session`")
    sid = json.loads(STATE.read_text())["id"]
    out.mkdir(parents=True, exist_ok=True)
    wait_for_pick(sid)
    items = ready_items(sid)
    record = out / DOWNLOADED_IDS
    downloaded = set(record.read_text().split()) if record.exists() else set()
    taken = {path.name for path in out.iterdir()}
    for item in items:
        if item["id"] in downloaded:
            continue
        name = unique_name(item["mediaFile"]["filename"], item["id"], taken)
        taken.add(name)
        download(item, out / name)
        stamp_capture_time(out / name, item.get("createTime"))
        logger.info("%s %s %s", out / name, item["type"], item.get("createTime"))
        with record.open("a") as fh:
            fh.write(item["id"] + "\n")
    r = requests.delete(f"{API}/sessions/{sid}", headers=hdr(), timeout=TIMEOUT)
    r.raise_for_status()
    STATE.unlink(missing_ok=True)
    logger.info("downloaded %d item(s); session closed", len(items))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Download items the owner picks in Google Photos through the Picker API")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("auth", help="sign in and store the picker token")
    commands.add_parser("session", help="start a picker session and print its link")
    fetch_parser = commands.add_parser("fetch", help="wait for the pick, download every item, close the session")
    fetch_parser.add_argument("out", type=pathlib.Path)
    args = parser.parse_args()
    if args.command == "auth":
        auth()
    elif args.command == "session":
        new_session()
    else:
        fetch(args.out)


if __name__ == "__main__":
    main()
