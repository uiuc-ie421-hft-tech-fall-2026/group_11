import pytest

from adsb_trust.wire.sbs import SbsParseError, parse_line

LINE = (
    "MSG,3,1,1,A6D88B,1,2026/12/01,14:30:00.500,2026/12/01,14:30:00.500,,5100,,,"
    "41.99950,-87.95480,,,0,0,0,0\r\n"
)


def test_parse_position_line() -> None:
    m = parse_line(LINE)
    assert (m.msg_type, m.icao, m.altitude, m.lat, m.lon) == (
        3,
        "A6D88B",
        "5100",
        "41.99950",
        "-87.95480",
    )
    assert m.callsign == "" and m.is_on_ground == "0"


@pytest.mark.parametrize(
    "bad", ["MSG,3,1,1,A6D88B", "STA,,1,1," + ",".join([""] * 20), "MSG,x" + "," * 21]
)
def test_bad_lines(bad: str) -> None:
    with pytest.raises(SbsParseError):
        parse_line(bad)
