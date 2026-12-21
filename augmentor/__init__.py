"""Unified Hermes Augmentor native plugin entrypoint."""

__version__ = "2.0.0"


def register(ctx):
    from .native import register as _register

    return _register(ctx)


__all__ = ["register"]
