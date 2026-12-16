from helpers import surface

from adsb_trust.drift.measure import Message
from adsb_trust.drift.stops import StopFinder
from adsb_trust.iq.traffic import acquisition_squitter, airborne_position, airborne_velocity

HERE = (41.98, -87.9)


def finder(min_stop_s: float = 30.0) -> StopFinder:
    return StopFinder(HERE, min_stop_s, 15.0)


def squitter(t: float) -> Message:
    return Message(t, "de0001", bytes.fromhex(acquisition_squitter(0xDE0001)))


def feed(f: StopFinder, times: range, **kw: float) -> list[tuple[float, str]]:
    out = []
    for t in times:
        out += f.add(surface(float(t), odd=bool(t // 5 % 2), **kw))  # type: ignore[arg-type]
    return [(r.message.t, r.stop) for r in out]


def test_messages_count_once_the_stop_is_confirmed() -> None:
    f = finder()
    assert feed(f, range(0, 30, 5)) == []
    got = feed(f, range(30, 41, 5))
    assert got == [(float(t), "de0001/1") for t in range(0, 41, 5)]


def test_unconfirmed_messages_are_dropped_when_it_moves() -> None:
    f = finder()
    feed(f, range(0, 41, 5))
    assert f.add(squitter(42.0)) == []
    assert f.add(surface(43.0, moving=True)) == []
    got = feed(f, range(45, 91, 5))
    assert got[0] == (45.0, "de0001/2") and all(s == "de0001/2" for _, s in got)


def test_waiting_squitter_is_confirmed_by_the_next_position() -> None:
    f = finder()
    feed(f, range(0, 41, 5))
    f.add(squitter(42.0))
    assert feed(f, range(45, 46)) == [(42.0, "de0001/1"), (45.0, "de0001/1")]


def test_take_off_silence_and_new_place_end_a_stop() -> None:
    airborne = bytes.fromhex(airborne_position(0xDE0001, 41.98, -87.9, 2000, odd=False))
    f = finder()
    feed(f, range(0, 41, 5))
    f.add(Message(42.0, "de0001", airborne))
    f.add(Message(43.0, "de0001", bytes.fromhex(airborne_velocity(0xDE0001, 100, 0, 0))))
    assert feed(f, range(45, 70, 5)) == []
    assert feed(f, range(300, 340, 5))[0] == (300.0, "de0001/3")
    moved = feed(f, range(340, 400, 5), lat=41.981)  # 111 m further on, still "stopped"
    assert moved[-1][1] != "de0001/3"
