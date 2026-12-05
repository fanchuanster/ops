import hashlib
import json
import re
from datetime import date
from pathlib import Path

SIN_PATTERN = re.compile(r"(?<!\d)\d{3}[ -]\d{3}[ -]\d{3}(?!\d)")
ACTIONS = ("none", "pay", "respond", "send-documents", "file", "review")
ANALYSIS_FIELDS = ("type", "summary", "action", "deadline", "amount")


class LedgerError(Exception):
    pass


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def holds_identifier(value: object) -> bool:
    if isinstance(value, str):
        return bool(SIN_PATTERN.search(value))
    if isinstance(value, dict):
        return any(holds_identifier(item) for item in value.values())
    if isinstance(value, list):
        return any(holds_identifier(item) for item in value)
    return False


class Ledger:
    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"letters": {}, "alerts": {}}

    @property
    def letters(self) -> dict[str, dict]:
        return self.data["letters"]

    @property
    def alerts(self) -> dict[str, dict]:
        return self.data["alerts"]

    def save(self) -> None:
        if holds_identifier(self.data):
            raise LedgerError("refusing to save: an entry looks like it holds a SIN")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, indent=2, sort_keys=True), encoding="utf-8")
        temporary.replace(self.path)

    def knows(self, cra_key: str) -> bool:
        return any(entry.get("cra_key") == cra_key for entry in self.letters.values())

    def add_pdf(self, pdf: Path, cra_key: str, letter_date: date, title: str) -> tuple[str, bool]:
        digest = sha256_of(pdf)
        if digest in self.letters:
            if self.letters[digest]["file"] != pdf.name:
                pdf.unlink()
            return digest, False
        self.letters[digest] = {
            "file": pdf.name,
            "cra_key": cra_key,
            "title": title,
            "letter_date": letter_date.isoformat(),
            "analyzed_at": None,
            "status": "open",
        }
        return digest, True

    def pending(self) -> dict[str, dict]:
        return {digest: entry for digest, entry in self.letters.items() if entry["analyzed_at"] is None}

    def record_analysis(self, digest: str, analysis: dict, today: date) -> None:
        entry = self.letters[digest]
        if entry["analyzed_at"] is not None:
            raise LedgerError(f"{entry['file']} was already analyzed on {entry['analyzed_at']}")
        missing = [field for field in ANALYSIS_FIELDS if field not in analysis]
        if missing:
            raise LedgerError(f"analysis lacks {', '.join(missing)}")
        if analysis["action"] not in ACTIONS:
            raise LedgerError(f"action must be one of {', '.join(ACTIONS)}")
        if holds_identifier(analysis):
            raise LedgerError("analysis looks like it holds a SIN")
        entry.update({field: analysis[field] for field in ANALYSIS_FIELDS})
        entry["analyzed_at"] = today.isoformat()
        entry["status"] = "done" if analysis["action"] == "none" else "open"

    def find(self, reference: str) -> str:
        hits = [digest for digest, entry in self.letters.items() if digest.startswith(reference) or entry["file"].startswith(reference)]
        if len(hits) != 1:
            raise LedgerError(f"{reference!r} matches {len(hits)} letters")
        return hits[0]

    def mark_done(self, reference: str) -> str:
        digest = self.find(reference)
        self.letters[digest]["status"] = "done"
        return digest

    def open_actions(self) -> list[tuple[str, dict]]:
        open_entries = [(digest, entry) for digest, entry in self.letters.items() if entry["status"] == "open" and entry["analyzed_at"]]
        return sorted(open_entries, key=lambda item: (item[1].get("deadline") or "9999-12-31", item[1]["letter_date"]))
