"""Reusable Three.js vocabulary: core + scientific primitives + cameras.

This file is emitted alongside generated scenes (see threejs.py) so the
browser/Node capture side stays composable instead of per-topic spaghetti.
"""
export const CORE_PRIMITIVES = [
  "sphere", "cube", "cylinder", "cone", "plane", "torus", "mesh",
  "curve", "surface", "pointCloud", "particleSystem", "graph", "network",
  "coordinateSystem", "text3d", "gltf",
];

export const SCIENTIFIC_PRIMITIVES = [
  "photon", "electron", "atom", "molecule", "neuron", "synapse",
  "field", "fieldLine", "blackHole", "planet", "satellite", "robot",
  "cryptographicNode", "quantumState", "wave", "ray", "signal",
];

export const CAMERA_BEHAVIORS = [
  "static", "push_in", "pull_out", "orbit", "slow_orbit", "arc", "dolly",
  "fly_through", "focus", "follow", "look_at", "parallax", "reveal",
  "macro", "wide", "over_the_shoulder",
];

export function buildPrimitive(kind, params = {}) {
  // Minimal deterministic factory: real scenes extend this switch.
  // Keeping geometry counts low preserves clarity over spectacle.
  return { kind, params };
}

export function cameraPose(behavior, t, duration, detail = {}) {
  // Deterministic eased pose in [0,1]; capture loop samples this per frame.
  const u = Math.min(1, Math.max(0, t / Math.max(duration, 1e-3)));
  const e = u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2; // easeInOutQuad
  return { behavior, u: e, target: detail.target || null };
}
