import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from media.pipeline import InvalidEdit, snap_to_beat, text_lines

SHAPES = ("rect", "rounded", "circle", "heart")
SUBJECT = "subject"
EFFECTS = ("blur", "pixelate", "dim", "grey")
EASES = ("smooth", "linear", "cut")
OVERLAY_DEFAULTS = {"x": 0.5, "y": 0.5, "width": 0.35, "rotate": 0.0, "opacity": 1.0}
MASK_DEFAULTS = {"x": 0.5, "y": 0.5, "width": 0.3, "rotate": 0.0}
TEXT_DEFAULTS = {"scale": 1.0, "rotate": 0.0}
CAMERA_DEFAULTS = {"zoom": 1.0, "x": 0.5, "y": 0.5}
KEY_DEFAULTS = {"similarity": 0.12, "blend": 0.06}
OVERLAY_FADE = 0.2
BLUR_SIGMA = 0.025
PIXEL_BLOCK = 0.04
DIMMED = 0.65
CAMERA_MOVE_GAP = 1.0
CLIP_END_TOLERANCE = 0.1
RANGES = {
    "start": (0, math.inf), "end": (0, math.inf), "at": (0, math.inf), "from": (0, math.inf),
    "x": (-1, 2), "y": (-1, 2), "width": (0.01, 3), "aspect": (0.1, 10), "rotate": (-3600, 3600), "opacity": (0, 1),
    "feather": (0, 0.5), "border": (0, 0.25), "volume": (0, 2), "fade": (0, 5), "strength": (0.1, 4),
    "zoom": (1, 8), "scale": (0.05, 5), "size": (0.05, 1), "similarity": (0.01, 1), "blend": (0, 1),
}
TIMED = {"start", "end"}
OVERLAY_FIELDS = TIMED | {"source", "from", "x", "y", "width", "aspect", "focus", "rotate", "opacity", "shape", "feather", "border", "cutout", "behind", "volume", "fade", "keys"}
MASK_FIELDS = TIMED | {"effect", "strength", "shape", "outside", "x", "y", "width", "aspect", "rotate", "feather", "keys"}
CUTOUT_FIELDS = {"color", "similarity", "blend"}
BOX_FIELDS = {"x", "y", "size"}


@dataclass(frozen=True)
class Frame:
    width: int
    height: int
    fps: int
    length: float

    @property
    def count(self) -> int:
        return max(1, math.ceil(self.length * self.fps))

    @property
    def short_side(self) -> int:
        return min(self.width, self.height)


@dataclass
class Inputs:
    arguments: list[list[str]] = field(default_factory=list)

    def add(self, *arguments: str) -> int:
        self.arguments.append(list(arguments))
        return len(self.arguments)


@dataclass(frozen=True)
class Picture:
    input: int
    moving: bool


@dataclass(frozen=True)
class Overlay:
    item: dict
    picture: Picture
    alphas: list[Picture]
    box: tuple[int, int]
    has_sound: bool = False


@dataclass(frozen=True)
class Mask:
    item: dict
    picture: Picture
    box: tuple[int, int] | None


@dataclass(frozen=True)
class Scene:
    lines: list[str]
    video: str
    audio: str


def first_frame(item: dict, fps: int) -> int:
    return math.floor(item["start"] * fps + 0.5)


def frame_span(item: dict, fps: int) -> tuple[int, int]:
    start = first_frame(item, fps)
    return start, max(start + 1, math.floor(item["end"] * fps + 0.5))


def covering_span(item: dict, fps: int) -> tuple[int, int]:
    return math.floor(round(item["start"] * fps, 3)), math.ceil(round(item["end"] * fps, 3))


def merged_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            continue
        merged.append((start, end))
    return merged


def needs_subject(edit: dict) -> list[dict]:
    behind = [item for item in edit.get("overlays", []) + edit.get("texts", []) if item.get("behind")]
    return behind + [mask for mask in edit.get("masks", []) if mask.get("shape") == SUBJECT]


def subject_cutout(item: dict) -> bool:
    cutout = item.get("cutout")
    return cutout == SUBJECT or isinstance(cutout, dict) and SUBJECT in cutout


def color_cutout(item: dict) -> dict | None:
    cutout = item.get("cutout")
    return KEY_DEFAULTS | cutout if isinstance(cutout, dict) and "color" in cutout else None


def values(item: dict, name: str, defaults: dict) -> list[tuple[float, float, str]]:
    still = item.get(name, defaults[name])
    points = [(key["at"], key[name], key.get("ease", EASES[0])) for key in item.get("keys", []) if name in key]
    return points or [(0.0, still, EASES[0])]


def largest(item: dict, name: str, defaults: dict) -> float:
    return max(value for _, value, _ in values(item, name, defaults))


def moves(item: dict, defaults: dict, names: tuple[str, ...]) -> bool:
    return any(len({value for _, value, _ in values(item, name, defaults)}) > 1 for name in names)


def animated(points: list[tuple[float, float, str]], time: str) -> str:
    terms = [f"{points[0][1]:.6g}"]
    for (before, old, _), (at, new, ease) in zip(points, points[1:]):
        if new == old:
            continue
        if ease == "cut" or at <= before:
            terms.append(f"({new - old:.6g})*gte({time},{at:.4f})")
            continue
        progress = f"clip(({time}-{before:.4f})/{at - before:.4f},0,1)"
        shaped = progress if ease == "linear" else f"{progress}*{progress}*(3-2*{progress})"
        terms.append(f"({new - old:.6g})*{shaped}")
    return "+".join(terms) if len(terms) == 1 else f"({'+'.join(terms)})"


def frame_time(fps: int, offset: int = 0) -> str:
    return f"((on+{offset - 1})/{fps})"


def perspective(corners: list[tuple[str, str]]) -> str:
    points = ":".join(f"x{index}='{x}':y{index}='{y}'" for index, (x, y) in enumerate(corners))
    return f"perspective={points}:sense=source:eval=frame:interpolation=cubic"


def placed(anchor: tuple[float, float], centre: tuple[str, str], scale: str, degrees: str) -> str:
    cosine, sine = f"cos(({degrees})*PI/180)", f"sin(({degrees})*PI/180)"
    corners = []
    for x, y in (("0", "0"), ("W", "0"), ("0", "H"), ("W", "H")):
        across, down = f"({x}-({centre[0]}))", f"({y}-({centre[1]}))"
        corners.append((
            f"{anchor[0]:g}+({across}*{cosine}+{down}*{sine})/({scale})",
            f"{anchor[1]:g}+({down}*{cosine}-{across}*{sine})/({scale})",
        ))
    return perspective(corners)


def placed_box(item: dict, defaults: dict, box: tuple[int, int], frame: Frame, time: str) -> str:
    centre = (f"W*({animated(values(item, 'x', defaults), time)})", f"H*({animated(values(item, 'y', defaults), time)})")
    scale = f"({animated(values(item, 'width', defaults), time)})*{frame.width / box[0]:.6f}"
    return placed((frame.width / 2, frame.height / 2), centre, scale, animated(values(item, "rotate", defaults), time))


def camera_move(keys: list[dict], frame: Frame) -> str:
    item, time = {"keys": keys}, frame_time(frame.fps)
    half = f"(0.5/({animated(values(item, 'zoom', CAMERA_DEFAULTS), time)}))"
    x, y = (f"clip({animated(values(item, name, CAMERA_DEFAULTS), time)},{half},1-{half})" for name in ("x", "y"))
    return perspective([(f"W*({x}{across}{half})", f"H*({y}{down}{half})") for down in "-+" for across in "-+"])


def even(value: float) -> int:
    return max(2, int(round(value / 2)) * 2)


def box_size(width: float, aspect: float, frame: Frame) -> tuple[int, int]:
    wide = width * frame.width
    fit = min(1.0, frame.width / wide, frame.height * aspect / wide)
    return min(even(wide * fit), frame.width), min(even(wide * fit / aspect), frame.height)


def overlay_aspect(item: dict, source: tuple[int, int]) -> float:
    if "aspect" in item:
        return item["aspect"]
    return 1.0 if item.get("shape") in ("circle", "heart") else source[0] / source[1]


def crop_box(source: tuple[int, int], aspect: float, focus: list[float]) -> tuple[int, int, int, int]:
    width, height = source
    wide, tall = min(width, height * aspect), min(height, width / aspect)
    left = min(max(focus[0] * width - wide / 2, 0), width - wide)
    top = min(max(focus[1] * height - tall / 2, 0), height - tall)
    return int(left), int(top), int(wide), int(tall)


def key_color(color: str) -> tuple[str, str | None]:
    red, green, blue = (int(color[index:index + 2], 16) / 255 for index in (1, 3, 5))
    luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    shades = (16 + 219 * luma, 128 + 224 * (blue - luma) / 1.8556, 128 + 224 * (red - luma) / 1.5748)
    spill = "green" if green > max(red, blue) else "blue" if blue > max(red, green) else None
    return "0x" + "".join(f"{round(shade):02X}" for shade in shades), spill


def stream(picture: Picture, frame: Frame, start: int, count: int) -> str:
    held = "tpad=stop=-1:stop_mode=clone" if picture.moving else "loop=loop=-1:size=1"
    return f"[{picture.input}:v]{held},trim=end_frame={count},settb=1/{frame.fps},setpts=N+{start}"


def overlay_lines(name: str, overlay: Overlay, frame: Frame, video: str) -> tuple[list[str], str]:
    item = overlay.item
    start, end = frame_span(item, frame.fps)
    width, height = overlay.box
    color = "scale=out_color_matrix=bt709:out_range=tv,format=yuv444p"
    lines = [f"{stream(overlay.picture, frame, start, end - start)},{color}[{name}c0]"]
    alphas = []
    for index, alpha in enumerate(overlay.alphas):
        lines.append(f"{stream(alpha, frame, start, end - start)},scale={width}:{height},format=gray[{name}a{index}]")
        alphas.append(f"[{name}a{index}]")
    key = color_cutout(item)
    if key:
        shade, spill = key_color(key["color"])
        clean = f"scale=in_color_matrix=bt709,format=gbrap,despill=type={spill}," if spill else ""
        lines.append(f"[{name}c0]format=yuva444p,chromakey={shade}:{key['similarity']:g}:{key['blend']:g}:yuv=1,split[{name}k0][{name}k1]")
        lines.append(f"[{name}k0]alphaextract,format=gray[{name}ak]")
        lines.append(f"[{name}k1]{clean}{color}[{name}c1]")
        alphas.append(f"[{name}ak]")
    alpha = alphas[0]
    for index, other in enumerate(alphas[1:]):
        lines.append(f"{alpha}{other}blend=all_mode=multiply[{name}m{index}]")
        alpha = f"[{name}m{index}]"
    opacity = values(item, "opacity", OVERLAY_DEFAULTS)
    if moves(item, OVERLAY_DEFAULTS, ("opacity",)):
        lines.append(f"{alpha}geq=lum='lum(X,Y)*({animated(opacity, 'T')})'[{name}o]")
        alpha = f"[{name}o]"
    elif opacity[0][1] < 1:
        lines.append(f"{alpha}lutyuv=y='val*{opacity[0][1]:g}'[{name}o]")
        alpha = f"[{name}o]"
    still = not moves(item, OVERLAY_DEFAULTS, ("x", "y", "width", "rotate")) and values(item, "rotate", OVERLAY_DEFAULTS)[0][1] == 0
    still = still and abs(values(item, "width", OVERLAY_DEFAULTS)[0][1] * frame.width - width) <= 2
    left, top = (frame.width - width) // 4 * 2, (frame.height - height) // 4 * 2
    right, bottom = frame.width - width - left, frame.height - height - top
    padded = f"pad={frame.width}:{frame.height}:{left}:{top}"
    finish, position = "", ""
    if still:
        x, y = (values(item, axis, OVERLAY_DEFAULTS)[0][1] for axis in ("x", "y"))
        position = f"{round(x * frame.width - width / 2)}:{round(y * frame.height - height / 2)}:"
    else:
        lines.append(f"[{name}c{1 if key else 0}]{padded},fillborders=left={left}:right={right}:top={top}:bottom={bottom}:mode=smear[{name}cp]")
        lines.append(f"{alpha}{padded}:color=black,format=gray[{name}ap]")
        alpha = f"[{name}ap]"
        finish = "," + placed_box(item, OVERLAY_DEFAULTS, overlay.box, frame, frame_time(frame.fps, start))
    shown = f"[{name}cp]" if not still else f"[{name}c{1 if key else 0}]"
    fade = min(item.get("fade", OVERLAY_FADE), (end - start) / frame.fps / 2)
    if fade > 0:
        finish += f",fade=t=in:st={start / frame.fps:.4f}:d={fade:g}:alpha=1,fade=t=out:st={end / frame.fps - fade:.4f}:d={fade:g}:alpha=1"
    lines.append(f"{shown}{alpha}alphamerge{finish}[{name}]")
    lines.append(f"{video}[{name}]overlay={position}eof_action=pass[{name}v]")
    return lines, f"[{name}v]"


def effect_filter(item: dict, frame: Frame) -> str:
    strength = item.get("strength", 1.0)
    effect = item.get("effect", EFFECTS[0])
    if effect == "blur":
        return f"gblur=sigma={BLUR_SIGMA * frame.short_side * strength:.2f}:steps=3"
    if effect == "pixelate":
        block = max(2, round(PIXEL_BLOCK * frame.short_side * strength))
        return f"pixelize=w={block}:h={block}"
    if effect == "dim":
        kept = max(0.0, 1 - DIMMED * strength)
        return f"lutyuv=y='16+(val-16)*{kept:.3f}':u='128+(val-128)*{kept:.3f}':v='128+(val-128)*{kept:.3f}'"
    return "hue=s=0"


def mask_lines(name: str, mask: Mask, frame: Frame, video: str) -> tuple[list[str], str]:
    item = mask.item
    start, end = covering_span(item, frame.fps)
    during = f"enable='between(n,{start},{end - 1})'"
    shape = f"{stream(mask.picture, frame, 0, frame.count)},scale={frame.width}:{frame.height},format=gray"
    if mask.box:
        shape += f",{placed_box(item, MASK_DEFAULTS, mask.box, frame, frame_time(frame.fps))}:{during}"
    else:
        shape += ",negate" if item.get("outside") else ""
        shape += f",gblur=sigma={item['feather'] * frame.short_side / 4:.2f}:{during}" if item.get("feather") else ""
    return [
        f"{video}split[{name}b][{name}f]",
        f"[{name}f]{effect_filter(item, frame)}:{during}[{name}e]",
        f"{shape}[{name}s]",
        f"[{name}e][{name}s]alphamerge[{name}]",
        f"[{name}b][{name}]overlay={during}[{name}v]",
    ], f"[{name}v]"


def subject_lines(matte: int, camera: str | None, frame: Frame, footage: str) -> list[str]:
    follow = f",{camera}" if camera else ""
    return [
        f"{stream(Picture(matte, True), frame, 0, frame.count)},scale={frame.width}:{frame.height},format=gray{follow}[subjecta]",
        f"{footage}[subjecta]alphamerge[subject]",
    ]


def sound_lines(overlays: list[Overlay], fps: int) -> tuple[list[str], str]:
    lines, labels = [], "[0:a]"
    heard = [overlay for overlay in overlays if overlay.has_sound]
    for index, overlay in enumerate(heard):
        start, end = frame_span(overlay.item, fps)
        lines.append(
            f"[{overlay.picture.input}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=duration={(end - start) / fps:.4f},"
            f"volume={overlay.item['volume']:g},adelay={round(start * 1000 / fps)}:all=1[sound{index}]"
        )
        labels += f"[sound{index}]"
    if not heard:
        return [], "[0:a]"
    lines.append(f"{labels}amix=inputs={len(heard) + 1}:normalize=0:duration=first[heard]")
    return lines, "[heard]"


def compose(
    frame: Frame, camera: list[dict], masks: list[Mask], overlays: list[Overlay], behind_texts: list[tuple[int, dict]], matte: int | None,
) -> Scene:
    lines = [f"[0:v]fps={frame.fps}[footage]"]
    video = "[footage]"
    for index, mask in enumerate(masks):
        added, video = mask_lines(f"mask{index}", mask, frame, video)
        lines += added
    move = camera_move(camera, frame) if camera else None
    if move:
        lines.append(f"{video}{move}[camera]")
        video = "[camera]"
    behind = [(index, overlay) for index, overlay in enumerate(overlays) if overlay.item.get("behind")]
    if matte is not None and (behind or behind_texts):
        lines.append(f"{video}split[back][front]")
        lines += subject_lines(matte, move, frame, "[front]")
        video = "[back]"
    for index, overlay in behind:
        added, video = overlay_lines(f"layer{index}", overlay, frame, video)
        lines += added
    for input_index, text in behind_texts:
        added, video = text_lines([text], input_index, video, f"behind{input_index}_", frame.fps)
        lines += added
    if behind or behind_texts:
        spans = merged_spans([covering_span(item, frame.fps) for item in [overlay.item for _, overlay in behind] + [text for _, text in behind_texts]])
        during = "+".join(f"between(n,{start},{end})" for start, end in spans)
        lines.append(f"{video}[subject]overlay=enable='{during}'[infront]")
        video = "[infront]"
    for index, overlay in enumerate(overlays):
        if overlay.item.get("behind"):
            continue
        added, video = overlay_lines(f"layer{index}", overlay, frame, video)
        lines += added
    sounds, audio = sound_lines(overlays, frame.fps)
    return Scene(lines + sounds, video, audio)


def retimed_keys(item: dict, placed_start: float, move: Callable[[float], float]) -> list[dict]:
    origin = move(item["start"])
    return [{**key, "at": round(max(0.0, placed_start + move(key["at"]) - origin), 3)} for key in item.get("keys", [])]


def retimed_mask(mask: dict, move: Callable[[float], float], length: float) -> dict | None:
    start, end = move(mask["start"]), min(move(mask["end"]), length)
    if end <= start:
        return None
    return {**mask, "start": start, "end": end, "keys": [{**key, "at": move(key["at"])} for key in mask.get("keys", [])]}


def retimed_camera(keys: list[dict], move: Callable[[float], float], beats: list[float]) -> list[dict]:
    placed_keys: list[dict] = []
    shift = 0.0
    before = None
    for key in keys:
        at = move(key["at"])
        if before is None or key["at"] - before >= CAMERA_MOVE_GAP:
            shift = snap_to_beat(at, beats) - at
        before = key["at"]
        earliest = placed_keys[-1]["at"] if placed_keys else 0.0
        placed_keys.append({**key, "at": round(max(at + shift, earliest), 3)})
    return placed_keys


def check_number(where: str, name: str, value) -> None:
    low, high = RANGES[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise InvalidEdit(f"{where} {name} must be a number {f'from {low:g} to {high:g}' if high < math.inf else f'of {low:g} or more'}, not {value!r}")


def check_fields(where: str, item, allowed: set[str]) -> None:
    if not isinstance(item, dict):
        raise InvalidEdit(f"{where} must be an object, not {item!r}")
    unknown = sorted(set(item) - allowed)
    if unknown:
        raise InvalidEdit(f"{where} has unknown {', '.join(unknown)}; it takes {', '.join(sorted(allowed))}")
    for name, value in item.items():
        if name in RANGES:
            check_number(where, name, value)


def check_times(where: str, item: dict, duration: float) -> None:
    if "start" not in item or "end" not in item or not item["start"] < item["end"] <= duration + 0.05:
        raise InvalidEdit(f"{where} runs {item.get('start')}-{item.get('end')}s, outside 0-{duration:.1f}s")


def check_keys(where: str, keys, names: set[str], duration: float, required: set[str] = frozenset()) -> None:
    if not isinstance(keys, list):
        raise InvalidEdit(f"{where} must be a list of keyframes")
    before = -1.0
    for index, key in enumerate(keys, start=1):
        spot = f"{where} {index}"
        check_fields(spot, key, names | {"at", "ease"})
        missing = ({"at"} | required) - set(key)
        if missing:
            raise InvalidEdit(f"{spot} lacks {', '.join(sorted(missing))}")
        if key.get("ease", EASES[0]) not in EASES:
            raise InvalidEdit(f"{spot} ease must be one of {', '.join(EASES)}")
        if not before < key["at"] <= duration + 0.05:
            raise InvalidEdit(f"{spot} at {key['at']:g}s must come after the one before it and inside 0-{duration:.1f}s")
        before = key["at"]


def check_cutout(where: str, cutout) -> None:
    if cutout == SUBJECT:
        return
    if isinstance(cutout, dict) and set(cutout) == {SUBJECT}:
        check_fields(f"{where} subject box", cutout[SUBJECT], BOX_FIELDS)
        if set(cutout[SUBJECT]) != BOX_FIELDS:
            raise InvalidEdit(f"{where} subject box needs x, y and size")
        return
    check_fields(f"{where} cutout", cutout, CUTOUT_FIELDS)
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(cutout.get("color", ""))):
        raise InvalidEdit(f"{where} cutout color must be like #00ff00; use \"subject\" to cut out whatever stands out")


def check_shape(where: str, shape, exists: Callable[[str], bool], named: tuple[str, ...]) -> None:
    if shape not in named and not (isinstance(shape, str) and exists(shape)):
        raise InvalidEdit(f"{where} shape must be one of {', '.join(named)} or an image in the work folder, not {shape!r}")


def check_overlay(where: str, overlay, duration: float, exists: Callable[[str], bool]) -> None:
    check_fields(where, overlay, OVERLAY_FIELDS)
    check_times(where, overlay, duration)
    source = overlay.get("source")
    if not isinstance(source, str) or not exists(source):
        raise InvalidEdit(f"{where} source {source!r} is not a file in the work folder; put it in overlays/")
    check_shape(where, overlay.get("shape", SHAPES[0]), exists, SHAPES)
    if "cutout" in overlay:
        check_cutout(where, overlay["cutout"])
        if overlay.get("border"):
            raise InvalidEdit(f"{where} can have a border or a cutout, not both: the border follows the shape")
    focus = overlay.get("focus", [0.5, 0.5])
    if not isinstance(focus, list) or len(focus) != 2 or not all(isinstance(value, (int, float)) and 0 <= value <= 1 for value in focus):
        raise InvalidEdit(f"{where} focus must be [x, y], each 0-1, not {focus!r}")
    check_keys(f"{where} keyframe", overlay.get("keys", []), set(OVERLAY_DEFAULTS), duration)


def check_mask(where: str, mask, duration: float, exists: Callable[[str], bool]) -> None:
    check_fields(where, mask, MASK_FIELDS)
    check_times(where, mask, duration)
    if mask.get("effect", EFFECTS[0]) not in EFFECTS:
        raise InvalidEdit(f"{where} effect must be one of {', '.join(EFFECTS)}")
    check_shape(where, mask.get("shape", "circle"), exists, (*SHAPES, SUBJECT))
    check_keys(f"{where} keyframe", mask.get("keys", []), set(MASK_DEFAULTS), duration)


def validate_layers(edit: dict, duration: float, exists: Callable[[str], bool]) -> None:
    for name in ("overlays", "masks", "camera", "subject"):
        if not isinstance(edit.get(name, []), list):
            raise InvalidEdit(f"{name} must be a list")
    for index, overlay in enumerate(edit.get("overlays", []), start=1):
        check_overlay(f"overlay {index}", overlay, duration, exists)
    for index, mask in enumerate(edit.get("masks", []), start=1):
        check_mask(f"mask {index}", mask, duration, exists)
    for index, text in enumerate(edit.get("texts", []), start=1):
        check_keys(f"text {index} keyframe", text.get("keys", []), set(TEXT_DEFAULTS), duration)
    check_keys("camera keyframe", edit.get("camera", []), set(CAMERA_DEFAULTS), duration)
    check_keys("subject box", edit.get("subject", []), BOX_FIELDS, duration, BOX_FIELDS)
