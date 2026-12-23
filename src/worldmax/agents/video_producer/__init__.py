"""The video producer: proxy + reference → clip, then the film."""

from .agent import STAGE, VideoWorker, assemble, prompt_for, run

__all__ = ["STAGE", "VideoWorker", "assemble", "prompt_for", "run"]
