# Adapted from CodeVideoModel's cvm/video.py (Apache-2.0).
# WorldMax modified this file for reusable local H3 inference.

"""The MiniMax-H3 ref2va runtime, ported from CodeVideoModel's ``cvm/video.py``.

Kept as one class so the video stage can load the checkpoint once and render
every clip with it — loading costs minutes, and a long film has dozens of clips.

The two conditioning streams are the whole point:

* ``proxy.png``-conditioned video latents — the world's own render, so motion,
  occlusion, camera path and spatial relations are exact;
* the reference image — a photoreal still of the clip's first frame, so materials,
  lighting and identity come from the image model.
"""

from __future__ import annotations

import gc
import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from worldmax.core.config import CLIP_FRAMES, FPS, HEIGHT, WIDTH, check_video

STYLE_REFERENCE = (
    "The provided image condition is a visual style reference. "
    "Transfer its color palette, lighting, texture, material treatment, rendering medium, "
    "and overall aesthetic to the generated video. Do not copy the image's exact composition, "
    "object identity, pose, or spatial layout; follow the main prompt for content and action."
)


def stream_seed(seed, stream, step=-1):
    """Stream IDs determine the CPU float32 noise sequence."""
    value = f"{int(seed)}:{step}:0:{stream}".encode("ascii")
    return int.from_bytes(hashlib.sha256(value).digest()[:8], "big") % (2**63 - 1)


def advance(sample, velocity, timestep, sigma, sigma_next):
    """Data-ward H3 integration without resetting scheduler state."""
    if sample.shape != velocity.shape:
        raise ValueError("state and velocity shapes differ")
    s, sn = float(sigma.item()), float(sigma_next.item())
    if not 0 <= sn < s <= 1:
        raise ValueError("invalid H3 sigma interval")
    t = torch.as_tensor(timestep, device=sample.device, dtype=sample.dtype)
    denoised = sample + (1.0 - t) * velocity
    dtype = torch.float32 if sample.dtype in (torch.float16, torch.bfloat16) else sample.dtype
    ratio = torch.as_tensor(sn / s, device=sample.device, dtype=dtype)
    return (ratio * sample.to(dtype) + (1.0 - ratio) * denoised.to(dtype)).to(sample.dtype)


def unpatchify(rows, shape, patch):
    _, channels, frames, height, width = shape
    pt, ph, pw = patch
    expected = ((frames // pt) * (height // ph) * (width // pw), channels * pt * ph * pw)
    if tuple(rows.shape) != expected:
        raise ValueError(f"invalid packed video shape: {tuple(rows.shape)} != {expected}")
    return (
        rows.reshape(1, frames // pt, height // ph, width // pw, channels, pt, ph, pw)
        .permute(0, 4, 1, 5, 2, 6, 3, 7)
        .reshape(shape)
        .contiguous()
    )


def patchify(latents, patch):
    from diffusers.modular_pipelines.minimax_h3.before_denoise import patchify_video_latents

    return patchify_video_latents(latents, patch)


@dataclass
class Condition:
    embeds: torch.Tensor
    layout: dict
    rows: torch.Tensor


class H3:
    def __init__(self, text_device, generation_device):
        def device(value):
            d = torch.device(value)
            return torch.device("cuda", 0) if d.type == "cuda" and d.index is None else d

        self.text_device, self.device = device(text_device), device(generation_device)
        self.managers = []

    def load(self, model_root: Path):
        from diffusers import ComponentsManager, ModularPipeline

        encoder = (
            ModularPipeline.from_pretrained(str(model_root))
            .blocks.get_workflow("t2va")
            .sub_blocks["text_encoder"]
        )
        workflow = ModularPipeline.from_pretrained(str(model_root)).blocks.get_workflow("ref2va")
        workflow.sub_blocks.pop("before_encode")
        workflow.sub_blocks.pop("text_encoder")
        # Each manager is told its device, but pipelines also look at the *current*
        # CUDA device when they place components. Set it per manager so the two
        # towers cannot both land on whichever card was configured last.
        text_manager = ComponentsManager()
        self.managers.append(text_manager)
        text_manager.enable_auto_cpu_offload(device=str(self.text_device), memory_reserve_margin="4GB")
        with torch.cuda.device(self.text_device):
            torch.cuda.set_device(self.text_device)
            self.conditioner = encoder.init_pipeline(str(model_root), components_manager=text_manager)
            self.conditioner.load_components(dtype=torch.bfloat16)
        generation_manager = ComponentsManager()
        self.managers.append(generation_manager)
        generation_manager.enable_auto_cpu_offload(device=str(self.device), memory_reserve_margin="16GB")
        with torch.cuda.device(self.device):
            torch.cuda.set_device(self.device)
            self.generation = workflow.init_pipeline(str(model_root), components_manager=generation_manager)
            self.generation.load_components(dtype=torch.bfloat16)
        # Tiled VAE passes trade a little speed for a much smaller decode peak; on a
        # card shared with other jobs that difference decides whether it fits.
        for name in ("vae", "audio_vae"):
            decoder = getattr(self.generation, name, None)
            if decoder is not None and hasattr(decoder, "enable_tiling"):
                try:
                    decoder.enable_tiling()
                except Exception:  # tiling is an optimisation, never a reason to fail
                    pass
        self.transformer = generation_manager.get_one(name="transformer_ref")
        self.transformer_device = self._device_of(self.transformer)
        encoder = getattr(self.conditioner, "text_encoder", None)
        self.text_encoder_device = self._device_of(encoder) if encoder is not None else "not loaded"

    @staticmethod
    def _device_of(component) -> str:
        try:
            return str(next(component.parameters()).device)
        except (StopIteration, AttributeError, TypeError):
            return "unknown"

    # -- conditioning

    def encode_pixels(self, pixels):
        from diffusers.modular_pipelines.minimax_h3.encoders import encode_vae_condition

        g = self.generation
        return encode_vae_condition(g.vae, pixels, g.pixel_mean, g.pixel_std, encode_seed=42).to(
            self.device, torch.float32
        )

    def proxy(self, path):
        """The world render, normalised onto the H3 canvas."""
        from diffusers.modular_pipelines.minimax_h3 import MiniMaxH3VideoReference
        from diffusers.modular_pipelines.minimax_h3.before_encoder import MiniMaxH3Ref2VASetupStep

        check_video(path, frames=CLIP_FRAMES)
        g = self.generation
        video = MiniMaxH3VideoReference.from_file(str(path))
        frames = MiniMaxH3Ref2VASetupStep._normalize_video_condition(
            video.frames,
            float(video.fps),
            2**31 - 1,
            g.canvas_multiple,
            min(HEIGHT, WIDTH),
            HEIGHT * WIDTH,
            g.fps,
        )
        if frames.shape != (CLIP_FRAMES, HEIGHT, WIDTH, 3):
            raise ValueError("the normalised proxy does not match the H3 canvas and frame count")
        pixels = torch.from_numpy(frames).to(self.device).permute(3, 0, 1, 2)[None]
        ref = MiniMaxH3VideoReference(frames=frames, fps=float(g.fps), audio=None, sample_rate=None)
        return ref, self.encode_pixels(pixels)

    def image(self, path, short_edge: int | None = None):
        """The photoreal reference still.

        ``short_edge`` overrides the checkpoint's reference resolution. The default
        (2048) is sized for a single reference; every additional reference costs its
        own vision tokens and VAE activation, so the appearance-only references sent
        alongside the boundary frame use a smaller edge to stay inside memory.
        """
        from diffusers.modular_pipelines.minimax_h3 import MiniMaxH3ImageReference

        with Image.open(path) as source:
            image = source.convert("RGB")
        w, h = image.size
        if w > 4 * h or h > 4 * w:
            raise ValueError("image aspect ratio must be within 1:4 and 4:1")
        g = self.generation
        edge = short_edge or int(g.config.get("reference_image_short_edge", 2048))
        scale = edge / min(w, h)
        m = g.canvas_multiple
        size = (max(m, round(w * scale / m) * m), max(m, round(h * scale / m) * m))
        if image.size != size:
            image = image.resize(size, Image.Resampling.LANCZOS)
        pixels = torch.from_numpy(np.array(image)).to(self.device).permute(2, 0, 1)[None, :, None]
        return MiniMaxH3ImageReference(image=image), self.encode_pixels(pixels)

    def reference_rows(self, latent, seed):
        noise = torch.randn(
            latent.shape, generator=torch.Generator(device="cpu").manual_seed(seed), dtype=torch.float32
        ).to(self.device)
        g = self.generation
        noised = g.scheduler.scale_noise(latent, g.keyframe_noise_aug, noise)
        return patchify(noised, g.patch_size)

    def geometry(self, shape):
        from diffusers.modular_pipelines.minimax_h3.modular_pipeline import audio_latent_num_frames

        self.audio_frames = audio_latent_num_frames(CLIP_FRAMES)
        return (*shape[2:], self.audio_frames)

    def condition(self, prompt, refs, latents, rows, geometry):
        from diffusers.modular_pipelines.minimax_h3.encoders import (
            MiniMaxH3Ref2VATextEncoderStep,
            get_qwen3vl_prompt_embeds,
        )
        from diffusers.modular_pipelines.minimax_h3.before_denoise import MiniMaxH3Ref2VAPrepareLayoutStep

        c, g = self.conditioner, self.generation
        block = MiniMaxH3Ref2VATextEncoderStep(video_sample_fps=2.0)
        vision, images, videos, timestamps = block._gather_vision_features(c.processor, refs, c.fps)
        ids, tags = block._build_presentation(
            c.tokenizer, prompt, refs, images, videos, timestamps, text_tag=c.text_tag, video_tag=c.video_tag
        )
        embeds = get_qwen3vl_prompt_embeds(
            c.text_encoder,
            c.processor,
            ids,
            vision,
            text_encoder_layer=c.text_encoder_layer,
            device=c._execution_device,
            dtype=c.text_encoder.dtype,
        )
        packed = MiniMaxH3Ref2VAPrepareLayoutStep.build_ref2va_packed_sequence(
            torch.tensor(tags, dtype=torch.long),
            refs,
            latents,
            [],
            *geometry,
            g.patch_size,
            g.audio_channels,
            g.audio_tag,
            g.video_tag,
        )
        positions, token_tags, video_indices, audio_indices, text_indices, nv, na = packed
        if na or nv != rows.shape[0]:
            raise ValueError("reference rows and packed layout disagree")
        layout = dict(
            position_ids=positions,
            token_tags=token_tags,
            video_indices=video_indices,
            audio_indices=audio_indices,
            text_indices=text_indices,
        )
        return Condition(embeds.to(self.device), {k: v.to(self.device) for k, v in layout.items()}, rows)

    def predict(self, condition, video, audio, video_t, audio_t):
        from diffusers.modular_pipelines.minimax_h3.before_denoise import MiniMaxH3SetTimestepsStep

        layout, count = condition.layout, condition.rows.shape[0]
        timesteps, indices = MiniMaxH3SetTimestepsStep.build_row_timesteps(
            layout["video_indices"],
            layout["audio_indices"],
            count,
            0,
            layout["text_indices"].numel(),
            video_t,
            audio_t,
            max(video_t, self.generation.keyframe_noise_aug),
            1.0,
        )
        packed = torch.cat([condition.rows, video])
        if (
            packed.shape[0] != layout["video_indices"].numel()
            or audio.shape[0] != layout["audio_indices"].numel()
        ):
            raise ValueError("model inputs and packed layout disagree")
        vp, ap = self.transformer(
            hidden_states=packed[None],
            audio_hidden_states=audio[None],
            encoder_hidden_states=condition.embeds,
            timestep=timesteps.to(self.device),
            timestep_indices=indices.to(self.device),
            **layout,
            return_dict=False,
        )
        return vp[0, count:].float(), ap[0].float()

    def decode(self, video, audio):
        g = self.generation
        mean = torch.tensor(g.vae.config.latents_mean, device=self.device).view(1, -1, 1, 1, 1)
        std = torch.tensor(g.vae.config.latents_std, device=self.device).view(1, -1, 1, 1, 1)
        with torch.autocast(
            device_type=self.device.type, dtype=torch.float16, enabled=self.device.type == "cuda"
        ):
            frames = g.vae.decode(video * std + mean, return_dict=False)[0]
        pixel_mean = torch.tensor(g.pixel_mean, device=self.device).view(1, -1, 1, 1, 1)
        pixel_std = torch.tensor(g.pixel_std, device=self.device).view(1, -1, 1, 1, 1)
        frames = g.video_processor.postprocess_video(
            (frames.float() * pixel_std + pixel_mean).clamp(0, 1), output_type="pil"
        )[0]
        audio = audio.reshape(g.audio_channels, self.audio_frames, -1).permute(0, 2, 1).contiguous()
        mean = torch.tensor(g.audio_vae.config.latents_mean, device=self.device).view(1, -1, 1)
        std = torch.tensor(g.audio_vae.config.latents_std, device=self.device).view(1, -1, 1)
        audio = g.audio_vae.decode(audio * std + mean, return_dict=False)[0]
        return frames, audio.float().permute(1, 0, 2)[0].contiguous()

    def encode(self, frames, sound, path: Path):
        from diffusers.utils.export_utils import encode_video

        path.parent.mkdir(parents=True, exist_ok=True)
        encode_video(
            frames,
            fps=FPS,
            output_path=str(path),
            audio=sound,
            audio_sample_rate=int(self.generation.audio_sampling_rate),
        )

    def style_reference(self) -> str:
        return "style_reference_guidance: " + STYLE_REFERENCE

    def release_text_encoder(self):
        """Free the text tower once both conditions are encoded (single-GPU setups)."""
        self.managers[0].disable_auto_cpu_offload()
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def close(self):
        for manager in self.managers:
            manager.disable_auto_cpu_offload()
        # Loading can fail before all three components have been attached.
        for name in ("transformer", "conditioner", "generation"):
            if hasattr(self, name):
                delattr(self, name)
        for manager in self.managers:
            for identifier in list(manager.get_ids()):
                manager.remove(identifier)
        gc.collect()


__all__ = ["H3", "STYLE_REFERENCE", "advance", "patchify", "stream_seed", "unpatchify"]
