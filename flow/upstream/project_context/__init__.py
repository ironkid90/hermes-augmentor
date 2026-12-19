
"""Project Context: independent API and native Hermes entry point."""
from .core import run
from .native import register

__all__ = ['run', 'register']
