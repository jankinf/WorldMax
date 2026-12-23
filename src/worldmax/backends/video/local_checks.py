"""Cheap checks before a job commits to local H3 inference. No downloads or model loads."""

from __future__ import annotations

import json
import re
from pathlib import Path

from worldmax.core.config import STEPS, Settings


def _weights_present(folder: Path) -> bool:
    files = list(folder.glob("*.safetensors"))
    if not files or any(not file.is_file() or not file.stat().st_size for file in files):
        return False
    for file in files:
        shard = re.fullmatch(r"(.+)-[0-9]{5}-of-([0-9]{5})[.]safetensors", file.name)
        if shard:
            prefix, total = shard.groups()
            if int(total) > len(files) or not all(
                (folder / f"{prefix}-{i:05d}-of-{total}.safetensors").is_file()
                for i in range(1, int(total) + 1)
            ):
                return False
    return True


def checkpoint_problem(root: Path) -> str | None:
    index = root / "modular_model_index.json"
    if not index.is_file():
        return (
            "MiniMax-H3 checkpoint missing modular_model_index.json. Set WORLDMAX_MODEL_ROOT "
            "to the directory prepared by download_h3.py or use --video-backend api."
        )
    try:
        components = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "Cannot read the H3 modular index. Run download_h3.py --verify-only."
    if not isinstance(components, dict) or not components:
        return "Invalid H3 modular index. Run download_h3.py --verify-only."
    for entry in components.values():
        if isinstance(entry, list) and len(entry) == 3 and isinstance(entry[2], dict):
            source = entry[2].get("pretrained_model_name_or_path")
            if not isinstance(source, str) or not source or Path(source).resolve() != root.resolve():
                return "H3 index points outside WORLDMAX_MODEL_ROOT. Run download_h3.py for this directory."
    missing = [
        name
        for name in ("text_encoder", "transformer", "transformer_ref", "vae", "audio_vae")
        if not _weights_present(root / name)
    ]
    if missing:
        return "Missing H3 weights in " + ", ".join(missing) + ". Run download_h3.py --verify-only."
    return None


def device_problems(settings: Settings, torch) -> list[str]:
    if not torch.cuda.is_available():
        return ["CUDA is unavailable. Check the NVIDIA driver and CUDA-enabled PyTorch."]
    count = torch.cuda.device_count()
    problems = []
    for label, value in (("TEXT", settings.text_device), ("GENERATION", settings.generation_device)):
        try:
            device = torch.device(value)
            if device.type == "cuda" and 0 <= (device.index or 0) < count:
                continue
        except (ValueError, TypeError, RuntimeError):
            pass
        problems.append(
            f"Set WORLDMAX_{label}_DEVICE to a visible CUDA device "
            f"({count} visible, indices start at cuda:0)."
        )
    return problems


def local_problems(settings: Settings) -> list[str]:
    problems = []
    if problem := checkpoint_problem(settings.model_root):
        problems.append(problem)
    if not 0 <= settings.keep_steps <= STEPS:
        problems.append(f"WORLDMAX_KEEP_STEPS must be between 0 and {STEPS}.")
    try:
        import torch

        problems.extend(device_problems(settings, torch))
        from diffusers import ComponentsManager, ModularPipeline  # noqa: F401
        from diffusers.modular_pipelines.minimax_h3 import MiniMaxH3VideoReference  # noqa: F401
    except (ImportError, OSError, RuntimeError) as exc:
        dependency = getattr(exc, "name", None) or "CUDA / Diffusers"
        problems.append(
            f"Cannot load {dependency} for H3. Run uv sync --locked --extra gpu "
            "on Linux x86-64 with Python 3.10–3.13 and use the GPU environment."
        )
    return problems
