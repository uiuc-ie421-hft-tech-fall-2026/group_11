import numpy as np

from spoof_suite.sim.rf import PathLoss, fixed


def test_path_loss_shape() -> None:
    pl = PathLoss(sigma_db=0.0)
    assert abs((pl.mean(20_000) - pl.mean(40_000)) - 6.02) < 0.01
    rng = np.random.default_rng(1)
    assert pl.sample(10, rng) == 0.0  # clipped at 0 dBFS
    assert pl.sample(1e9, rng) == -50.0


def test_noise_reproducible() -> None:
    pl = PathLoss()
    a = [pl.sample(100_000, np.random.default_rng(3)) for _ in range(3)]
    assert len(set(a)) == 1
    assert fixed(5.0) == 0.0 and fixed(-80) == -50.0
