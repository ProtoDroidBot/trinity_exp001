"""Exercise the render callback with native Destiny and a recording render job.

Include Trinity's python/ directory and the rebuilt Destiny modules on
PYTHONPATH, then run this file with Destiny Exefile /py.
"""

from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

import destiny
from destiny.test.net.server.helpers import add_ball_to_park
from fixed_portal_bridge import install_fixed_portals


class _Driver:
    def __init__(self, park):
        self.scene = SimpleNamespace(ballpark=park)
        self.geometry = None
        self.accept = True

    def ConfigureFixedPortalPair(self, *coordinates):
        self.geometry = coordinates
        return self.accept

    def ClearFixedPortalPair(self):
        self.geometry = None


class TestFixedPortalBridge(unittest.TestCase):
    def setUp(self):
        park = self.new_park()
        self.driver = _Driver(park)
        self.head, self.tail = object(), object()
        self.render = SimpleNamespace(node=self.driver)
        self.job = SimpleNamespace(steps=[self.head, self.render, self.tail])
        with patch.dict(sys.modules, trinity=SimpleNamespace(TriStepPythonCB=lambda cb: cb)):
            self.binding = install_fixed_portals(self.job, self.driver)
        self.addCleanup(self.binding.close)
        self.refresh = self.job.steps[1]
        self.assertEqual(self.job.steps, [self.head, self.refresh, self.render, self.tail])

    def new_park(self):
        park = destiny.Ballpark()
        self.addCleanup(park.ClearAll)
        add_ball_to_park(park, ball_id=23)
        return park

    def test_current_scene_park_is_authoritative_every_frame(self):
        self.driver.geometry = "stale"
        self.refresh()
        self.assertIsNone(self.driver.geometry)
        # These absolute centers lose their fractions if narrowed before rebasing.
        values = (2.**43 + .125, 19., -2.**41 - .375,
                  2.**43 + 60.25, -45., -2.**41 - 350.5, 24.)
        self.assertTrue(self.driver.scene.ballpark.ConfigureFixedPortalPair(23, *values))
        self.refresh()
        self.assertEqual(self.driver.geometry, values)
        other_park = self.new_park()
        self.driver.scene = SimpleNamespace(ballpark=other_park)
        self.refresh()
        self.assertIsNone(self.driver.geometry)
        other = (0., 0., 0., 100., 0., 60., 4.)
        self.assertTrue(other_park.ConfigureFixedPortalPair(23, *other))
        self.refresh()
        self.assertEqual(self.driver.geometry, other)
        other_park.RemoveBall(23)
        self.refresh()
        self.assertIsNone(self.driver.geometry)
        self.driver.scene = None
        self.refresh()
        self.assertIsNone(self.driver.geometry)

    def test_authoritative_sphere_never_uses_the_disk_draw(self):
        snapshot = (23, (10., 0., 0.), (100., 0., 60.), 4.)
        park = SimpleNamespace(GetSphericalPortalPair=lambda: snapshot, GetFixedPortalPair=lambda: None)
        self.driver.scene.ballpark = park
        calls = []
        self.driver.ConfigureSphericalPortalPair = lambda *args: calls.append(args) or True
        self.refresh()
        self.assertEqual(calls, [(10., 0., 0., 100., 0., 60., 4.)])
        self.assertIsNone(self.driver.geometry)
        park.GetSphericalPortalPair = lambda: None
        park.GetFixedPortalPair = lambda: snapshot
        self.refresh()
        self.assertEqual(self.driver.geometry, calls[0])

    def test_toggle_close_and_invalid_renderer_do_not_change_simulation(self):
        values = (0., 0., 0., 100., 0., 60., 4.)
        park = self.driver.scene.ballpark
        self.assertTrue(park.ConfigureFixedPortalPair(23, *values))
        self.refresh()
        self.binding.set_enabled(False)
        self.assertIsNone(self.driver.geometry)
        self.refresh()
        self.assertIsNone(self.driver.geometry)
        self.assertIsNotNone(park.GetFixedPortalPair())
        self.binding.set_enabled(True)
        self.driver.accept = False
        self.refresh()
        self.assertIsNone(self.driver.geometry)
        self.driver.accept = True
        self.refresh()
        self.assertEqual(self.driver.geometry, values)
        self.binding.close()
        self.assertEqual(self.job.steps, [self.head, self.render, self.tail])
        self.assertIsNone(self.driver.geometry)
        self.refresh()
        self.assertIsNone(self.driver.geometry)
        self.assertIsNotNone(park.GetFixedPortalPair())
        with self.assertRaises(RuntimeError):
            self.binding.set_enabled(True)

    def test_failing_park_cannot_leave_stale_geometry(self):
        def fail():
            raise RuntimeError("park read failed")
        self.driver.scene.ballpark = SimpleNamespace(GetFixedPortalPair=fail)
        self.driver.geometry = "stale"
        with self.assertRaisesRegex(RuntimeError, "park read failed"):
            self.refresh()
        self.assertIsNone(self.driver.geometry)

    def test_ambiguous_or_missing_driver_leaves_job_unchanged(self):
        with patch.dict(sys.modules, trinity=SimpleNamespace()):
            for steps in ([], [self.render, self.render]):
                before = steps.copy()
                with self.assertRaises(ValueError):
                    install_fixed_portals(SimpleNamespace(steps=steps), self.driver)
                self.assertEqual(steps, before)


if __name__ == "__main__":
    unittest.main()
