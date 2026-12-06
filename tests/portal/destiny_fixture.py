"""Write a real one-tick Destiny crossing for the DX11 portal readback test.

Run in the rebuilt Destiny Exefile host with /py destiny_fixture.py OUTPUT.
The first three lines contain the aperture geometry and both tick endpoints.
Two additional records bracket the live native client curve's crossing.
"""

import math
from pathlib import Path
import sys

import destiny
import _destiny_portal_probe as probe
from destiny.test.net.server.helpers import add_ball_to_park


def sample_crossing():
    a, b, radius = (0., 0., 0.), (100., 0., 60.), 4.
    control_park, portal_park, client_control, client_portal = parks = [destiny.Ballpark() for _ in range(4)]
    saved = destiny.settings.Get()
    try:
        settings = destiny.settings.GetDefault()
        settings.useIterativeCollision = True
        destiny.settings.Apply(settings)
        ships = []
        for i, park in enumerate(parks):
            park.isMaster = i < 2
            ego = add_ball_to_park(park, ball_id=7, is_free=False, is_massive=False)
            park.ego = ego.id
            ship = add_ball_to_park(park, ball_id=23, radius=0.5,
                                    mass=13000000., agility=0.9, max_velocity=100.,
                                    x=1., y=0.5, z=2., vx=0., vy=0., vz=-12.)
            ships.append(ship)
        for park in (portal_park, client_portal):
            if not park.ConfigureFixedPortalPair(ships[1].id, *a, *b, radius):
                raise AssertionError("Destiny rejected fixture geometry")
        _, a, b, radius = portal_park.GetFixedPortalPair()
        second = 10_000_000
        for park in parks:
            probe.tick(park, second)
        source, actual = [(s.x, s.y, s.z) for s in ships[:2]]
        expected = (b[0] - (source[0] - a[0]), b[1] + (source[1] - a[1]),
                    b[2] - (source[2] - a[2]))
        if not (source[2] < a[2] and actual[2] > b[2] and
                all(math.isclose(v, w, rel_tol=0., abs_tol=1e-6)
                    for v, w in zip(actual, expected))):
            raise AssertionError((source, actual, expected))
        before = after = None
        for ms in range(1, 1001):
            when = 2 * second + ms * 10_000
            p0, _ = probe.sample(ships[2], when)
            p, _ = probe.sample(ships[3], when)
            record = (ms,) + p0 + p
            if p[2] >= b[2]:
                after = record
                break
            before = record
        if before is None or after is None or after[0] - before[0] != 1:
            raise AssertionError("Native curve did not bracket one crossing in 1 ms")
        return a + b + (radius,), source, actual, before, after
    finally:
        for park in parks:
            park.ClearAll()
        destiny.settings.Apply(saved)


if __name__ == "__main__":
    rows = sample_crossing()
    Path(sys.argv[1]).write_text("".join(" ".join(format(x, ".17g") for x in row) + "\n"
                                        for row in rows), encoding="ascii")
