from dataclasses import dataclass

BLURRY_BELOW = 60.0
DARK_BELOW = 25.0
ACCIDENTAL_VIDEO_SECONDS = 2.0


@dataclass(frozen=True)
class Verdict:
    screenshot: bool
    blurry: bool
    dark: bool
    accidental_video: bool


def looks_like_screenshot(extension: str, camera_make: str | None) -> bool:
    return extension == ".png" and not camera_make


def judge(
    extension: str,
    width: int | None,
    height: int | None,
    camera_make: str | None,
    sharpness: float | None,
    brightness: float | None,
    duration: float | None,
    is_live_motion: bool,
) -> Verdict:
    screenshot = looks_like_screenshot(extension, camera_make)
    is_standalone_video = duration is not None and not is_live_motion
    return Verdict(
        screenshot=screenshot,
        blurry=not screenshot and sharpness is not None and sharpness < BLURRY_BELOW,
        dark=brightness is not None and brightness < DARK_BELOW,
        accidental_video=is_standalone_video and duration < ACCIDENTAL_VIDEO_SECONDS,
    )
