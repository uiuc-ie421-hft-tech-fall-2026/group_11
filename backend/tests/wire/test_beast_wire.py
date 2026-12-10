import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from adsb_trust.wire.beast import PAYLOAD_LEN, BeastFrame, BeastReader, encode_frame

# bytes drawn so that 0x1A shows up often
byte = st.one_of(st.just(0x1A), st.integers(0, 255))


@st.composite
def frames(draw: st.DrawFn) -> BeastFrame:
    ftype = draw(st.sampled_from([0x32, 0x33]))
    payload = bytes(draw(st.lists(byte, min_size=PAYLOAD_LEN[ftype], max_size=PAYLOAD_LEN[ftype])))
    mlat = int.from_bytes(bytes(draw(st.lists(byte, min_size=6, max_size=6))), "big")
    return BeastFrame(ftype, mlat, draw(byte), payload)


def test_escape_doubles_0x1a() -> None:
    raw = encode_frame(BeastFrame(0x32, 0x1A, 0x1A, bytes([0x1A] * 7)))
    assert raw[:2] == b"\x1a\x32"
    assert raw[2:].count(0x1A) == 2 * (1 + 1 + 7)


@settings(max_examples=200)
@given(st.lists(frames(), min_size=1, max_size=8), st.data())
def test_round_trip_any_split(fs: list[BeastFrame], data: st.DataObject) -> None:
    stream = b"".join(encode_frame(f) for f in fs)
    cuts = sorted(data.draw(st.lists(st.integers(0, len(stream)), max_size=10)))
    chunks = [stream[a:b] for a, b in zip([0, *cuts], [*cuts, len(stream)], strict=True)]
    reader = BeastReader()
    out = []
    for c in chunks:
        out.extend(reader.feed(c))
    assert out == fs
    assert reader.dropped_bytes == 0


def test_split_inside_escape() -> None:
    f = BeastFrame(0x33, 0x1A1A1A1A1A1A, 0x1A, bytes([0x1A] * 14))
    raw = encode_frame(f)
    reader = BeastReader()
    out = []
    for i in range(len(raw)):  # one byte at a time
        out.extend(reader.feed(raw[i : i + 1]))
    assert out == [f]


def test_resync_after_garbage() -> None:
    f = BeastFrame(0x32, 5, 9, bytes(range(7)))
    reader = BeastReader()
    assert reader.feed(b"\x00\xff\x1a\x99" + encode_frame(f)) == [f]
    assert reader.dropped_bytes == 4


def test_unescaped_0x1a_inside_frame_drops_that_frame() -> None:
    good = BeastFrame(0x32, 1, 2, bytes(7))
    broken = b"\x1a\x33" + bytes(3)  # truncated frame interrupted by the next frame start
    reader = BeastReader()
    assert reader.feed(broken + encode_frame(good)) == [good]
    assert reader.dropped_bytes == len(broken)


def test_heartbeat_detection() -> None:
    hb = BeastFrame(0x31, 0, 0, b"\x00\x00")
    assert hb.is_heartbeat
    assert not BeastFrame(0x31, 0, 0, b"\x12\x34").is_heartbeat


def test_encode_rejects_bad_payload() -> None:
    with pytest.raises(ValueError):
        encode_frame(BeastFrame(0x33, 0, 0, bytes(7)))
    with pytest.raises(ValueError):
        encode_frame(BeastFrame(0x35, 0, 0, bytes(7)))
