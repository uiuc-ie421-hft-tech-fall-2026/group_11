from adsb_trust.drift.measure import Message
from adsb_trust.geometry.positions import Fix, Positioner, between
from adsb_trust.iq.traffic import (
    acquisition_squitter,
    airborne_position,
    airborne_velocity,
    surface_position_stopped,
)

ICAO = 0xDE0001
PLACE = (41.98, -87.90)


def msg(t: float, hexstr: str) -> Message:
    return Message(t, f"{ICAO:06x}", bytes.fromhex(hexstr))


def pos(t: float, odd: bool, lat: float = 42.0, alt: float = 10000.0) -> Message:
    return msg(t, airborne_position(ICAO, lat, -87.8, alt, odd))


def vel(t: float) -> Message:
    return msg(t, airborne_velocity(ICAO, 300, 90, 0))


def run(ms: list[Message], **kw: float) -> dict[float, Fix | None]:
    p = Positioner(PLACE, **kw)
    out = [x for m in ms for x in p.add(m)] + p.finish()
    assert sorted(x.message.t for x in out) == sorted(m.t for m in ms)  # each one exactly once
    return {x.message.t: x.fix for x in out}


def test_position_pairs_and_interpolation() -> None:
    got = run(
        [
            pos(0.0, False),
            vel(0.2),
            pos(0.5, True, 42.001, 10100),
            vel(0.7),
            pos(1.5, False, 42.003, 10300),
        ]
    )
    assert got[0.0] is None and got[0.2] is None  # before the first pair resolves
    first = got[0.5]
    assert first is not None and abs(first.lat - 42.001) < 1e-4 and first.alt_ft == 10100
    mid = got[0.7]
    assert mid is not None and abs(mid.lat - 42.0014) < 1e-4 and abs(mid.alt_ft - 10140) < 1e-6
    assert not mid.ground


def test_too_long_a_gap_gives_no_position() -> None:
    got = run([pos(0.0, False), pos(0.5, True), vel(3.0), pos(12.0, False), pos(12.5, True)])
    assert got[3.0] is None  # 12 s between the positions around it
    assert got[12.0] is None  # too long after the last odd frame to pair with it
    assert got[12.5] is not None
    assert Positioner(PLACE).decode(vel(1.0)) is None


def test_silence_releases_waiting_messages() -> None:
    p = Positioner(PLACE, air_gap_s=10.0, ground_gap_s=10.0)
    assert len(p.add(pos(0.0, False))) == 1 and len(p.add(pos(0.5, True))) == 1
    assert p.add(vel(1.0)) == []  # waits for the next position
    other = Message(30.0, "de0002", bytes.fromhex(acquisition_squitter(0xDE0002)))
    released = p.add(other)
    assert {x.message.t for x in released} == {1.0, 30.0}
    assert all(x.fix is None for x in released)
    late = p.add(vel(40.0))  # long after the last position: settled at once
    assert len(late) == 1 and late[0].fix is None


def test_parked_aircraft_on_the_surface() -> None:
    def ground(t: float, odd: bool) -> Message:
        return msg(t, surface_position_stopped(ICAO, PLACE[0] + 0.001, PLACE[1], odd))

    got = run(
        [
            ground(0.0, False),
            ground(5.0, True),
            msg(20.0, acquisition_squitter(ICAO)),
            ground(45.0, False),
        ]
    )
    mid = got[20.0]
    assert mid is not None and mid.ground and mid.alt_ft is None
    assert abs(mid.lat - (PLACE[0] + 0.001)) < 1e-4
    other = Positioner(PLACE).decode(msg(1.0, acquisition_squitter(ICAO)))
    assert other is None


def test_between() -> None:
    a, b = Fix(0.0, 1.0, 2.0, None, True), Fix(0.0, 3.0, 4.0, 100.0, False)
    same = between(a, b, 0.0)
    assert (same.lat, same.lon, same.alt_ft, same.ground) == (1.0, 2.0, None, False)
