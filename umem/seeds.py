"""Independent, stable RNG namespaces; no reliance on Python's salted hash()."""

import hashlib
import json
import numpy as np

from .config import SEED_NAMES, Seeds
from .contracts import identifier


def make_rngs(seeds: Seeds, stream_id: str, policy_id: str) -> dict[str, np.random.Generator]:
    identifier(stream_id)
    identifier(policy_id)
    result = {}
    for name in SEED_NAMES:
        parts = ["umem-rng-v1", name, getattr(seeds, name), stream_id]
        if name == "policy":
            parts.append(policy_id)
        digest = hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).digest()
        result[name] = np.random.Generator(np.random.PCG64(int.from_bytes(digest[:16], "big")))
    return result
