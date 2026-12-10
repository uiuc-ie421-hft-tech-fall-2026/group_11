import pytest
from _support import PROFILE

from adsb_trust.sim.profile import FieldProfile, load_profile


@pytest.fixture(scope="session")
def profile() -> FieldProfile:
    return load_profile(PROFILE)
