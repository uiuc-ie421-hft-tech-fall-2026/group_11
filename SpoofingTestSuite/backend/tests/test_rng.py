import os
import subprocess
import sys

from spoof_suite.rng import stable_hash, stream, streams


def test_streams_independent_of_other_keys() -> None:
    a1 = streams(42, ["atk-a", "atk-b"])["atk-a"].random(5)
    a2 = streams(42, ["atk-a", "atk-b", "atk-c"])["atk-a"].random(5)
    assert (a1 == a2).all()
    assert not (stream(42, "atk-a").random(5) == stream(42, "atk-b").random(5)).all()
    assert not (stream(42, "atk-a").random(5) == stream(43, "atk-a").random(5)).all()


def test_stable_hash_across_processes() -> None:
    code = "from spoof_suite.rng import stable_hash; print(stable_hash('x'))"
    env = dict(os.environ, PYTHONHASHSEED="12345")
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert int(out.stdout) == stable_hash("x")
