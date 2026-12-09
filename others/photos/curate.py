import math
from dataclasses import dataclass

EVENT_GAP_SECONDS = 6 * 3600
EVENT_MOVE_KM = 30.0
BURST_GAP_SECONDS = 60
BURST_HASH_DISTANCE = 8


@dataclass(frozen=True)
class Item:
    path: str
    taken: int
    latitude: float | None
    longitude: float | None
    phash: str | None
    sharpness: float | None
    is_video: bool
    duration: float | None
    favorited: bool
    unusable: bool


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    radians = math.pi / 180
    lat1, lon1, lat2, lon2 = a[0] * radians, a[1] * radians, b[0] * radians, b[1] * radians
    haversine = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(haversine))


def location(item: Item) -> tuple[float, float] | None:
    if item.latitude is None or item.longitude is None:
        return None
    return item.latitude, item.longitude


def split_events(items: list[Item]) -> list[list[Item]]:
    events: list[list[Item]] = []
    last_time: int | None = None
    last_place: tuple[float, float] | None = None
    for item in sorted(items, key=lambda entry: entry.taken):
        place = location(item)
        long_gap = last_time is not None and item.taken - last_time > EVENT_GAP_SECONDS
        moved = place is not None and last_place is not None and distance_km(last_place, place) > EVENT_MOVE_KM
        if not events or long_gap or moved:
            events.append([])
        events[-1].append(item)
        last_time = item.taken
        last_place = place or last_place
    return events


def hash_distance(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def similar(a: Item, b: Item) -> bool:
    if a.is_video or b.is_video or not a.phash or not b.phash:
        return False
    return abs(b.taken - a.taken) <= BURST_GAP_SECONDS and hash_distance(a.phash, b.phash) <= BURST_HASH_DISTANCE


def bursts(items: list[Item]) -> list[list[Item]]:
    groups: list[list[Item]] = []
    for item in sorted(items, key=lambda entry: entry.taken):
        if groups and similar(groups[-1][-1], item):
            groups[-1].append(item)
            continue
        groups.append([item])
    return groups


def best_of(group: list[Item]) -> Item:
    return max(group, key=lambda item: (item.favorited, item.sharpness or 0.0))


def evenly(items: list[Item], limit: int) -> list[Item]:
    if len(items) <= limit:
        return items
    step = len(items) / limit
    return [items[int(index * step)] for index in range(limit)]


def episode_picks(event: list[Item], limit: int) -> list[Item]:
    usable = [item for item in event if not item.unusable]
    keepers = [best_of(group) for group in bursts(usable)]
    favourites = [item for item in keepers if item.favorited]
    if len(favourites) >= limit:
        return evenly(favourites, limit)
    others = evenly([item for item in keepers if not item.favorited], limit - len(favourites))
    return sorted(favourites + others, key=lambda item: item.taken)
