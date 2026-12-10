from typing import ClassVar

from spoof_suite.plugin_api import (
    Detector,
    DetectorMeta,
    Observation,
    RunContext,
    TrackView,
    Verdict,
)


class Good:
    meta: ClassVar[DetectorMeta] = DetectorMeta(
        name="good", version="0.1.0", requires=frozenset(), reason_codes={}
    )

    def reset(self, ctx: RunContext) -> None:
        pass

    def update(self, obs: Observation, track: TrackView) -> Verdict | None:
        return None


_check: type[Detector] = Good
