"""Visual metaphor engine: concept -> representation -> animation -> insight.

Metaphors must transition into the actual mechanism, never end at analogy.
"""
from __future__ import annotations

METAPHORS: dict[str, dict] = {
    "zero_knowledge_proof": {
        "beats": ["secret", "locked_chamber", "challenge", "proof", "verification"],
        "mechanism": "commitment c = H(m || r); challenge; response; Verify()=TRUE",
    },
    "neural_network": {
        "beats": ["neurons", "signal_propagation", "activation", "output"],
        "mechanism": "weighted sums + nonlinearities, layer by layer",
    },
    "transformer": {
        "beats": ["tokens", "embeddings", "attention", "contextual_relationships"],
        "mechanism": "Attention(Q,K,V) = softmax(QK^T / sqrt(d_k)) V",
    },
    "gravitational_lensing": {
        "beats": ["source", "curved_spacetime", "light_paths", "observer"],
        "mechanism": "null geodesics bend; observer sees magnified arcs",
    },
}


def metaphor_for(topic: str) -> dict | None:
    key = topic.strip().lower().replace(" ", "_").replace("-", "_")
    for name, spec in METAPHORS.items():
        if key in name or name in key:
            return {"name": name, **spec}
    return None
