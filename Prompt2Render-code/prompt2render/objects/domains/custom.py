"""Extension point for user/project-specific semantic objects.

This module registers nothing by default. To add your own semantic object
(without touching the built-in domain modules), either:

1. Add an ``ObjectAdapter`` subclass here, decorated with
   ``@register("YourName", domain="custom", ...)`` -- see any adapter in
   ``objects/domains/core.py`` for the minimal shape, or
2. Register from your own module by calling
   ``prompt2render.objects.register(...)`` directly and importing that
   module before ``build_object`` is first used.

See docs/EXTENSIBILITY.md's "Adding a new semantic object" walkthrough
(worked example: ``GravitationalLens``) for the full contract.
"""
from __future__ import annotations
