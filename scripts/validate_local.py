"""Run one local Ref2VA window from WorldMax's bundled Sunflower demo."""
import resource
import socket
import sys
import time
from pathlib import Path
from tempfile import mkdtemp

from core.config import CLIP_FRAMES, ROOT, Settings, check_video
from core.ffmpeg import first_frame, slice_frames
from core.video import generate

PROMPT = (
    "In warm morning sunlight inside a glass greenhouse, a small orange wheeled gardening robot "
    "rolls slowly forward along a wooden workbench toward a drooping sunflower in a clay pot. "
    "Follow the camera and motion of the proxy. Cinematic realistic materials, gentle motor hum, "
    "birdsong, no dialogue."
)


def offline(event, args):
    if event == "socket.connect" and args[0].family in (socket.AF_INET, socket.AF_INET6):
        raise PermissionError("Network connections disabled for local validation")


def main():
    sys.addaudithook(offline)
    import torch

    settings = Settings.load()
    settings.video_backend = "local"
    settings.shot_seconds = 5
    settings.seed, settings.keep_steps = 42, 5
    demo = ROOT / "docs" / "demo"
    (ROOT / "outputs").mkdir(exist_ok=True)
    folder = Path(mkdtemp(prefix="h3-", dir=ROOT / "outputs"))
    proxy = slice_frames(demo / "proxy.mp4", folder / "proxy.mp4", 0, CLIP_FRAMES)
    reference = first_frame(demo / "final.mp4", folder / "reference.png")
    output = folder / "sunflower.mp4"
    start = time.monotonic()
    print(generate(settings, proxy=proxy, reference=reference, prompt=PROMPT, output=output))
    video = check_video(output, frames=CLIP_FRAMES)
    print(video["width"], video["height"], video["avg_frame_rate"], video["nb_read_frames"])
    print("Elapsed seconds", time.monotonic() - start)
    print("Peak RSS (KiB)", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    for device in range(torch.cuda.device_count()):
        print(device, torch.cuda.get_device_name(device), "peak reserved bytes",
              torch.cuda.max_memory_reserved(device))


if __name__ == "__main__":
    main()
