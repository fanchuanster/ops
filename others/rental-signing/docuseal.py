import base64
import json
import os
import urllib.error
import urllib.request

import pymupdf

from rules import RentalError

API = "https://api.docuseal.com"
DATE_FORMAT = "YYYY/MM/DD"
SIGNING = "https://docuseal.com/s"
SANDBOX_BANNER = b"Developer Sandbox"


def call(method, path, body=None):
    key = os.environ.get("DOCUSEAL_API_TOKEN")
    if not key:
        raise RentalError("DOCUSEAL_API_TOKEN is missing: run through the rental launcher")
    request = urllib.request.Request(
        API + path, method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"X-Auth-Token": key, "Content-Type": "application/json", "User-Agent": "rental-signing/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        raise RentalError(f"DocuSeal answered {error.code}: {error.read().decode(errors='replace')[:300]}")
    except urllib.error.URLError as error:
        raise RentalError(f"DocuSeal can't be reached: {error.reason}")


def fields(boxes, sizes):
    found = {}
    for box in boxes:
        width, height = sizes[box["page"]]
        x0, y0, x1, y1 = box["rect"]
        area = {"x": x0 / width, "y": y0 / height, "w": (x1 - x0) / width, "h": (y1 - y0) / height, "page": box["page"] + 1}
        if box["option"]:
            area["option"] = box["option"]
        entry = found.setdefault((box["role"], box["name"]), {
            "name": box["name"], "type": box["kind"], "role": box["role"], "required": box["required"], "areas": [],
        })
        entry["areas"].append(area)
    return list(found.values())


def request_body(plan, pdf, send_email=True):
    sizes = [(page.rect.width, page.rect.height) for page in pymupdf.open("pdf", pdf)]
    asked = fields(plan["boxes"], sizes)
    submitters = []
    for signer in plan["signers"]:
        dates = [f["name"] for f in asked if f["role"] == signer["role"] and f["type"] == "date"]
        submitters.append({**signer, "fields": [{"name": name, "preferences": {"format": DATE_FORMAT}} for name in dates]})
    return {
        "name": plan["title"], "send_email": send_email, "submitters": submitters,
        "documents": [{"name": plan["title"], "file": base64.b64encode(pdf).decode(), "fields": asked}],
    }


def send(plan, pdf, send_email=True):
    return call("POST", "/submissions/pdf", request_body(plan, pdf, send_email))


def signing_page(signer):
    return f"{SIGNING}/{signer['slug']}"


def is_sandbox():
    blank = pymupdf.open()
    blank.new_page()
    box = {"name": "Signature", "kind": "signature", "role": "Check", "page": 0, "rect": [60, 60, 200, 90], "option": None, "required": True}
    plan = {"title": "Key check", "boxes": [box], "signers": [{"role": "Check", "email": "check@example.com"}]}
    trial = send(plan, blank.tobytes(), send_email=False)
    try:
        return SANDBOX_BANNER in download(signing_page(trial["submitters"][0]))
    finally:
        cancel(trial["id"])


def submission(identifier):
    return call("GET", f"/submissions/{identifier}")


def cancel(identifier):
    return call("DELETE", f"/submissions/{identifier}")


def download(url):
    if not url.startswith("https://"):
        raise RentalError("DocuSeal gave a download address that is not https")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "rental-signing/1.0"}), timeout=60) as response:
        return response.read()
