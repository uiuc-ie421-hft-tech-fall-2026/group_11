from typing import ClassVar

from spoof_suite.plugin_api import Detector, DetectorMeta, Observation, TrackView


class Bad:
    meta: ClassVar[DetectorMeta] = DetectorMeta(
        name="bad", version="0.1.0", requires=frozenset(), reason_codes={}
    )

    # no reset(); update returns a float instead of Verdict | None
    def update(self, obs: Observation, track: TrackView) -> float:
        return 1.0


_check: type[Detector] = Bad
