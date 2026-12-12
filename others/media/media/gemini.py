import base64
import json
import os
import urllib.error
import urllib.request

from media.profile import setting

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-flash-latest"
TIMEOUT = 300


class ListenFailed(RuntimeError):
    pass


def model() -> str:
    return setting("LISTEN_MODEL", DEFAULT_MODEL)


def describe_audio(audio: bytes, mime_type: str, prompt: str, schema: dict) -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ListenFailed("GEMINI_API_KEY is not set; see others/ytb/README.md, Listening")
    body = {
        "contents": [{"parts": [
            {"inline_data": {"mime_type": mime_type, "data": base64.b64encode(audio).decode("ascii")}},
            {"text": prompt},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0.2},
    }
    request = urllib.request.Request(
        ENDPOINT.format(model=model()),
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            reply = json.load(response)
    except urllib.error.HTTPError as error:
        raise ListenFailed(f"Gemini refused ({error.code}): {error.read().decode('utf-8', 'replace')[:500]}") from error
    except urllib.error.URLError as error:
        raise ListenFailed(f"Gemini unreachable: {error.reason}") from error
    candidates = reply.get("candidates") or []
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    if not parts:
        raise ListenFailed(f"Gemini returned no description: {json.dumps(reply)[:500]}")
    return "".join(part.get("text", "") for part in parts)
