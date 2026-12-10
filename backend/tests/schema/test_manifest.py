import pytest
from pydantic import ValidationError

from adsb_trust.schema.manifest import ReceiverInfo, TimeInfo


@pytest.mark.parametrize(
    ("kind", "synthetic_time", "ok"),
    [
        ("absolute", False, True),
        ("relative", False, True),
        ("inferred", True, True),
        ("synthetic", True, True),
        ("inferred", False, False),
        ("synthetic", False, False),
        ("absolute", True, False),
    ],
)
def test_synthetic_time_must_match_kind(kind: str, synthetic_time: bool, ok: bool) -> None:
    if ok:
        TimeInfo(kind=kind, synthetic_time=synthetic_time, method="m")  # type: ignore[arg-type]
    else:
        with pytest.raises(ValidationError):
            TimeInfo(kind=kind, synthetic_time=synthetic_time, method="m")  # type: ignore[arg-type]


def test_receiver_unknown_must_be_empty() -> None:
    ReceiverInfo()
    with pytest.raises(ValidationError):
        ReceiverInfo(lat=40.0, lon=-88.0)


def test_receiver_configured_needs_lat_lon() -> None:
    ReceiverInfo(lat=40.0, lon=-88.0, provenance="configured")
    with pytest.raises(ValidationError):
        ReceiverInfo(provenance="configured")


def test_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        ReceiverInfo(foo=1)  # type: ignore[call-arg]
