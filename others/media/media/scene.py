import hashlib
import json
import logging
from collections.abc import Callable
from pathlib import Path

from PIL import ImageChops

from media import ffmpeg, matte
from media.layers import (
    CLIP_END_TOLERANCE,
    MASK_DEFAULTS,
    OVERLAY_DEFAULTS,
    SHAPES,
    SUBJECT,
    Frame,
    Inputs,
    Mask,
    Overlay,
    Picture,
    Scene,
    box_size,
    compose,
    covering_span,
    crop_box,
    frame_span,
    largest,
    merged_spans,
    needs_subject,
    overlay_aspect,
    subject_cutout,
)
from media.pipeline import VIDEO_SUFFIXES, Plan, InvalidEdit, tonemap
from media.shapes import border_image, cropped_picture, frame_mask, shape_image
from media.frame import upright

logger = logging.getLogger("media.scene")

CENTRE = [0.5, 0.5]


def asset(root: Path, name: str) -> Path | None:
    base = root.resolve()
    path = (base / name).resolve()
    return path if path.is_relative_to(base) and path.is_file() else None


def fingerprint(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, default=str, sort_keys=True).encode()).hexdigest()[:12]


def file_identity(path: Path) -> str:
    found = path.stat()
    return f"{path} {found.st_size} {found.st_mtime_ns}"


def mask_source(root: Path, shape: str) -> Path | None:
    return None if shape in SHAPES else asset(root, shape)


def cutout_box(item: dict) -> tuple[float, float, float] | None:
    box = item["cutout"][SUBJECT] if isinstance(item["cutout"], dict) else None
    return (box["x"], box["y"], box["size"]) if box else None


def cached_matte(source: Path, size: tuple[int, int], fps: int, spans: list[tuple[int, int]], boxes: list, work: Path) -> Path:
    out = work / f"matte_{fingerprint(file_identity(source), size, fps, spans, boxes, matte.VERSION)}.mkv"
    if not out.exists():
        frames = sum(end - start for start, end in spans)
        logger.info("cutting the subject out of %s, %d frames", source.name, frames)
        matte.video_matte(source, size, fps, spans, boxes, out)
    return out


def picture_overlay(name: str, item: dict, path: Path, frame: Frame, root: Path, work: Path, inputs: Inputs) -> Overlay:
    size = box_size(largest(item, "width", OVERLAY_DEFAULTS), overlay_aspect(item, upright(path).size), frame)
    shape = item.get("shape", SHAPES[0])
    image = cropped_picture(path, size, item.get("focus", CENTRE))
    alpha = ImageChops.multiply(image.getchannel("A"), shape_image(shape, size, item.get("feather", 0.0), picture=mask_source(root, shape)))
    if subject_cutout(item):
        alpha = ImageChops.multiply(alpha, matte.picture_matte(image, cutout_box(item)))
    if item.get("border"):
        image.alpha_composite(border_image(shape, size, item["border"], mask_source(root, shape)))
    color_file, alpha_file = work / f"{name}.png", work / f"{name}_alpha.png"
    image.convert("RGB").save(color_file)
    alpha.save(alpha_file)
    color = Picture(inputs.add("-i", str(color_file)), False)
    return Overlay(item, color, [Picture(inputs.add("-i", str(alpha_file)), False)], size)


def prepared_clip(name: str, item: dict, path: Path, size: tuple[int, int], frame: Frame, bitrate: str, root: Path, work: Path) -> tuple[Path, bool]:
    clip = ffmpeg.probe(path)
    start, (first, last) = item.get("from", 0.0), frame_span(item, frame.fps)
    length = (last - first) / frame.fps
    left, top, width, height = crop_box((clip.width, clip.height), size[0] / size[1], item.get("focus", CENTRE))
    shape = item.get("shape", SHAPES[0])
    hardware = ffmpeg.hardware_encoder()
    graph = (
        f"[0:v]{tonemap(clip, hardware)}crop={width}:{height}:{left}:{top},scale={size[0]}:{size[1]},setsar=1,fps={frame.fps},format=yuv420p"
    )
    extra = []
    if item.get("border"):
        border = work / f"{name}_border.png"
        border_image(shape, size, item["border"], mask_source(root, shape)).save(border)
        extra = ["-i", str(border)]
        graph += "[picture];[picture][1:v]overlay=format=yuv444,format=yuv420p"
    sound = "[0:a]aresample=48000,aformat=channel_layouts=stereo[a]" if clip.has_audio else f"anullsrc=r=48000:cl=stereo,atrim=duration={length}[a]"
    graph += f"[v];{sound}"
    out = work / f"layer_{fingerprint(file_identity(path), graph, start, length, item.get('border'), shape)}.mov"
    if not out.exists():
        logger.info("preparing %s (%.1fs from %.1fs)", path.name, length, start)
        partial = out.with_name(f"{out.stem}.partial.mov")
        ffmpeg.encode_clip(clip, graph, bitrate, partial, seek=["-ss", str(start), "-t", f"{length:.4f}"], extra=extra)
        partial.rename(out)
    return out, clip.has_audio


def clip_overlay(name: str, item: dict, path: Path, frame: Frame, bitrate: str, root: Path, work: Path, inputs: Inputs) -> Overlay:
    clip = ffmpeg.probe(path)
    size = box_size(largest(item, "width", OVERLAY_DEFAULTS), overlay_aspect(item, (clip.width, clip.height)), frame)
    prepared, audible = prepared_clip(name, item, path, size, frame, bitrate, root, work)
    shape = item.get("shape", SHAPES[0])
    shape_file = work / f"{name}_alpha.png"
    shape_image(shape, size, item.get("feather", 0.0), picture=mask_source(root, shape)).save(shape_file)
    color = Picture(inputs.add("-i", str(prepared)), True)
    alphas = [Picture(inputs.add("-i", str(shape_file)), False)]
    if subject_cutout(item):
        first, last = frame_span(item, frame.fps)
        box = cutout_box(item)
        cut = cached_matte(prepared, size, frame.fps, [(0, last - first)], [(0, box)] if box else [], work)
        alphas.append(Picture(inputs.add("-i", str(cut)), True))
    wanted = item.get("volume", 0) > 0
    if wanted and not audible:
        logger.warning("%s has no sound, so its volume does nothing", path.name)
    return Overlay(item, color, alphas, size, wanted and audible)


def check_clip_lengths(root: Path, overlays: list[dict]) -> None:
    for index, item in enumerate(overlays, start=1):
        path = asset(root, item["source"])
        if path.suffix.lower() not in VIDEO_SUFFIXES:
            continue
        wanted, available = item["end"] - item["start"], ffmpeg.duration(path) - item.get("from", 0.0)
        if wanted > available + CLIP_END_TOLERANCE:
            raise InvalidEdit(f"overlay {index} shows {wanted:.1f}s of {item['source']}, which has {max(available, 0):.1f}s from {item.get('from', 0.0):g}s")


def drawn_overlay(index: int, item: dict, frame: Frame, bitrate: str, root: Path, work: Path, inputs: Inputs) -> Overlay:
    path = asset(root, item["source"])
    name = f"overlay_{index}"
    if path.suffix.lower() in VIDEO_SUFFIXES:
        return clip_overlay(name, item, path, frame, bitrate, root, work, inputs)
    return picture_overlay(name, item, path, frame, root, work, inputs)


def drawn_mask(index: int, item: dict, frame: Frame, root: Path, work: Path, inputs: Inputs, subject: Path | None) -> Mask:
    shape = item.get("shape", "circle")
    if shape == SUBJECT:
        return Mask(item, Picture(inputs.add("-i", str(subject)), True), None)
    size = box_size(largest(item, "width", MASK_DEFAULTS), item.get("aspect", 1.0), frame)
    image = shape_image(shape, size, item.get("feather", 0.0), picture=mask_source(root, shape))
    out = work / f"mask_{index}.png"
    frame_mask(image, (frame.width, frame.height), item.get("outside", False)).save(out)
    return Mask(item, Picture(inputs.add("-i", str(out)), False), size)


def subject_matte(base: Path, edit: dict, frame: Frame, work: Path) -> Path | None:
    wanted = needs_subject(edit)
    if not wanted:
        return None
    spans = merged_spans([covering_span(item, frame.fps) for item in wanted])
    boxes = [(round(box["at"] * frame.fps), (box["x"], box["y"], box["size"])) for box in edit.get("subject", [])]
    return cached_matte(base, (frame.width, frame.height), frame.fps, spans, boxes, work)


def build_scene(root: Path, plan: Plan, base: Path, work: Path, edit: dict, length: float, card: Callable[[dict], Path], inputs: Inputs) -> Scene | None:
    texts = [text for text in edit.get("texts", []) if text.get("behind")]
    if not any(edit.get(name) for name in ("overlays", "masks", "camera")) and not texts:
        return None
    frame = Frame(plan.width, plan.height, plan.fps, length)
    subject = subject_matte(base, edit, frame, work)
    masks = [drawn_mask(index, item, frame, root, work, inputs, subject) for index, item in enumerate(edit.get("masks", []), start=1)]
    overlays = [drawn_overlay(index, item, frame, plan.bitrate, root, work, inputs) for index, item in enumerate(edit.get("overlays", []), start=1)]
    behind = [(inputs.add("-loop", "1", "-i", str(card(text))), text) for text in texts]
    front = inputs.add("-i", str(subject)) if behind or any(overlay.item.get("behind") for overlay in overlays) else None
    return compose(frame, edit.get("camera", []), masks, overlays, behind, front)
