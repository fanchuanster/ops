import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from limits import LIMITS, Limits

TORONTO = ZoneInfo("America/Toronto")
BEIJING = ZoneInfo("Asia/Shanghai")
TIME_FORMAT = "%Y-%m-%d %H:%M"


CONTACT_PATTERNS = (
    ("a link", re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)),
    ("an email address", re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")),
    ("a website", re.compile(r"\b[a-z0-9][a-z0-9-]*\s*(\.|点|dot)\s*(com|ca|cn|net|org|io|co|me|info|biz|top|app|site|xyz)\b", re.IGNORECASE)),
    ("a phone number", re.compile(r"(?<!\d)(\+?1[\s.-]?)?\(?[2-9]\d{2}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")),
    ("a phone number", re.compile(r"(?<!\d)(\+?86[\s-]?)?1[3-9]\d{9}(?!\d)")),
    ("a WeChat ID", re.compile(r"(微信|威信|薇信|v信|微|薇|vx|wx|weixin|wechat)\s*(号|id)?\s*[:：]?\s*[a-z][-_a-z0-9]{5,19}", re.IGNORECASE)),
)
CHINESE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN_WORD = re.compile(r"[A-Za-z]+")
CHINESE_SPEECH = ("zh", "yue")
REFUND_PROMISES = ("最大化退税", "保证退款", "保证退税", "多退钱", "退税最多", "退最多")


class NoteRefused(ValueError):
    pass


@dataclass(frozen=True)
class Problem:
    where: str
    message: str


def utf16_units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def title_length(title: str) -> int:
    ascii_count = sum(1 for char in title if ord(char) < 128)
    other_units = utf16_units("".join(char for char in title if ord(char) >= 128))
    return math.ceil(ascii_count / 2 + other_units)


def length_problems(note: dict, limits: Limits = LIMITS) -> list[Problem]:
    problems = []
    title, body, topics = note.get("title", ""), note.get("body", ""), note.get("topics", [])
    if not title.strip():
        problems.append(Problem("title", "the title is empty"))
    if title_length(title) > limits.title:
        problems.append(Problem("title", f"the title counts {title_length(title)} on the site's counter; the limit is {limits.title}"))
    text = body_with_topics(body, topics)
    if utf16_units(text) > limits.body:
        problems.append(Problem("body", f"the body with its topics counts {utf16_units(text)}; the limit is {limits.body}"))
    if len(topics) > limits.topics:
        problems.append(Problem("topics", f"{len(topics)} topics; the limit is {limits.topics}"))
    return problems


def image_count_problems(count: int, limits: Limits = LIMITS) -> list[Problem]:
    if count == 0:
        return [Problem("slides", "an image note needs at least one slide")]
    if count > limits.images:
        return [Problem("slides", f"{count} slides; the limit is {limits.images}")]
    return []


def body_with_topics(body: str, topics: list[str]) -> str:
    tags = " ".join(f"#{topic.lstrip('#')}" for topic in topics)
    return f"{body.rstrip()}\n{tags}" if tags else body


def contact_problems(where: str, text: str) -> list[Problem]:
    problems = []
    for name, pattern in CONTACT_PATTERNS:
        found = pattern.search(text)
        if found:
            problems.append(Problem(where, f"contains {name}: {found.group(0).strip()!r}"))
    return problems


def promise_problems(where: str, text: str) -> list[Problem]:
    return [Problem(where, f"promises a refund: {phrase!r}") for phrase in REFUND_PROMISES if phrase in text]


def content_problems(note: dict, slide_texts: list[str]) -> list[Problem]:
    fields = [("title", note.get("title", "")), ("body", note.get("body", "")), ("topics", " ".join(note.get("topics", [])))]
    fields += [(f"slide {index}", text) for index, text in enumerate(slide_texts, start=1)]
    problems = []
    for where, text in fields:
        problems += contact_problems(where, text) + promise_problems(where, text)
    return problems


def is_chinese(text: str) -> bool:
    characters = len(CHINESE.findall(text))
    return characters > 0 and characters >= len(LATIN_WORD.findall(text))


def language_problems(note: dict, slide_texts: list[str]) -> list[Problem]:
    fields = [("title", note.get("title", "")), ("body", note.get("body", ""))]
    fields += [(f"slide {index}", text) for index, text in enumerate(slide_texts, start=1)]
    problems = [
        Problem(where, "is not written in Chinese; every 小红书 note is Chinese, with English only for terms like RRSP or T4")
        for where, text in fields
        if text.strip() and not is_chinese(text)
    ]
    if note.get("kind") == "video" and note.get("language") and note["language"] not in CHINESE_SPEECH:
        problems.append(Problem("video", f"the recording is in '{note['language']}'; every 小红书 note is Chinese"))
    return problems


def beijing_label(moment: datetime) -> str:
    return moment.astimezone(BEIJING).strftime(TIME_FORMAT)


def toronto_label(moment: datetime) -> str:
    return moment.astimezone(TORONTO).strftime(TIME_FORMAT)


def toronto_time(text: str) -> datetime:
    try:
        naive = datetime.strptime(text.strip(), TIME_FORMAT)
    except ValueError:
        raise NoteRefused(f"{text!r} is not a time like 2027-01-15 20:00") from None
    first = naive.replace(tzinfo=TORONTO, fold=0)
    second = naive.replace(tzinfo=TORONTO, fold=1)
    if first.astimezone(timezone.utc).astimezone(TORONTO).replace(tzinfo=None) != naive:
        raise NoteRefused(f"{text} does not exist in Toronto: the clocks skip that hour")
    if first.utcoffset() != second.utcoffset():
        raise NoteRefused(
            f"{text} happens twice in Toronto as the clocks go back; it is either "
            f"{beijing_label(first)} or {beijing_label(second)} Beijing time; pick another time"
        )
    return first


def window_problems(moment: datetime, now: datetime, limits: Limits = LIMITS) -> list[Problem]:
    earliest, latest = now + limits.schedule_lead, now + limits.schedule_ahead
    if moment < earliest:
        return [Problem("time", f"too soon; the earliest is {toronto_label(earliest)} Toronto time")]
    if moment > latest:
        return [Problem("time", f"too far ahead; the latest is {toronto_label(latest)} Toronto time")]
    return []


def approval_digest(note: dict, media: list[Path]) -> str:
    digest = hashlib.sha256()
    text = {key: note.get(key) for key in ("title", "body", "topics")}
    digest.update(json.dumps(text, ensure_ascii=False, sort_keys=True).encode())
    for path in media:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()
