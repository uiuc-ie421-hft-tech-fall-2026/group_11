"""Attack types. Each module registers one attack class with its citations.

Sources:
    02-CONTEXT.md D-37 (attack table with source keys); docs/attacks.md.
"""

from spoof_suite.injector.attacks import drift, dup_icao, ghost, path_shift, replay
from spoof_suite.injector.attacks.base import REGISTRY, get_attack

__all__ = ["REGISTRY", "get_attack", "drift", "dup_icao", "ghost", "path_shift", "replay"]
