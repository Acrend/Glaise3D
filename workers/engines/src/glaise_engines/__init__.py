"""Installs the engines of the Glaise3D workers on a machine without Docker (ADR 0063).

Standard library only: it runs before any environment exists, with a Python that uv brings.
The control plane runs it as `python -m glaise_engines`; see `__main__.py`.
"""
