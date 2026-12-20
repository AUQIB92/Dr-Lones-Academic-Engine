"""Procedural visual capabilities, organized by domain.

Each module here registers callables via
``visual_registry.adapters.procedural.register_capability`` at import time.
Imported lazily by ``adapters/procedural.py:_ensure_domains_loaded()`` --
importing this package itself does nothing.
"""
