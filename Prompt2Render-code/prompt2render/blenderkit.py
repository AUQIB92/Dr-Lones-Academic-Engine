"""Drawing primitives for Blender scenes, executed *inside* Blender.

Why this exists: the same reason ``scenekit.py`` exists for matplotlib. A raw
``bpy`` surface is enormous and easy to misuse from generated code, so a model
is pointed at this small kit instead -- cubes, spheres, arrows, axes, text,
one camera, one light rig, one keyframe call. Everything a realistic
educational section needs to *exist* on screen, nothing it does not.

This module is imported by a generated script running under
``blender -b -P script.py``, NOT by the Prompt2Render process. It therefore
must never import anything from ``prompt2render`` (that package pulls numpy,
matplotlib and friends, which Blender's bundled interpreter may not have) and
must never raise: a single failure in one object should cost that object, not
the frame. Every operation records a message on ``Scene.errors`` and returns,
so one bad parameter degrades to "that part is missing" while the rest of the
scene still renders and the harness still gets a usable, captionable clip.

Coordinates are metres in Blender's right-handed Z-up world, with the camera
looking down -Y by convention here. Keep objects within roughly +/-8 units of
the origin and the default camera will frame them.
"""
from __future__ import annotations

import math

import bpy

#: Default-object names removed from a factory-startup scene.
_DEFAULTS = ("Cube", "Camera", "Light")

#: A dark neutral studio backdrop; light geometry reads better against it.
BACKGROUND = (0.016, 0.018, 0.024, 1.0)

#: Consistent palette so independently-generated sections look related.
COLORS = {
    "subject": (0.16, 0.45, 0.95, 1.0),
    "secondary": (0.30, 0.80, 0.55, 1.0),
    "accent": (1.00, 0.72, 0.20, 1.0),
    "warning": (0.94, 0.28, 0.24, 1.0),
    "neutral": (0.72, 0.74, 0.78, 1.0),
    "metal": (0.55, 0.57, 0.60, 1.0),
    "text": (0.92, 0.94, 0.97, 1.0),
}

_PRIMITIVES = ("cube", "sphere", "cylinder", "cone", "plane", "torus",
               "circle", "grid")


def _action_fcurves(action) -> list:
    """Every fcurve on an action, across Blender's slotted-action layouts.

    Blender 4.4 replaced the flat ``action.fcurves`` with
    ``action.layers[*].strips[*].channelbags[*].fcurves``; Blender 5 removed
    the flat attribute outright, raising ``AttributeError: 'Action' object has
    no attribute 'fcurves'``. Both callers here swallowed that exception, so
    interpolation silently stayed at its default on 5.x. Read both layouts.
    """
    if action is None:
        return []

    flat = getattr(action, "fcurves", None)
    if flat is not None:
        return list(flat)

    found: list = []
    for layer in getattr(action, "layers", []) or []:
        for strip in getattr(layer, "strips", []) or []:
            for bag in getattr(strip, "channelbags", []) or []:
                found.extend(getattr(bag, "fcurves", []) or [])
    return found


class Scene:
    """A Blender scene built from primitives, with accumulated error notes.

    Constructed by generated scripts as the first statement; every later call
    is a method on it. ``errors`` is read back by the render driver and
    reported to the harness, so a partially-failed scene is visible rather
    than silently wrong.
    """

    def __init__(self, width=1920, height=1080, fps=30, duration=5.0,
                 engine="cycles", samples=32, device="cpu",
                 transparent=False, background=None, name="P2R"):
        self.errors: list[str] = []
        self.width = int(width)
        self.height = int(height)
        self.fps = max(1, int(round(fps)))
        self.duration = max(0.1, float(duration))
        self.frames = max(1, int(round(self.duration * self.fps)))
        self.transparent = bool(transparent)

        self._wipe()
        self.scene = bpy.context.scene
        self.scene.name = name
        self.scene.render.resolution_x = self.width
        self.scene.render.resolution_y = self.height
        self.scene.render.resolution_percentage = 100
        # fps_base of 1.0 keeps frame math exact; Blender's default 100/1
        # fractional base would drift the last frame.
        self.scene.render.fps_base = 1.0
        self.scene.render.fps = self.fps
        self.scene.frame_start = 1
        self.scene.frame_end = self.frames
        self.scene.render.image_settings.file_format = "PNG"
        self.scene.render.image_settings.color_mode = "RGBA" if transparent else "RGB"
        self.scene.render.film_transparent = transparent
        self.scene.render.use_persistent_data = True

        self._configure_engine(engine, samples, device)
        self.world(background if background is not None else BACKGROUND)

        #: name -> object, so a repair pass can find what a label refers to.
        self.objects: dict[str, bpy.types.Object] = {}

        #: Root of the composite currently being assembled; `_part` parents to
        #: it so a transform on the root moves the whole assembly.
        self._composite_root: bpy.types.Object | None = None

    # -------------------------------------------------------------- setup --

    def _wipe(self) -> None:
        """Remove factory objects and orphan data so renders are reproducible.

        ``--factory-startup`` still gives a default Cube/Camera/Light; leaving
        them in makes an accidental extra object a real, visible bug.
        """
        for name in _DEFAULTS:
            obj = bpy.data.objects.get(name)
            if obj is not None:
                try:
                    bpy.data.objects.remove(obj, do_unlink=True)
                except Exception as exc:  # pragma: no cover - defensive
                    pass
        for block in (bpy.data.meshes, bpy.data.curves, bpy.data.materials,
                      bpy.data.lights, bpy.data.cameras):
            for orphan in [b for b in block if b.users == 0]:
                try:
                    block.remove(orphan)
                except Exception:  # pragma: no cover - defensive
                    pass

    def _configure_engine(self, engine, samples, device) -> None:
        """Select the render engine, samples and compute device.

        Cycles is the default because it is the only engine guaranteed to work
        with no display server; EEVEE needs a live GPU/OpenGL context and can
        fail deep in a driver on a headless box.

        Assignment is tried rather than the engine list enumerated: Blender
        raises for an engine this build cannot provide, and the collection's
        item attributes have changed between releases, so a name test would be
        less reliable than the error.
        """
        engine = str(engine or "cycles").strip().lower()
        want = {"cycles": "CYCLES", "eevee": "BLENDER_EEVEE_NEXT",
                "workbench": "BLENDER_WORKBENCH"}.get(engine, "CYCLES")
        try:
            self.scene.render.engine = want
        except Exception:
            # 4.1 renamed EEVEE; try the other spelling before giving up.
            alt = {"BLENDER_EEVEE_NEXT": "BLENDER_EEVEE",
                   "BLENDER_EEVEE": "BLENDER_EEVEE_NEXT"}.get(want)
            try:
                self.scene.render.engine = alt or "CYCLES"
                want = alt or "CYCLES"
                if engine != "workbench" and alt is None:
                    self.errors.append(
                        f"engine {engine!r} unavailable in this Blender build; "
                        "using cycles")
            except Exception as exc:
                self.errors.append(f"could not set render engine: {exc}")
                return

        if want != "CYCLES":
            return
        try:
            self.scene.cycles.samples = max(1, int(samples))
        except Exception as exc:
            self.errors.append(f"could not set cycles samples: {exc}")
        try:
            self.scene.cycles.use_denoising = True
        except Exception:  # pragma: no cover - optional feature
            pass
        if str(device or "cpu").strip().lower() == "gpu":
            self._enable_gpu()

    def _enable_gpu(self) -> bool:
        """Ask Cycles for a real compute device; stay on CPU if there is none.

        ``scene.cycles.device = "GPU"`` alone does nothing: Cycles only sees
        devices the add-on preferences have enabled, so the backend must be
        chosen and the device list refreshed first.
        """
        try:
            addon = bpy.context.preferences.addons.get("cycles")
            prefs = addon.preferences if addon else None
            if prefs is None:
                self.errors.append("cycles add-on preferences unavailable; "
                                   "rendering on CPU")
                return False
            enabled = 0
            for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
                try:
                    prefs.compute_device_type = backend
                    devices = prefs.get_devices_for_type(backend)
                except Exception:
                    continue
                if not devices:
                    continue
                for dev in devices:
                    dev.use = True
                enabled = len(devices)
                break
            if not enabled:
                prefs.compute_device_type = "NONE"
                self.errors.append("no Cycles GPU device found; rendering on CPU")
                return False
            self.scene.cycles.device = "GPU"
            return True
        except Exception as exc:
            self.errors.append(f"GPU setup failed: {exc}; rendering on CPU")
            return False

    def _note(self, message: str) -> None:
        self.errors.append(message)

    def _remember(self, obj, name) -> bpy.types.Object:
        if name:
            obj.name = str(name)
            self.objects[str(name)] = obj
            # The most recent *named* object is the root a composite builder is
            # assembling; `_part` parents its sub-objects to it (see there).
            self._composite_root = obj
        return obj

    def _attach(self, parent, child):
        """Parent ``child`` to ``parent``, keeping its world placement.

        Without this a composite -- a nine-row mainframe, a motherboard with
        its socket, RAM and slots -- is dozens of *independent* scene objects
        that merely happen to sit in the right place. Any transform the render
        driver applies to the named object (a ``reveal`` growing it in, a
        ``spin``) then moves only the housing: measured on the RWA section, a
        mainframe's 36 light panels stayed at full size and visible from frame
        1 while the cabinet itself was still scaled to 0.01.
        """
        if parent is None or child is None or parent is child:
            return child
        try:
            child.parent = parent
            child.matrix_parent_inverse = parent.matrix_world.inverted()
        except Exception as exc:  # pragma: no cover - defensive
            self._note(f"could not parent {child.name} to {parent.name}: {exc}")
        return child

    # ---------------------------------------------------------- geometry --

    def add_primitive(self, kind, name=None, location=(0, 0, 0),
                      rotation=(0, 0, 0), scale=(1, 1, 1), radius=1.0,
                      depth=2.0, size=None, **kwargs):
        """Add one primitive mesh. Returns the object, or None (recorded)."""
        kind = str(kind or "").strip().lower()
        loc = tuple(float(v) for v in location)
        try:
            if kind == "cube":
                obj = _op_object("bpy.ops.mesh.primitive_cube_add",
                          size=float(size) if size else 2.0, location=loc)
            elif kind == "sphere":
                obj = _op_object("bpy.ops.mesh.primitive_uv_sphere_add",
                          radius=float(radius), location=loc,
                          segments=int(kwargs.get("segments", 32)),
                          ring_count=int(kwargs.get("ring_count", 16)))
            elif kind == "cylinder":
                obj = _op_object("bpy.ops.mesh.primitive_cylinder_add",
                          radius=float(radius), depth=float(depth), location=loc,
                          vertices=int(kwargs.get("vertices", 48)))
            elif kind == "cone":
                obj = _op_object("bpy.ops.mesh.primitive_cone_add",
                          radius1=float(kwargs.get("radius_bottom", radius)),
                          radius2=float(kwargs.get("radius_top", 0.1)),
                          depth=float(depth), location=loc,
                          vertices=int(kwargs.get("vertices", 48)))
            elif kind == "plane":
                obj = _op_object("bpy.ops.mesh.primitive_plane_add",
                          size=float(size) if size else 2.0, location=loc)
            elif kind == "torus":
                obj = _op_object("bpy.ops.mesh.primitive_torus_add",
                          major_radius=float(kwargs.get("major_radius", 1.5)),
                          minor_radius=float(kwargs.get("minor_radius", 0.3)),
                          location=loc,
                          major_segments=int(kwargs.get("major_segments", 48)),
                          minor_segments=int(kwargs.get("minor_segments", 12)))
            elif kind == "circle":
                obj = _op_object("bpy.ops.mesh.primitive_circle_add",
                          radius=float(radius), location=loc,
                          fill=bool(kwargs.get("fill", True)),
                          vertices=int(kwargs.get("vertices", 64)))
            elif kind == "grid":
                obj = _op_object("bpy.ops.mesh.primitive_grid_add",
                          x_subdivisions=int(kwargs.get("subdivisions", 10)),
                          y_subdivisions=int(kwargs.get("subdivisions", 10)),
                          size=float(size) if size else 10.0, location=loc)
            elif kind == "gear":
                return self._build_gear(
                    name=name, location=loc,
                    teeth=int(kwargs.get("teeth", 12)),
                    outer=float(kwargs.get("outer", 1.0)),
                    root=float(kwargs.get("root", 0.78)),
                    hub=float(kwargs.get("hub", 0.26)),
                    thickness=float(kwargs.get("thickness", 0.34)))
            elif kind == "chip":
                return self._build_chip(
                    name=name, location=loc,
                    width=float(kwargs.get("width", 1.7)),
                    depth=float(kwargs.get("depth", 1.7)),
                    thickness=float(kwargs.get("thickness", 0.24)),
                    lid=float(kwargs.get("lid", 1.05)))
            elif kind == "transistor":
                return self._build_transistor(
                    name=name, location=loc,
                    radius=float(radius),
                    height=float(kwargs.get("height", 0.62)),
                    legs=int(kwargs.get("legs", 3)))
            elif kind == "ram":
                return self._build_ram(
                    name=name, location=loc,
                    length=float(kwargs.get("length", 2.7)),
                    depth=float(kwargs.get("depth", 0.5)),
                    thickness=float(kwargs.get("thickness", 0.09)),
                    chips=int(kwargs.get("chips", 8)))
            elif kind == "laptop":
                return self._build_laptop(
                    name=name, location=loc,
                    width=float(kwargs.get("width", 2.0)),
                    depth=float(kwargs.get("depth", 1.3)),
                    thickness=float(kwargs.get("thickness", 0.12)),
                    lid=float(kwargs.get("lid", 1.25)))
            elif kind == "mainframe":
                return self._build_mainframe(
                    name=name, location=loc,
                    width=float(kwargs.get("width", 1.6)),
                    depth=float(kwargs.get("depth", 1.2)),
                    height=float(kwargs.get("height", 3.2)),
                    rows=int(kwargs.get("rows", 9)))
            elif kind == "motherboard":
                return self._build_motherboard(
                    name=name, location=loc,
                    width=float(kwargs.get("width", 3.4)),
                    depth=float(kwargs.get("depth", 2.6)),
                    thickness=float(kwargs.get("thickness", 0.10)))
            elif kind == "supercomputer":
                return self._build_supercomputer(
                    name=name, location=loc,
                    width=float(kwargs.get("width", 1.4)),
                    depth=float(kwargs.get("depth", 1.4)),
                    height=float(kwargs.get("height", 2.8)),
                    nodes=int(kwargs.get("nodes", 10)))
            elif kind == "star":
                return self._build_star(
                    name=name, location=loc,
                    points=int(kwargs.get("points", 5)),
                    outer=float(kwargs.get("outer", 1.4)),
                    inner=float(kwargs.get("inner", 0.6)),
                    thickness=float(kwargs.get("thickness", 0.8)),
                    inset=float(kwargs.get("inset", 0.72)))
            elif kind == "sun":
                return self._build_sun(
                    name=name, location=loc,
                    radius=float(radius),
                    rays=int(kwargs.get("rays", 16)),
                    ray_length=float(kwargs.get("ray_length", 0.7)))
            else:
                self._note(f"unknown primitive {kind!r}")
                return None
        except Exception as exc:
            self._note(f"failed to add {kind}: {exc}")
            return None

        if obj is None:
            self._note(f"primitive {kind!r} was not created")
            return None
        obj = self._remember(obj, name)
        for axis, value in zip("XYZ", rotation):
            setattr(obj.rotation_euler, axis.lower(), float(value))
        for axis, value in zip("XYZ", scale):
            setattr(obj.scale, axis.lower(), float(value))
        return obj

    def add_mesh(self, name, vertices, faces=None, edges=None):
        """Add an arbitrary mesh from vertices/faces (generated geometry).

        Lets a scene express a shape no primitive covers -- a molecule shell,
        a bracket, a wave surface -- without hand-writing bmesh code.
        """
        try:
            mesh = bpy.data.meshes.new(str(name or "mesh"))
            mesh.from_pydata([tuple(v) for v in vertices],
                             [tuple(e) for e in (edges or [])],
                             [tuple(f) for f in (faces or [])])
            mesh.validate()
            obj = bpy.data.objects.new(str(name or "mesh"), mesh)
            bpy.context.scene.collection.objects.link(obj)
            return self._remember(obj, name)
        except Exception as exc:
            self._note(f"failed to build mesh {name!r}: {exc}")
            return None

    def add_gltf(self, path, name=None):
        """Import a glTF/GLB model as scene geometry (fetched assets).

        A generated asset arrives as a model file; the import creates a
        hierarchy whose meshes are parented under empties, which our
        framing pass would skip. We unwrap: every imported mesh keeps its
        world transform but hangs off the scene root, so frame_all and
        fit_camera treat it exactly like generated geometry. Returns the
        first imported object, or None (recorded).
        """
        try:
            before = set(bpy.data.objects)
            bpy.ops.import_scene.gltf(filepath=str(path))
            new = [o for o in bpy.data.objects if o not in before]
        except Exception as exc:
            self._note(f"failed to import gltf {str(path)[:120]!r}: {exc}")
            return None
        meshes = [o for o in new if o.type in {"MESH", "CURVE"}]
        if not meshes:
            self._note(f"gltf import produced no meshes: {str(path)[:120]!r}")
            return None
        for obj in meshes:
            if obj.parent is not None:
                world = obj.matrix_world.copy()
                obj.parent = None
                obj.matrix_world = world
        first = meshes[0]
        if name:
            # Only the primary object is named; siblings keep import names.
            try:
                first.name = str(name)
            except Exception:
                pass
        return self._remember(first, name)

    def _build_gear(self, name=None, location=(0, 0, 0), teeth=12, outer=1.0,
                    root=0.78, hub=0.26, thickness=0.34):
        """A toothed wheel, built from a profile rather than an add-on.

        ``gear`` mapped to a torus, which rendered a donut wherever a
        mechanism was the subject: teeth are what make a gear a gear. The
        extra-meshes add-on that once provided ``primitive_gear_add`` is no
        longer shipped with Blender, so the profile is built directly.
        """
        try:
            count = max(4, int(teeth))
            step = 2.0 * math.pi / count
            outer = float(outer)
            root = min(float(root), outer)
            profile = []
            for index in range(count):
                base = index * step
                for fraction, radius in ((0.00, root), (0.16, outer),
                                         (0.34, outer), (0.50, root)):
                    angle = base + fraction * step
                    profile.append((radius * math.cos(angle),
                                    radius * math.sin(angle)))
            half = max(0.01, float(thickness)) / 2.0
            verts = ([(x, y, -half) for x, y in profile]
                     + [(x, y, half) for x, y in profile])
            n = len(profile)
            faces = []
            for index in range(n):
                nxt = (index + 1) % n
                faces.append((index, nxt, nxt + n, index + n))
            bottom = len(verts)
            verts.append((0.0, 0.0, -half))
            top = len(verts)
            verts.append((0.0, 0.0, half))
            for index in range(n):
                nxt = (index + 1) % n
                faces.append((bottom, nxt, index))
                faces.append((top, index + n, nxt + n))

            mesh = bpy.data.meshes.new(str(name or "gear"))
            mesh.from_pydata(verts, [], faces)
            mesh.validate(verbose=False)
            # Cap fans can end up inverted depending on tooth count; Cycles
            # shades a back-facing normal wrongly, so let bmesh settle it.
            try:
                import bmesh
                bm = bmesh.new()
                bm.from_mesh(mesh)
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                bm.to_mesh(mesh)
                bm.free()
            except Exception:  # pragma: no cover - cosmetic, mesh still valid
                pass
            mesh.update()
            obj = bpy.data.objects.new(str(name or "gear"), mesh)
            obj.location = tuple(float(v) for v in location)
            bpy.context.scene.collection.objects.link(obj)
            return self._remember(obj, name)
        except Exception as exc:
            self._note(f"failed to build gear: {exc}")
            return None

    def _lock_material(self, obj) -> None:
        """Mark a builder's primary object so the driver keeps its materials.

        Multi-part shapes (a CPU's dark substrate + metal lid, a RAM stick's
        green PCB + black chips + gold fingers) assign their own realistic
        materials per part. Without this flag the driver would repaint the
        returned object with the planner's single flat colour, flattening the
        very detail the shape exists to show.
        """
        try:
            obj["p2r_material_locked"] = True
        except Exception:  # noqa: BLE001 -- cosmetic only
            pass

    def _part(self, kind, location, size, rotation=(0.0, 0.0, 0.0)):
        """One sub-object of a composite shape, parented to its root object."""
        made = None
        if kind == "cube":
            made = self.add_primitive("cube", location=location, size=1.0,
                                      scale=list(size), rotation=rotation)
        elif kind == "cylinder":
            radius, depth = size
            made = self.add_primitive("cylinder", location=location,
                                      radius=radius, depth=depth)
            if made is not None:
                for axis, value in zip("XYZ", rotation):
                    setattr(made.rotation_euler, axis.lower(), float(value))
        else:
            self._note(f"unknown part kind {kind!r}")
            return None
        # Bind the part to the composite root so a transform applied to the
        # root carries the whole object, not just its housing.
        return self._attach(getattr(self, "_composite_root", None), made)

    def _build_chip(self, name=None, location=(0, 0, 0), width=1.7,
                    depth=1.7, thickness=0.24, lid=1.05):
        """A packaged processor, not a bare cube.

        Dark substrate, a raised metallic heat spreader (the part people
        actually recognise), an orientation dot and a gold contact plate
        underneath. Recognisable from the near-isometric view the object
        stills use, unlike the flat scaled cube it replaced.
        """
        loc = tuple(float(v) for v in location)
        body_mat = {"color": (0.10, 0.11, 0.13, 1.0), "metallic": 0.2,
                    "roughness": 0.55}
        lid_mat = {"color": (0.76, 0.79, 0.84, 1.0), "metallic": 0.9,
                   "roughness": 0.22}
        gold_mat = {"color": (0.84, 0.66, 0.24, 1.0), "metallic": 1.0,
                    "roughness": 0.3}
        body = self.add_primitive("cube", name=name, location=loc, size=1.0,
                                  scale=[width, depth, thickness])
        if body is None:
            return None
        self.set_material(body, **body_mat)
        self._lock_material(body)

        top = loc[2] + thickness / 2.0
        lid_h = 0.10
        lid_obj = self._part("cube", (loc[0], loc[1], top + lid_h / 2.0),
                             (lid, lid, lid_h))
        self.set_material(lid_obj, **lid_mat)

        dot = self._part("cylinder",
                         (loc[0] + width * 0.40, loc[1] - depth * 0.40,
                          top + 0.02), (0.05, 0.05))
        self.set_material(dot, **gold_mat)

        plate = self._part("cube",
                           (loc[0], loc[1], loc[2] - thickness / 2.0 - 0.03),
                           (width * 0.9, depth * 0.9, 0.06))
        self.set_material(plate, **gold_mat)
        return body

    def _build_transistor(self, name=None, location=(0, 0, 0), radius=0.45,
                          height=0.72, legs=3):
        """A discrete transistor, not a bare cube.

        A D-shaped dark plastic package (flat, labelled face toward the
        camera) with the three metal leads below it -- the shape a textbook
        draws when it teaches a transistor as a switch. The anonymous cube
        this replaces taught nothing about a transistor at all.
        """
        loc = tuple(float(v) for v in location)
        body_mat = {"color": (0.05, 0.05, 0.06, 1.0), "metallic": 0.05,
                    "roughness": 0.35}
        # Not fully metallic: 1.0 renders near-black without an HDRI to
        # reflect, so the leads would vanish against the dark package.
        leg_mat = {"color": (0.82, 0.84, 0.88, 1.0), "metallic": 0.6,
                   "roughness": 0.3}

        r = max(0.12, float(radius))
        h = max(0.12, float(height))
        half = h / 2.0
        # D cross-section: a semicircle bulging toward +Y plus the flat face
        # chord along X at y=0, which faces the default -Y camera.
        steps = 24
        profile = []
        for i in range(steps + 1):
            angle = math.pi * i / steps
            profile.append((r * math.cos(angle), r * math.sin(angle)))
        n = len(profile)
        verts = ([(loc[0] + x, loc[1] + y, loc[2] - half)
                  for x, y in profile]
                 + [(loc[0] + x, loc[1] + y, loc[2] + half)
                    for x, y in profile])
        faces = []
        for i in range(n):
            j = (i + 1) % n
            faces.append((i, j, j + n, i + n))
        bottom = len(verts)
        verts.append((loc[0], loc[1], loc[2] - half))
        top = len(verts)
        verts.append((loc[0], loc[1], loc[2] + half))
        for i in range(n):
            j = (i + 1) % n
            faces.append((bottom, j, i))
            faces.append((top, i + n, j + n))

        body = self.add_mesh(name, verts, faces)
        if body is None:
            return None
        # Fan-capped ends can end up inverted; let bmesh settle the normals so
        # Cycles does not shade a back-facing face black.
        try:
            import bmesh
            bm = bmesh.new()
            bm.from_mesh(body.data)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(body.data)
            bm.free()
            body.data.update()
        except Exception:  # pragma: no cover - cosmetic
            pass
        self.set_material(body, **body_mat)
        self._lock_material(body)

        # Three leads below the flat face, evenly spaced along X and hung just
        # forward of it so the silhouette reads as body + legs.
        count = max(1, int(legs))
        leg_len = h * 0.5
        leg_r = r * 0.09
        span = r * 0.95
        top_z = loc[2] - half
        for index in range(count):
            frac = index / (count - 1) if count > 1 else 0.5
            x = loc[0] - span / 2.0 + frac * span
            leg = self.add_primitive(
                "cylinder", location=(x, loc[1] - r * 0.05,
                                      top_z - leg_len / 2.0),
                radius=leg_r, depth=leg_len)
            self.set_material(leg, **leg_mat)
        return body

    def _build_ram(self, name=None, location=(0, 0, 0), length=2.7,
                   depth=0.5, thickness=0.09, chips=8):
        """A memory module, not a bare box.

        Green PCB carrying a row of black DRAM packages and a gold edge
        connector (with the keying notch left open), which is what makes a
        RAM stick read as RAM from the three-quarter view.
        """
        loc = tuple(float(v) for v in location)
        pcb_mat = {"color": (0.04, 0.22, 0.12, 1.0), "metallic": 0.0,
                   "roughness": 0.55}
        chip_mat = {"color": (0.03, 0.03, 0.04, 1.0), "metallic": 0.15,
                    "roughness": 0.4}
        gold_mat = {"color": (0.85, 0.67, 0.24, 1.0), "metallic": 1.0,
                    "roughness": 0.28}

        pcb = self.add_primitive("cube", name=name, location=loc, size=1.0,
                                 scale=[length, depth, thickness])
        if pcb is None:
            return None
        self.set_material(pcb, **pcb_mat)
        self._lock_material(pcb)

        top = loc[2] + thickness / 2.0
        count = max(1, int(chips))
        chip_h = 0.11
        span = length * 0.84
        for index in range(count):
            frac = index / (count - 1) if count > 1 else 0.5
            x = loc[0] - span / 2.0 + frac * span
            part = self._part("cube", (x, loc[1], top + chip_h / 2.0),
                              (0.22, depth * 0.6, chip_h))
            self.set_material(part, **chip_mat)

        finger_count = 24
        notch = finger_count // 2
        finger_span = length * 0.92
        for index in range(finger_count):
            if index == notch:
                continue
            frac = index / (finger_count - 1)
            x = loc[0] - finger_span / 2.0 + frac * finger_span
            part = self._part("cube",
                              (x, loc[1] - depth * 0.5, loc[2]),
                              (0.03, depth * 0.3, 0.07))
            self.set_material(part, **gold_mat)
        return pcb

    def _build_laptop(self, name=None, location=(0, 0, 0), width=2.0,
                      depth=1.3, thickness=0.12, lid=1.25):
        """An open laptop: keyboard deck, upright screen, lit display."""
        loc = tuple(float(v) for v in location)
        body = {"color": (0.16, 0.17, 0.19, 1.0), "metallic": 0.5,
                "roughness": 0.4}
        deck = {"color": (0.09, 0.10, 0.11, 1.0), "metallic": 0.3,
                "roughness": 0.6}
        disp = {"color": (0.10, 0.45, 0.68, 1.0), "metallic": 0.0,
                "roughness": 0.2, "emission": 0.6}
        base = self.add_primitive("cube", name=name, location=loc, size=1.0,
                                  scale=[width, depth, thickness])
        if base is None:
            return None
        self.set_material(base, **body)
        self._lock_material(base)
        top = loc[2] + thickness / 2.0
        kb = self._part("cube", (loc[0], loc[1] - depth * 0.02, top + 0.01),
                        (width * 0.9, depth * 0.78, 0.02))
        self.set_material(kb, **deck)
        hinge_y = loc[1] + depth / 2.0 - 0.03
        lean = math.radians(-12)
        screen = self._part("cube", (loc[0], hinge_y, top + lid / 2.0),
                            (width, 0.06, lid), rotation=(lean, 0.0, 0.0))
        self.set_material(screen, **body)
        display = self._part("cube", (loc[0], hinge_y - 0.05, top + lid / 2.0),
                             (width * 0.9, 0.02, lid * 0.82),
                             rotation=(lean, 0.0, 0.0))
        self.set_material(display, **disp)
        return base

    def _build_mainframe(self, name=None, location=(0, 0, 0), width=1.6,
                         depth=1.2, height=3.2, rows=9):
        """An enterprise mainframe cabinet: dark housing, rows of panel lights."""
        loc = tuple(float(v) for v in location)
        cab = {"color": (0.13, 0.14, 0.16, 1.0), "metallic": 0.55,
               "roughness": 0.42}
        lights = [(0.20, 0.85, 0.35, 1.0), (0.95, 0.72, 0.20, 1.0),
                  (0.25, 0.65, 0.95, 1.0)]
        box = self.add_primitive("cube", name=name,
                                 location=(loc[0], loc[1], loc[2] + height / 2.0),
                                 size=1.0, scale=[width, depth, height])
        if box is None:
            return None
        self.set_material(box, **cab)
        self._lock_material(box)
        front = loc[1] - depth / 2.0 - 0.006
        n = max(3, int(rows))
        for i in range(n):
            z = loc[2] + height * (i + 0.5) / n
            for j in range(4):
                x = loc[0] - width * 0.36 + j * (width * 0.72 / 3.0)
                part = self._part("cube", (x, front, z),
                                  (width * 0.09, 0.02, 0.05))
                self.set_material(part, color=lights[(i + j) % 3],
                                  metallic=0.0, roughness=0.3, emission=0.9)
        return box

    def _build_motherboard(self, name=None, location=(0, 0, 0), width=3.4,
                           depth=2.6, thickness=0.10):
        """A motherboard: green PCB, CPU socket, RAM and PCIe slots, chipset.

        It used to be mapped to a bare plane -- the same anonymous-slab failure
        the server had. A flat sheet reads as a green rectangle, not as the
        board every one of these lessons is talking about.
        """
        loc = tuple(float(v) for v in location)
        pcb = {"color": (0.05, 0.19, 0.09, 1.0), "metallic": 0.12, "roughness": 0.58}
        dark = {"color": (0.08, 0.09, 0.11, 1.0), "metallic": 0.45, "roughness": 0.35}
        gold = {"color": (0.86, 0.68, 0.24, 1.0), "metallic": 0.92, "roughness": 0.22}
        silver = {"color": (0.74, 0.77, 0.80, 1.0), "metallic": 0.88, "roughness": 0.28}

        board = self.add_primitive(
            "cube", name=name,
            location=(loc[0], loc[1], loc[2] + thickness / 2.0),
            size=1.0, scale=[width, depth, thickness])
        if board is None:
            return None
        self.set_material(board, **pcb)
        self._lock_material(board)

        top = loc[2] + thickness

        # CPU socket with a metallic retention lid.
        socket = self._part(
            "cube", (loc[0] - width * 0.17, loc[1] + depth * 0.09, top + 0.030),
            (width * 0.30, depth * 0.30, 0.060))
        self.set_material(socket, **dark)
        lid = self._part(
            "cube", (loc[0] - width * 0.17, loc[1] + depth * 0.09, top + 0.070),
            (width * 0.21, depth * 0.21, 0.028))
        self.set_material(lid, **silver)

        # RAM slots: tall thin slots to the right of the socket.
        for i in range(2):
            x = loc[0] + width * 0.14 + i * (width * 0.10)
            slot = self._part(
                "cube", (x, loc[1] + depth * 0.07, top + 0.035),
                (width * 0.030, depth * 0.54, 0.070))
            self.set_material(slot, **dark)

        # PCIe slots along the lower half.
        for i in range(3):
            y = loc[1] - depth * 0.26 + i * (depth * 0.15)
            slot = self._part(
                "cube", (loc[0] - width * 0.08, y, top + 0.018),
                (width * 0.48, depth * 0.030, 0.036))
            self.set_material(slot, **dark)

        # Chipset heatsink and a row of capacitors.
        chipset = self._part(
            "cube", (loc[0] + width * 0.27, loc[1] - depth * 0.23, top + 0.032),
            (width * 0.15, depth * 0.15, 0.064))
        self.set_material(chipset, **silver)
        for i in range(6):
            x = loc[0] - width * 0.33 + i * (width * 0.055)
            cap = self._part(
                "cube", (x, loc[1] - depth * 0.35, top + 0.026),
                (width * 0.026, depth * 0.026, 0.052))
            self.set_material(cap, color=(0.11, 0.13, 0.15, 1.0),
                              metallic=0.40, roughness=0.42)

        # Gold traces inlaid across the board.
        for i in range(5):
            y = loc[1] + depth * 0.32 - i * (depth * 0.09)
            trace = self._part(
                "cube", (loc[0], y, top + 0.003),
                (width * 0.92, depth * 0.010, 0.007))
            self.set_material(trace, **gold)

        return board

    def _build_supercomputer(self, name=None, location=(0, 0, 0), width=1.4,
                             depth=1.4, height=2.8, nodes=10):
        """A supercomputer: twin node cabinets with a cooling plenum on top."""
        loc = tuple(float(v) for v in location)
        cab = {"color": (0.11, 0.12, 0.14, 1.0), "metallic": 0.6,
               "roughness": 0.35}
        node = {"color": (0.10, 0.55, 0.78, 1.0), "metallic": 0.4,
                "roughness": 0.3, "emission": 0.5}
        left = loc[0] - width * 0.6
        right = loc[0] + width * 0.6
        main = self.add_primitive("cube", name=name,
                                  location=(left, loc[1], loc[2] + height / 2.0),
                                  size=1.0, scale=[width, depth, height])
        if main is None:
            return None
        self.set_material(main, **cab)
        self._lock_material(main)
        sec = self._part("cube", (right, loc[1], loc[2] + height / 2.0),
                         (width, depth, height))
        self.set_material(sec, **cab)
        front = loc[1] - depth / 2.0 - 0.006
        n = max(4, int(nodes))
        for cx in (left, right):
            for i in range(n):
                z = loc[2] + height * (i + 0.5) / n
                part = self._part("cube", (cx, front, z),
                                  (width * 0.7, 0.02, 0.06))
                self.set_material(part, **node)
        plenum = self._part("cube", (loc[0], loc[1], loc[2] + height + 0.12),
                            (width * 2.3, depth * 0.9, 0.18))
        self.set_material(plenum, **cab)
        return main

    def _build_star(self, name=None, location=(0, 0, 0), points=5, outer=1.4,
                    inner=0.6, thickness=0.6, inset=0.76):
        """A pointed star solid: not a ball, and not a flat glyph.

        ``star`` used to be an *alias* for the sphere primitive, which is the
        worst kind of wrong shape: an alias is not a missing shape, so the
        "no Blender shape for X" warning never fired and a blue ball was
        delivered under the name of a star. A star's identity is its points,
        and points need depth -- the profile is extruded along the front
        camera's own axis with an inset cap, so every point carries a lit
        facet and a rim edge where a card would show one flat silhouette.
        """
        loc = tuple(float(v) for v in location)
        try:
            count = max(3, int(points))
            r_out = max(0.1, float(outer))
            r_in = min(max(0.05, float(inner)), r_out * 0.95)
            half = max(0.02, float(thickness)) / 2.0
            cap = min(max(0.2, float(inset)), 0.98)
            # Alternating outer/inner radius around the XZ plane, which is the
            # plane the "front" view photographs: a star that faced +Z would
            # render edge-on as a sliver from the view its subjects use.
            step = math.pi / count
            profile = []
            for index in range(2 * count):
                radius = r_out if index % 2 == 0 else r_in
                angle = index * step
                profile.append((radius * math.cos(angle),
                                radius * math.sin(angle)))
            n = len(profile)
            verts = [(x * cap, -half, z * cap) for x, z in profile]
            verts += [(x, 0.0, z) for x, z in profile]
            verts += [(x * cap, half, z * cap) for x, z in profile]
            faces = []
            for index in range(n):
                nxt = (index + 1) % n
                faces.append((index, nxt, nxt + n, index + n))
                faces.append((index + n, nxt + n, nxt + 2 * n, index + 2 * n))
            front = len(verts)
            verts.append((0.0, -half, 0.0))
            back = len(verts)
            verts.append((0.0, half, 0.0))
            for index in range(n):
                nxt = (index + 1) % n
                # A star polygon is star-shaped about its centre, so a centre
                # fan caps it exactly; the inset rings above keep those caps
                # behind the rim, which is what gives the points their bevel.
                faces.append((front, nxt, index))
                faces.append((back, index + 2 * n, nxt + 2 * n))

            mesh = bpy.data.meshes.new(str(name or "star"))
            mesh.from_pydata(verts, [], faces)
            mesh.validate(verbose=False)
            # Cap fans can end up inverted depending on point count; Cycles
            # shades a back-facing normal black, so let bmesh settle it.
            try:
                import bmesh
                bm = bmesh.new()
                bm.from_mesh(mesh)
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                bm.to_mesh(mesh)
                bm.free()
            except Exception:  # pragma: no cover - cosmetic, mesh still valid
                pass
            mesh.update()
            obj = bpy.data.objects.new(str(name or "star"), mesh)
            obj.location = loc
            bpy.context.scene.collection.objects.link(obj)
            return self._remember(obj, name)
        except Exception as exc:
            self._note(f"failed to build star: {exc}")
            return None

    def _build_sun(self, name=None, location=(0, 0, 0), radius=1.2, rays=16,
                   ray_length=0.7):
        """A luminous body: an emitting core ringed by a corona of spikes.

        ``sun`` was the second sphere alias, which rendered a matte ball in
        whatever colour the planner happened to pick -- the one thing a sun
        never is. A sun's subject is its *light*, so the core emits instead of
        only reflecting, and the alternating corona is what makes the glow
        read as a sun rather than as an over-bright sphere.
        """
        loc = tuple(float(v) for v in location)
        core_mat = {"color": (1.00, 0.76, 0.26, 1.0), "metallic": 0.0,
                    "roughness": 0.45, "emission": 0.9}
        ray_mat = {"color": (1.00, 0.66, 0.16, 1.0), "metallic": 0.0,
                   "roughness": 0.45, "emission": 0.75}
        r = max(0.15, float(radius))
        core = self.add_primitive("sphere", name=name, location=loc, radius=r)
        if core is None:
            return None
        self.set_material(core, **core_mat)
        self._lock_material(core)

        count = max(6, int(rays))
        span = max(0.1, float(ray_length))
        for index in range(count):
            angle = 2.0 * math.pi * index / count
            # Alternating lengths: an even corona is the shape everybody
            # already reads as a sun, and it needs no label to do it.
            length = span if index % 2 == 0 else span * 0.62
            distance = r * 1.02 + length / 2.0
            position = (loc[0] + distance * math.cos(angle), loc[1],
                        loc[2] + distance * math.sin(angle))
            spike = self.add_primitive(
                "cone", location=position, vertices=12,
                radius_bottom=r * 0.16, radius_top=0.01, depth=length,
                # A cone points +Z; this rolls it out along the corona angle.
                rotation=(0.0, math.pi / 2.0 - angle, 0.0))
            self.set_material(spike, **ray_mat)
        return core

    def add_polyline(self, points, name=None, bevel=0.02, color=None):
        """A tube through `points` -- trajectories, rays, linkages, orbits."""
        pts = [tuple(float(v) for v in p) for p in (points or [])]
        if len(pts) < 2:
            self._note("polyline needs at least two points")
            return None
        try:
            curve = bpy.data.curves.new(str(name or "polyline"), "CURVE")
            curve.dimensions = "3D"
            curve.bevel_depth = max(0.0, float(bevel))
            curve.resolution_u = 12
            spline = curve.splines.new("NURBS" if len(pts) > 3 else "POLY")
            spline.points.add(len(pts))
            for sp, p in zip(spline.points, pts):
                sp.co = (p[0], p[1], p[2], 1.0)
            spline.use_endpoint_u = True
            obj = bpy.data.objects.new(str(name or "polyline"), curve)
            bpy.context.scene.collection.objects.link(obj)
            obj = self._remember(obj, name)
            if color is not None:
                self.set_material(obj, color)
            return obj
        except Exception as exc:
            self._note(f"failed to add polyline: {exc}")
            return None

    def add_arrow(self, tail=(0, 0, 0), head=(1, 0, 0), name=None,
                  shaft=0.04, head_radius=0.11, head_length=0.3, color=None):
        """An arrow as one animatable object: empty + child shaft + child head.

        Deliberately not ``bpy.ops.object.join``: joining merges whatever is
        currently selected, and a freshly added primitive is left selected and
        active, which silently produced detached heads and stripped materials.
        Parenting to an aimed empty has no global state to get wrong, and the
        empty is what animation then keys.
        """
        tail = tuple(float(v) for v in tail)
        head = tuple(float(v) for v in head)
        try:
            import mathutils
            vector = mathutils.Vector(head) - mathutils.Vector(tail)
            length = vector.length
            if length < 1e-6:
                self._note("arrow has zero length")
                return None
            stem = str(name or "arrow")
            root = bpy.data.objects.new(stem, None)
            root.empty_display_type = "PLAIN_AXES"
            root.empty_display_size = max(0.1, length * 0.12)
            root.location = tail
            root.rotation_mode = "QUATERNION"
            root.rotation_quaternion = vector.to_track_quat("Z", "Y")
            bpy.context.scene.collection.objects.link(root)
            self._remember(root, stem)

            shaft_len = max(0.01, length - float(head_length))
            parts = []
            tube = self._local_primitive(
                "bpy.ops.mesh.primitive_cylinder_add", root, stem + "_shaft",
                local=(0.0, 0.0, shaft_len / 2.0), radius=float(shaft),
                depth=shaft_len, vertices=24)
            if tube is not None:
                parts.append(tube)
            tip = self._local_primitive(
                "bpy.ops.mesh.primitive_cone_add", root, stem + "_head",
                local=(0.0, 0.0, shaft_len + float(head_length) / 2.0),
                radius1=float(shaft) * 2.6, radius2=0.0,
                depth=float(head_length), vertices=24)
            if tip is not None:
                parts.append(tip)
            if not parts:
                self._note(f"arrow {stem!r} built no geometry")
                return None
            if color is not None:
                for part in parts:
                    self.set_material(part, color)
            return root
        except Exception as exc:
            self._note(f"failed to add arrow: {exc}")
            return None

    def _local_primitive(self, op, parent, name, local, **kwargs):
        """Add a primitive as a child of ``parent`` at a local offset."""
        try:
            obj = _op_object(op, location=(0.0, 0.0, 0.0), **kwargs)
            if obj is None:
                return None
            obj.name = name
            obj.parent = parent
            obj.location = tuple(float(v) for v in local)
            return obj
        except Exception as exc:
            self._note(f"failed to build {name}: {exc}")
            return None

    def add_text(self, body, location=(0, 0, 0), name=None, size=0.6,
                 align="CENTER", extrude=0.0, color=None):
        """Extruded 3D text, so labels are lit by the scene like everything else."""
        try:
            curve = bpy.data.curves.new(str(name or "text"), "FONT")
            curve.body = str(body)
            curve.size = float(size)
            curve.extrude = float(extrude)
            curve.align_x = {"LEFT": "LEFT", "RIGHT": "RIGHT"}.get(
                str(align).upper(), "CENTER")
            obj = bpy.data.objects.new(str(name or "text"), curve)
            obj.location = tuple(float(v) for v in location)
            bpy.context.scene.collection.objects.link(obj)
            obj = self._remember(obj, name)
            if color is not None:
                self.set_material(obj, color)
            return obj
        except Exception as exc:
            self._note(f"failed to add text {body!r}: {exc}")
            return None

    def add_axes(self, length=3.0, origin=(0, 0, 0), labels=("X", "Y", "Z"),
                 name=None, label_size=0.45, thickness=0.035):
        """RGB-labelled XYZ trihedron: the spine of any coordinate scene."""
        made = []
        try:
            import mathutils
        except Exception:
            mathutils = None
        basis = [(length, 0.0, 0.0), (0.0, length, 0.0), (0.0, 0.0, length)]
        palette = [(0.90, 0.24, 0.24, 1.0), (0.30, 0.80, 0.40, 1.0),
                   (0.24, 0.48, 0.95, 1.0)]
        o = tuple(float(v) for v in origin)
        for idx, (tip, color) in enumerate(zip(basis, palette)):
            head = tuple(o[i] + tip[i] for i in range(3))
            arrow = self.add_arrow(tail=o, head=head,
                                   name=f"{name or 'axis'}_{labels[idx]}".strip("_"),
                                   shaft=thickness, color=color)
            if arrow is not None:
                made.append(arrow)
            label = self.add_text(str(labels[idx]),
                                  location=tuple(o[i] + tip[i] * 1.16 for i in range(3)),
                                  size=label_size, color=color,
                                  name=f"{name or 'axis'}_label_{labels[idx]}")
            if label is not None and mathutils is not None:
                # Face the label at the world origin's -Y, the camera default.
                label.rotation_euler = (mathutils.Vector((0, -1, 0)).to_track_quat(
                    "Z", "Y")).to_euler()
                made.append(label)
        return made

    def add_grid_plane(self, size=12.0, name=None, location=(0, 0, 0)):
        """A ground reference plane so floating objects keep scale."""
        grid = self.add_primitive("grid", name=name, location=location,
                                  size=size, subdivisions=int(size))
        return grid

    # ---------------------------------------------------------- material --

    def set_material(self, obj, color=None, metallic=0.0, roughness=0.45,
                     emission=0.0, name=None):
        """Principled BSDF with a colour, metallic and emissive strength.

        Node and socket names have moved across Blender versions, so the
        principled node is found by type rather than label and each socket is
        set only if present.
        """
        if obj is None:
            return None
        try:
            mat = bpy.data.materials.new(str(name or getattr(obj, "name", "mat")))
            mat.use_nodes = True
            tree = mat.node_tree
            bsdf = next((n for n in tree.nodes
                         if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                bsdf = next((n for n in tree.nodes if n.type == "OUTPUT_MATERIAL"),
                            None)
            inputs = getattr(bsdf, "inputs", None) or {}
            names = {str(getattr(item, "name", "")): item for item in inputs}

            def put(candidates, value):
                for label in candidates:
                    if label in names:
                        names[label].default_value = value
                        return True
                return False

            if color is not None:
                put(("Base Color", "Color"), tuple(float(v) for v in color))
            put(("Metallic",), float(metallic))
            put(("Roughness",), float(roughness))
            if emission:
                put(("Emission Color", "Emission"), tuple(float(v) for v in
                                                           (color or (1, 1, 1, 1))))
                put(("Emission Strength", "Emission Strength"), float(emission))
            obj.data.materials.clear()
            obj.data.materials.append(mat)
            return mat
        except Exception as exc:
            self._note(f"failed to set material on {getattr(obj, 'name', '?')}: {exc}")
            return None

    def world(self, color=BACKGROUND, strength=1.0):
        """World background colour and energy (drives ambient in Cycles)."""
        try:
            world = bpy.context.scene.world or bpy.data.worlds.new("world")
            bpy.context.scene.world = world
            world.use_nodes = True
            bg = next((n for n in world.node_tree.nodes
                       if n.type == "BACKGROUND"), None)
            if bg is None:
                return None
            bg.inputs["Color"].default_value = tuple(float(v) for v in color)
            if len(bg.inputs) > 1:
                bg.inputs["Strength"].default_value = float(strength)
            return world
        except Exception as exc:
            self._note(f"failed to set world: {exc}")
            return None

    def set_color_management(self, view_transform="Standard"):
        """Pin colour management so the same scene produces the same pixels.

        Blender's default AgX/Filmic desaturates strongly; educational
        diagrams need the authored colour to survive, so Standard is offered.
        """
        try:
            bpy.context.scene.view_settings.view_transform = str(view_transform)
            return True
        except Exception as exc:
            self._note(f"view transform {view_transform!r} unavailable: {exc}")
            return False

    # ------------------------------------------------------- transforms ---

    def translate(self, obj, offset=(0, 0, 0)):
        if obj is None:
            return None
        try:
            for i, axis in enumerate("xyz"):
                setattr(obj.location, axis,
                        getattr(obj.location, axis) + float(offset[i]))
            return obj
        except Exception as exc:
            self._note(f"translate failed: {exc}")
            return None

    def rotate(self, obj, euler=(0, 0, 0), absolute=True):
        if obj is None:
            return None
        try:
            obj.rotation_mode = "XYZ"
            for i, axis in enumerate("xyz"):
                if absolute:
                    setattr(obj.rotation_euler, axis, float(euler[i]))
                else:
                    setattr(obj.rotation_euler, axis,
                            getattr(obj.rotation_euler, axis) + float(euler[i]))
            return obj
        except Exception as exc:
            self._note(f"rotate failed: {exc}")
            return None

    def scale(self, obj, factor=(1, 1, 1)):
        if obj is None:
            return None
        try:
            for i, axis in enumerate("xyz"):
                setattr(obj.scale, axis, float(factor[i]))
            return obj
        except Exception as exc:
            self._note(f"scale failed: {exc}")
            return None

    def parent(self, child, parent_obj, keep_transform=True):
        if child is None or parent_obj is None:
            return None
        try:
            child.parent = parent_obj
            if keep_transform:
                child.matrix_parent_inverse = parent_obj.matrix_world.inverted()
            return child
        except Exception as exc:
            self._note(f"parent failed: {exc}")
            return None

    def duplicate(self, obj, name=None, copy=True):
        if obj is None:
            return None
        try:
            new = bpy.data.objects.new(
                str(name or f"{obj.name}.copy"),
                obj.data.copy() if copy else obj.data)
            bpy.context.scene.collection.objects.link(new)
            new.location = tuple(obj.location)
            new.scale = tuple(obj.scale)
            new.rotation_euler = tuple(obj.rotation_euler)
            return self._remember(new, name)
        except Exception as exc:
            self._note(f"duplicate failed: {exc}")
            return None

    def track_to(self, obj, target):
        """Aim an object (usually a camera) at a target for the whole take."""
        if obj is None or target is None:
            return None
        try:
            con = obj.constraints.new("TRACK_TO")
            con.target = target
            con.track_axis = "TRACK_NEGATIVE_Z"
            con.up_axis = "UP_Y"
            return con
        except Exception as exc:
            self._note(f"track-to failed: {exc}")
            return None

    # -------------------------------------------------------- animation ---

    #: Vector/Euler component name -> its index in the parent property.
    _COMPONENT_INDEX = {"x": 0, "y": 1, "z": 2, "w": 3}

    def keyframe(self, obj, channel, frame, value, interpolation="BEZIER"):
        """Key one animatable channel, e.g. location.z / rotation_euler.z / scale.

        ``channel`` is dotted so a generated script says ``"rotation_euler.z"``
        rather than assembling fcurves by hand.

        The component must be passed to ``keyframe_insert`` as ``index=``, not
        folded into the data path: Blender 4/5 raise
        ``bpy_struct.keyframe_insert() path includes index, must be a separate
        argument`` for ``data_path="location.x"``. Older releases tolerated it,
        so the failure was invisible -- it surfaced only as a ``_note()`` on
        stdout while the render still "succeeded". Every ``move``-driven channel
        (camera dolly/orbit, ``reveal`` grow-in, ``transform``) was dropped,
        which is why a scene could render perfectly and never animate.
        """
        if obj is None:
            return None
        try:
            parts = str(channel).split(".")
            parent_path = ".".join(parts[:-1])
            leaf = parts[-1]
            number = float(value)

            if leaf.lstrip("-").isdigit() and parent_path:
                # "location.0": edit the sequence, write it back, key the parent.
                seq = list(getattr(obj, parent_path))
                seq[int(leaf)] = number
                setattr(obj, parent_path, seq)
                obj.keyframe_insert(data_path=parent_path, frame=int(frame),
                                    index=int(leaf))
            elif parent_path and leaf in self._COMPONENT_INDEX:
                parent = getattr(obj, parent_path)
                if not hasattr(parent, leaf):
                    raise AttributeError(f"{parent_path} has no component {leaf!r}")
                setattr(parent, leaf, number)
                obj.keyframe_insert(data_path=parent_path, frame=int(frame),
                                    index=self._COMPONENT_INDEX[leaf])
            else:
                target = obj
                for part in parts[:-1]:
                    target = getattr(target, part)
                setattr(target, leaf, number)
                obj.keyframe_insert(data_path=str(channel), frame=int(frame))

            self._smooth(obj, parent_path or str(channel), int(frame),
                         interpolation)
            return obj
        except Exception as exc:
            self._note(f"keyframe {channel}@{frame} failed: {exc}")
            return None

    def _smooth(self, obj, channel, frame, interpolation) -> None:
        """Set the key's interpolation; default BEZIER gives ease in and out."""
        try:
            action = obj.animation_data and obj.animation_data.action
            if not action:
                return
            for fcurve in _action_fcurves(action):
                if fcurve.data_path != channel:
                    continue
                for key in fcurve.keyframe_points:
                    if int(key.co[0]) == int(frame):
                        key.interpolation = str(interpolation).upper()
        except Exception:  # pragma: no cover - cosmetic
            pass

    def spin(self, obj, axis="z", turns=1.0, first_frame=1, last_frame=None,
             easing=True):
        """Constant rotation across a span: the rotating sphere, the orbiting gear."""
        if obj is None:
            return None
        last_frame = int(last_frame or self.frames)
        angle = float(turns) * 2.0 * math.pi
        try:
            obj.rotation_mode = "XYZ"
            for frame in (int(first_frame), last_frame):
                frac = (frame - int(first_frame)) / max(1, last_frame - int(first_frame))
                setattr(obj.rotation_euler, str(axis).lower(), angle * frac)
                obj.keyframe_insert(data_path="rotation_euler",
                                    frame=frame, index={"x": 0, "y": 1, "z": 2}[str(axis).lower()])
            if not easing:
                self._linear(obj, "rotation_euler")
            return obj
        except Exception as exc:
            self._note(f"spin failed: {exc}")
            return None

    def _linear(self, obj, channel) -> None:
        try:
            action = obj.animation_data and obj.animation_data.action
            for fcurve in _action_fcurves(action):
                if fcurve.data_path == channel:
                    for key in fcurve.keyframe_points:
                        key.interpolation = "LINEAR"
        except Exception:  # pragma: no cover - cosmetic
            pass

    def move(self, obj, channel, start_frame, end_frame, start_value, end_value,
             interpolation="BEZIER"):
        """Key a single channel between two frames -- dolly, reveal, rise."""
        self.keyframe(obj, channel, start_frame, start_value, interpolation)
        self.keyframe(obj, channel, end_frame, end_value, interpolation)
        return obj

    #: Scale that reads as "not there" without the object ever being absent
    #: from the depsgraph (an animated scale survives the render pipeline;
    #: an animated hide_render boolean does not, in EEVEE).
    HIDDEN_SCALE = 0.001

    def show_between(self, obj, first_frame, last_frame, total=None):
        """Show an object only between two frames, by animating its scale.

        Used for text overlays: the driver builds every label up front, and
        without a visibility window a 44-second scene renders all of its
        captions simultaneously for the whole clip.
        """
        if obj is None:
            return None
        try:
            total = int(total or self.frames)
            first = max(1, min(int(first_frame), total))
            last = max(first, min(int(last_frame), total))
            for axis in ("x", "y", "z"):
                channel = "scale." + axis
                self.keyframe(obj, channel, 1, self.HIDDEN_SCALE)
                # Hold the hidden value up to the frame *before* the reveal.
                # Without this key the curve interpolates 0.001 -> 1.0 across
                # the whole gap and the label creeps into frame from frame 1.
                if first > 1:
                    self.keyframe(obj, channel, first - 1, self.HIDDEN_SCALE)
                self.keyframe(obj, channel, first, 1.0)
                self.keyframe(obj, channel, last, 1.0)
                if last < total:
                    self.keyframe(obj, channel, last + 1, self.HIDDEN_SCALE)
            return obj
        except Exception as exc:
            self._note(f"show_between failed: {exc}")
            return None

    # ------------------------------------------------------- camera/light --

    def camera_add(self, location=(7.5, -7.5, 5.0), lens=50.0, name="Camera",
                   target=None, dof=False, focus_distance=None, sensor=None):
        """Place the camera; optionally track a target and enable depth of field."""
        try:
            data = bpy.data.cameras.new(name)
            data.lens = float(lens)
            if sensor:
                data.sensor_width = float(sensor)
            if dof:
                data.dof.use_dof = True
                if focus_distance:
                    data.dof.focus_distance = float(focus_distance)
                else:
                    data.dof.aperture_fstop = 2.8
            obj = bpy.data.objects.new(name, data)
            obj.location = tuple(float(v) for v in location)
            bpy.context.scene.collection.objects.link(obj)
            bpy.context.scene.camera = obj
            obj = self._remember(obj, name)
            if target is not None:
                self.track_to(obj, target)
            else:
                self._aim_at(obj, (0.0, 0.0, 0.0))
            return obj
        except Exception as exc:
            self._note(f"camera failed: {exc}")
            return None

    def _aim_at(self, obj, point) -> None:
        """Point an object at a world position without a constraint."""
        try:
            import mathutils
            direction = mathutils.Vector(point) - obj.location
            if direction.length < 1e-6:
                return
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = direction.to_track_quat("-Z", "Y")
        except Exception as exc:
            self._note(f"aim failed: {exc}")

    def look_at(self, camera, point):
        """Re-aim a camera at a fixed point (for a static framing)."""
        if camera is not None:
            self._aim_at(camera, tuple(float(v) for v in point))
        return camera

    def lights_preset(self, energy=1000.0, sun_energy=3.0, key=(5, -4, 6),
                      fill=(-5, -6, 3), rim=(0, 6, 5), size=60.0):
        """Three area lights plus a sun: enough to make any object read.

        Chosen because it is the smallest rig that shows form, shadow and
        separation, and because area lights are forgiving of geometry placed
        by a model that cannot preview the frame.
        """
        made = []
        made.append(self._area("key", key, energy, size))
        made.append(self._area("fill", fill, energy * 0.45, size * 1.4))
        made.append(self._area("rim", rim, energy * 0.6, size * 0.8))
        try:
            data = bpy.data.lights.new("sun", "SUN")
            data.energy = float(sun_energy)
            data.angle = math.radians(2.0)
            obj = bpy.data.objects.new("sun", data)
            obj.rotation_euler = (math.radians(50.0), 0.0, math.radians(30.0))
            bpy.context.scene.collection.objects.link(obj)
            made.append(self._remember(obj, "sun"))
        except Exception as exc:
            self._note(f"sun light failed: {exc}")
        return [m for m in made if m is not None]

    def _area(self, name, location, energy, size):
        try:
            data = bpy.data.lights.new(name, "AREA")
            data.energy = float(energy)
            data.size = float(size)
            obj = bpy.data.objects.new(name, data)
            obj.location = tuple(float(v) for v in location)
            bpy.context.scene.collection.objects.link(obj)
            obj = self._remember(obj, name)
            self._aim_at(obj, (0.0, 0.0, 0.0))
            return obj
        except Exception as exc:
            self._note(f"{name} light failed: {exc}")
            return None

    # ----------------------------------------------------------- render ---

    def render_anim(self, out_dir, prefix="f", first_frame=1, last_frame=None):
        """Render every frame to ``out_dir/<prefix>NNNNN.png``.

        Frames, not a video: ``visuals.normalise()`` owns the delivery spec
        for every backend, and a PNG sequence can be validated, counted and
        resumed, which a container written by Blender cannot be here.
        """
        from pathlib import Path as _Path
        target = _Path(str(out_dir))
        target.mkdir(parents=True, exist_ok=True)
        scene = bpy.context.scene
        first = int(first_frame)
        last = int(last_frame or self.frames)
        written = 0
        for index, frame in enumerate(range(first, last + 1)):
            scene.frame_set(frame)
            # Absolute per-frame path: relying on Blender's own sequence
            # numbering would make the ffmpeg glob a guess, not a contract.
            scene.render.filepath = str(target / f"{prefix}{index:05d}")
            try:
                bpy.ops.render.render(write_still=True)
                written += 1
            except Exception as exc:
                self._note(f"frame {frame} failed: {exc}")
                break
        return written

    def render_still(self, out_path, frame=1):
        """Render exactly one frame to ``out_path`` (a PNG).

        This is the cheap, primary Blender use in this pipeline: Manim does
        the animating, so a realistic object needs one image, not a thousand
        raytraced frames -- and no ffmpeg step at all.
        """
        from pathlib import Path as _Path
        target = _Path(str(out_path))
        target.parent.mkdir(parents=True, exist_ok=True)
        scene = bpy.context.scene
        scene.frame_set(int(frame))
        # Blender appends the image extension itself, so it gets the stem and
        # the result is renamed to the exact path that was asked for.
        scene.render.filepath = str(target.with_suffix(""))
        try:
            bpy.ops.render.render(write_still=True)
        except Exception as exc:
            self._note(f"still render failed: {exc}")
            return False
        produced = target.with_suffix("")
        if not produced.exists():
            produced = target.with_suffix(".png")
        if not produced.exists():
            self._note("still render produced no file")
            return False
        if produced != target:
            try:
                produced.replace(target)
            except OSError as exc:
                self._note(f"could not name the still: {exc}")
                return False
        return True

    def frame_all(self, target_size=2.0, margin=1.15):
        """Scale and centre the scene so the subject fills the frame.

        A still handed to Manim as an ``ImageMobject`` is only useful if the
        object is already framed; otherwise the image is a small shape lost
        in transparent space and every downstream fit scales the emptiness.
        """
        objects = [o for o in bpy.context.scene.objects
                   if not o.hide_render and o.type in {"MESH", "CURVE", "FONT"}
                   and o.parent is None]
        if not objects:
            return None
        try:
            import mathutils
        except Exception:
            return None
        lows, highs = [1e18] * 3, [-1e18] * 3
        for obj in objects:
            for corner in obj.bound_box:
                point = obj.matrix_world @ mathutils.Vector(corner)
                for axis in range(3):
                    lows[axis] = min(lows[axis], point[axis])
                    highs[axis] = max(highs[axis], point[axis])
        if lows[0] > highs[0]:
            return None
        centre = [(lows[i] + highs[i]) / 2.0 for i in range(3)]
        extent = max(highs[i] - lows[i] for i in range(3)) or 1.0
        scale = float(target_size) / (extent * float(margin))
        # Only unparented objects move: a parent carries its children.
        for obj in objects:
            obj.location = mathutils.Vector(
                [(obj.location[i] - centre[i]) * scale for i in range(3)])
            obj.scale = obj.scale * scale
        return {"centre": centre, "extent": extent, "scale": scale,
                "size": (extent * scale) if extent else float(target_size)}

    def fit_camera(self, camera, size, fill=0.72):
        """Distance the camera so a subject of ``size`` units fills the frame.

        A fixed camera distance cannot frame every view: the subject's world
        size is known only after ``frame_all``, and a 50mm lens leaves a
        2-unit object filling a quarter of the image -- most of which is then
        transparent space that Manim scales down with the subject.
        """
        if camera is None or not size:
            return None
        try:
            import mathutils
            distance = max(0.5, float(size) / 2.0
                           / math.tan(math.atan(
                               camera.data.sensor_width / 2.0
                               / camera.data.lens))
                           / max(0.05, float(fill)))
            direction = camera.location.normalized() if camera.location.length \
                else mathutils.Vector((0.0, -1.0, 0.0))
            camera.location = direction * distance
            self._aim_at(camera, (0.0, 0.0, 0.0))
            return distance
        except Exception as exc:
            self._note(f"camera fit failed: {exc}")
            return None

    def report(self):
        """Summary the driver prints for Blender's stdout to be parsed from."""
        return {"objects": len(self.objects), "errors": list(self.errors),
                "frames": self.frames}


def _op(dotted, **kwargs):
    """Call a bpy operator by dotted path, so one typo cannot abort the scene.

    Attribute-walked from the imported ``bpy`` rather than resolved with
    importlib: ``bpy.ops.mesh`` is a synthetic module and not importable, so
    ``import_module`` would raise ModuleNotFoundError and every primitive
    would silently fail into the caller's except branch -- leaving a rendered
    but empty frame, which is far worse than a crash.

    Operator signatures also move between Blender releases, so resolving late
    keeps a missing keyword argument at the cost of one object, not one frame.
    """
    target = bpy
    parts = dotted.split(".")
    if parts[0] == "bpy":
        parts = parts[1:]
    for part in parts:
        target = getattr(target, part)
    return target(**kwargs)


def _op_object(dotted, **kwargs):
    """Run an ``*_add`` operator and return the object it created.

    Blender operators return a status set (``{'FINISHED'}``), never the new
    object, so the object has to be read back from the view layer. Getting
    this wrong looks like a successful call and fails later with
    "'set' object has no attribute 'name'".
    """
    status = _op(dotted, **kwargs)
    if isinstance(status, (set, frozenset)) and "CANCELLED" in status:
        raise RuntimeError(f"{dotted.split('.')[-1]} was cancelled")
    obj = getattr(bpy.context, "active_object", None)
    if obj is None:
        try:
            obj = bpy.context.view_layer.objects.active
        except Exception:
            obj = None
    if obj is None:
        raise RuntimeError(f"{dotted.split('.')[-1]} reported success but "
                           "created no active object")
    return obj
