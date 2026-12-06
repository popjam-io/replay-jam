"""Session replay analysis that needs no POPJAM infrastructure."""

from .events import ReplayFormatError, build_timeline, load_replay

__all__ = [
    "ReplayFormatError",
    "ReviewConfig",
    "ReviewError",
    "SightCheckError",
    "build_timeline",
    "load_replay",
    "review_session",
]


def __getattr__(name: str):
    # Capture and playback remain usable without importing model providers.
    if name in {"ReviewConfig", "ReviewError", "SightCheckError", "review_session"}:
        from . import engine

        return getattr(engine, name)
    raise AttributeError(name)
