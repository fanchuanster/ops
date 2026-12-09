import json, logging, sys, time, pathlib, requests
from google_auth_oauthlib.flow import InstalledAppFlow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

SECRETS = pathlib.Path.home() / "ws/ops/others/ytb/.secrets"
TOKEN = SECRETS / "token_dong_picker.json"
SCOPES = ["https://www.googleapis.com/auth/photospicker.mediaitems.readonly", "openid", "https://www.googleapis.com/auth/userinfo.profile"]
logger = logging.getLogger("photos.picker")
API = "https://photospicker.googleapis.com/v1"
STATE = SECRETS / "picker_session.json"

def creds():
    c = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not c.valid:
        c.refresh(Request())
        TOKEN.write_text(c.to_json())
    return c

def hdr():
    return {"Authorization": f"Bearer {creds().token}"}

logging.basicConfig(level=logging.INFO, format="%(message)s")
cmd = sys.argv[1]
if cmd == "auth":
    flow = InstalledAppFlow.from_client_secrets_file(str(SECRETS / "client_secret.json"), SCOPES)
    c = flow.run_local_server(port=8765, open_browser=False, authorization_prompt_message="AUTH_URL {url}", prompt="consent", access_type="offline")
    TOKEN.write_text(c.to_json())
    logger.info("signed in as %s", requests.get("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": f"Bearer {c.token}"}).json().get("name"))
elif cmd == "session":
    r = requests.post(f"{API}/sessions", headers=hdr(), json={}); r.raise_for_status()
    STATE.write_text(r.text); logger.info("%s", r.json()["pickerUri"])
elif cmd == "fetch":
    out = pathlib.Path(sys.argv[2]); sid = json.loads(STATE.read_text())["id"]
    while not requests.get(f"{API}/sessions/{sid}", headers=hdr()).json().get("mediaItemsSet"):
        time.sleep(5)
    items = requests.get(f"{API}/mediaItems", headers=hdr(), params={"sessionId": sid, "pageSize": 100}).json()["mediaItems"]
    for it in items:
        f = it["mediaFile"]; suffix = "=dv" if it["type"] == "VIDEO" else "=d"
        dest = out / f["filename"]
        with requests.get(f["baseUrl"] + suffix, headers=hdr(), stream=True) as r:
            r.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in r.iter_content(1 << 20): fh.write(chunk)
        logger.info("%s %s %s", dest, it["type"], it.get("createTime"))
    requests.delete(f"{API}/sessions/{sid}", headers=hdr())
