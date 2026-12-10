from spoof_suite.geo import destination
from spoof_suite.injector.speed_gate import Fix, allowed_m, passes


def test_allowed_distance_matches_dump1090() -> None:
    # 250 kt -> 333.3 kt after 4/3, 1 s elapsed: 500 m + 2 s * 333.3 kt
    assert abs(allowed_m(250, 1.0) - (500 + 2 * 333.333 * 1852 / 3600)) < 0.5
    assert abs(allowed_m(100, 0.0) - (500 + 200 * 1852 / 3600)) < 0.5  # 200 kt floor
    assert abs(allowed_m(None, 0.0) - (500 + 800 * 1852 / 3600)) < 0.5  # 600 kt guess
    assert abs(allowed_m(5, 0.0, surface=True) - (100 + 20 * 1852 / 3600)) < 0.5


def _fixes(jump_m: float, flagged: bool) -> list[Fix]:
    lat, lon = destination(41.0, -88.0, 90.0, jump_m)
    return [Fix(0.0, 41.0, -88.0, 250.0, False), Fix(1.0, lat, lon, None, flagged)]


def test_jumps() -> None:
    assert not passes(_fixes(2000, True))
    assert passes(_fixes(2000, False))  # unflagged jumps are not this attack's business
    assert passes(_fixes(20, True))
    assert passes([Fix(0.0, None, None, 250.0, True)])
