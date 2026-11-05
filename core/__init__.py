"""Shared infrastructure for every agent: settings, LLM/image/video clients, ffmpeg.

Nothing here knows about a specific stage. Agent directories import from ``core``
only; they never import each other.
"""
