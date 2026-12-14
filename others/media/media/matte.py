import subprocess
from functools import cache
from pathlib import Path

from media.ffmpeg import MODELS, AnalysisUnavailable, MediaFailed

MODEL = MODELS / "u2net.onnx"
MODEL_SIZE = 320
MODEL_MEAN = (0.485, 0.456, 0.406)
MODEL_SPREAD = (0.229, 0.224, 0.225)
SHORT_SIDE_MAX = 1080
FOLLOW = 0.5
SETTLE = 0.35
FOUND = 0.5
FOUND_SHARE = 0.01
VERSION = "u2net-2"

Box = tuple[float, float, float]


@cache
def session():
    try:
        import onnxruntime
    except ImportError:
        raise AnalysisUnavailable("onnxruntime is not installed here; cutting out a subject needs the editing container") from None
    if not MODEL.exists():
        raise MediaFailed(f"{MODEL.name} is missing in {MODELS}; see others/media/README.md, Cutout model")
    return onnxruntime.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])


def window(box: Box, width: int, height: int) -> tuple[int, int, int]:
    x, y, size = box
    side = max(2, min(round(size * width), width, height))
    left = min(max(round(x * width - side / 2), 0), width - side)
    top = min(max(round(y * height - side / 2), 0), height - side)
    return left, top, side


def subject_in(image):
    import cv2
    import numpy

    small = cv2.resize(image, (MODEL_SIZE, MODEL_SIZE), interpolation=cv2.INTER_AREA).astype("float32") / 255
    ready = (small - numpy.array(MODEL_MEAN, "float32")) / numpy.array(MODEL_SPREAD, "float32")
    model = session()
    found = model.run(None, {model.get_inputs()[0].name: ready.transpose(2, 0, 1)[None]})[0][0, 0]
    return cv2.resize(found.clip(0, 1), (image.shape[1], image.shape[0]), interpolation=cv2.INTER_LINEAR)


def subject_frame(image, box: Box | None):
    import numpy

    height, width = image.shape[:2]
    if box is None:
        return (subject_in(image) * 255).astype("uint8"), None
    left, top, side = window(box, width, height)
    found = subject_in(numpy.ascontiguousarray(image[top:top + side, left:left + side]))
    matte = numpy.zeros((height, width), "uint8")
    matte[top:top + side, left:left + side] = (found * 255).astype("uint8")
    rows, columns = numpy.nonzero(found > FOUND)
    if len(rows) < FOUND_SHARE * side * side:
        return matte, box
    across, down = (left + columns.mean()) / width, (top + rows.mean()) / height
    return matte, (box[0] + FOLLOW * (across - box[0]), box[1] + FOLLOW * (down - box[1]), box[2])


def picture_matte(image, box: Box | None):
    import numpy
    from PIL import Image

    return Image.fromarray(subject_frame(numpy.asarray(image.convert("RGB")), box)[0], "L")


def video_matte(source: Path, size: tuple[int, int], fps: int, spans: list[tuple[int, int]], boxes: list[tuple[int, Box]], out: Path) -> None:
    import numpy

    session()
    shrink = min(1.0, SHORT_SIDE_MAX / min(size))
    width, height = (max(2, round(side * shrink / 2) * 2) for side in size)
    last = max(end for _, end in spans)
    partial = out.with_name(f"{out.stem}.partial{out.suffix}")
    reader = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", str(source), "-an", "-vf", f"fps={fps},scale={width}:{height}", "-frames:v", str(last), "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE,
    )
    writer = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{width}x{height}", "-r", str(fps), "-i", "-", "-c:v", "ffv1", str(partial)],
        stdin=subprocess.PIPE,
    )
    empty = bytes(width * height)
    box = None
    steady = None
    index = 0
    while index < last:
        data = reader.stdout.read(width * height * 3)
        if len(data) < width * height * 3:
            break
        hinted = next((found for at, found in reversed(boxes) if at == index), None)
        box = hinted or box
        if not any(start <= index < end for start, end in spans):
            writer.stdin.write(empty)
            steady = None
            index += 1
            continue
        matte, box = subject_frame(numpy.frombuffer(data, "uint8").reshape(height, width, 3), box)
        steady = matte.astype("float32") if hinted or steady is None else steady + SETTLE * (matte - steady)
        writer.stdin.write(steady.round().astype("uint8").tobytes())
        index += 1
    reader.stdout.close()
    writer.stdin.close()
    if reader.wait() != 0 or writer.wait() != 0 or index == 0:
        raise MediaFailed(f"could not cut the subject out of {source.name}")
    partial.rename(out)
