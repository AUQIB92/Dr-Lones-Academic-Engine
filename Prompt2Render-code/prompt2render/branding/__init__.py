"""Pipeline-level channel branding: the outro scene, the watermark source
scene, and the one-time asset render driver.

Nothing under this package is imported by the hot per-video build path --
``finish.py`` only ever reads the bundled output files under
``prompt2render/assets/brand/`` (see ``render_assets.py``'s module
docstring). This package exists purely to (re)produce those files.
"""
