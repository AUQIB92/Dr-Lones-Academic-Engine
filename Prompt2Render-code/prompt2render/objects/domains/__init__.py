"""Domain-organized semantic object adapters.

Each sibling module registers a handful of :class:`~prompt2render.objects.base.ObjectAdapter`
subclasses via ``registry.register(...)`` at import time. Modules are
imported lazily by ``registry._ensure_domains_loaded()`` -- import this
package directly only if you need every domain eagerly loaded (e.g. tests).
"""
