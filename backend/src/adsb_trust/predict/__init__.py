"""Where will each aircraft be in 10 s to 2 minutes, and how good is a guess (Phase 15).

``geo``: a local flat frame in metres. ``track``: stored positions and velocities per aircraft.
``methods``: the predictors. ``evaluate``: scores them against what happened. ``data`` reads tracks
from the database and ``cli`` is ``adsbt predict``.
"""
