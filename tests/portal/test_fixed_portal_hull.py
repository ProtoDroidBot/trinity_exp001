"""Exercise per-instance transforms/clip data without loading a graphics device."""

import math
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from fixed_portal_hull import FixedPortalHull


IDENTITY = (0., 0., 0., 1.)
FULL = (0., 0., 0., 1.)
PAIR = ((0., 0., 0.), (1000., 50., 300.), 10.)


def make(bounds=((-1.,-1.,-1.),(1.,1.,1.)), scale=1., pivot=None):
    return FixedPortalHull(*[SimpleNamespace() for _ in range(4)], bounds, scale, pivot)


def world(obj, raw):
    # Independent row-vector rotation matrix, matching Trinity's S * R * T.
    x, y, z, w = obj.rotation
    rows = ((1-2*y*y-2*z*z, 2*x*y+2*z*w, 2*x*z-2*y*w),
            (2*x*y-2*z*w, 1-2*x*x-2*z*z, 2*y*z+2*x*w),
            (2*x*z+2*y*w, 2*y*z-2*x*w, 1-2*x*x-2*y*y))
    return tuple(obj.translation[j] + sum(raw[i]*obj.scaling[i]*rows[i][j] for i in range(3))
                 for j in range(3))


def signed(v, plane):
    return sum(a*b for a, b in zip((*v, 1), plane))


class TestFixedPortalHull(unittest.TestCase):
    def test_enable_disable_and_no_split_after_invalid_pair(self):
        hull = make()
        opts = dict(crossing_allowed=True, ship_radius=1.)
        self.assertFalse(hull.update((2,0,3), IDENTITY, 'A', PAIR, **opts))
        self.assertFalse(hull.linked.display)
        self.assertTrue(hull.update((2,0,.25), IDENTITY, 'A', PAIR, **opts))
        self.assertEqual(hull.primary_clip.value, (0,0,1,.25))
        self.assertEqual(hull.linked_clip.value, (0,0,-1,-.25))
        self.assertEqual(hull.linked.translation, (998,50,299.75))
        hull.set_visible(False)
        self.assertFalse(hull.primary.display or hull.linked.display)
        hull.set_visible(True)
        self.assertTrue(hull.primary.display and hull.linked.display)
        for pair, allowed in ((PAIR,False), (None,True), ((PAIR[0],PAIR[0],10),True),
                              ((PAIR[0],PAIR[1],float('nan')),True)):
            self.assertFalse(hull.update((2,0,.25), IDENTITY, 'A', pair, crossing_allowed=allowed))
            self.assertEqual(hull.primary_clip.value, FULL)
            self.assertEqual(hull.linked_clip.value, FULL)
            self.assertTrue(hull.primary.display)
            self.assertFalse(hull.linked.display)

    def test_reverse_rotated_scaled_recentered_mesh_with_distant_origin(self):
        a = (2.**40+1, 2.**40-2, -2.**40)
        b = (a[0]+1000, a[1]+50, a[2]+300)
        origin = (b[0]-16, b[1]+4, b[2]-10)
        p = (b[0]+.5, b[1]-1., b[2]+.125)
        q = (.2,-.4,.6,.8)
        pivot = (3.,-2.,6.)
        hull = make(((2.,-3.,5.),(5.,0.,8.)), (.3,.4,.6), pivot)
        self.assertTrue(hull.update(p, q, 'B', (a,b,10.), origin=origin, crossing_allowed=True))
        relative = tuple(p[i]-origin[i] for i in range(3))
        for got, expected in zip(world(hull.primary, pivot), relative):
            self.assertAlmostEqual(got, expected)
        for raw in [(2,-3,5), (3,-2,6), (5,0,8), (3.5,-1,5.5)]:
            primary, linked = world(hull.primary, raw), world(hull.linked, raw)
            offsets = tuple(primary[i]-(b[i]-origin[i]) for i in range(3))
            self.assertAlmostEqual(signed(raw,hull.primary_clip.value), offsets[2])
            self.assertAlmostEqual(signed(raw,hull.linked_clip.value), -offsets[2])
            for i, sign in enumerate((-1,1,-1)):
                self.assertAlmostEqual(linked[i], (a[i]-origin[i])+sign*offsets[i])

    def test_switched_native_center_keeps_same_half_at_each_endpoint(self):
        hull = make()
        p, q = (.2,-.4,.1), (.2,.2,-.4,.7)
        self.assertTrue(hull.update(p, q, 'A', PAIR, crossing_allowed=True))
        before = [world(hull.primary, (0,1,-1)), world(hull.linked, (0,1,-1)),
                  hull.primary_clip.value, hull.linked_clip.value]
        q2 = (q[2], q[3], -q[0], -q[1])
        p2 = (1000-p[0], 50+p[1], 300-p[2])
        self.assertTrue(hull.update(p2, q2, 'B', PAIR, crossing_allowed=True))
        after = [world(hull.linked, (0,1,-1)), world(hull.primary, (0,1,-1)),
                 hull.linked_clip.value, hull.primary_clip.value]
        for x, y in zip(before, after):
            self.assertLess(math.dist(x, y), 1e-8)

    def test_model_and_sphere_clearance_are_independent(self):
        hull = make()
        # AABB cross-section actually clips the rim although the center fits.
        self.assertFalse(hull.update((8.96,0,0), IDENTITY, 'A', PAIR, crossing_allowed=True))
        self.assertTrue(hull.update((8.90,0,0), IDENTITY, 'A', PAIR, crossing_allowed=True))
        # A sufficiently large simulation radius must still suppress a split.
        self.assertFalse(hull.update((8,0,0), IDENTITY, 'A', PAIR,
                                     crossing_allowed=True, ship_radius=2))
        self.assertFalse(hull.linked.display)

    def test_off_center_mesh_entirely_through_stays_single_and_is_recoverable(self):
        hull = make(((-.2,-.2,-2.),(.2,.2,-1.)), pivot=(0,0,0))
        self.assertFalse(hull.update((0,0,.25), IDENTITY, 'A', PAIR, crossing_allowed=True))
        self.assertFalse(hull.primary.display)
        self.assertTrue(hull.linked.display)
        self.assertEqual(hull.linked_clip.value, FULL)
        hull.set_visible(False)
        hull.set_visible(True)
        self.assertTrue(hull.linked.display)
        self.assertTrue(hull.update((0,0,1.5), IDENTITY, 'A', PAIR, crossing_allowed=True))
        self.assertTrue(hull.primary.display)

    def test_post_tick_tail_continues_until_clear_then_cannot_restart(self):
        hull = make()
        self.assertTrue(hull.update((.2,0,.2), IDENTITY, 'A', PAIR, entrance='A', crossing_allowed=True))
        q = (0.,1.,0.,0.)
        post = lambda z: (999.8,50,300+z)
        self.assertTrue(hull.update(post(.1), q, 'B', PAIR, entrance='A', crossing_allowed=True))
        self.assertTrue(hull.update(post(.3), q, None, PAIR))
        self.assertTrue(hull.update(post(.9), q, 'B', PAIR))
        self.assertFalse(hull.update(post(1.), q, 'B', PAIR))
        self.assertFalse(hull.update(post(.9), q, 'B', PAIR))
        self.assertEqual(hull.primary_clip.value, FULL)
        self.assertFalse(hull.linked.display)

    def test_retired_passage_cannot_follow_reversing_rejected_or_reconfigured_ship(self):
        q = (0.,1.,0.,0.)
        for next_pose, side, pair in [((1000,50,300.1),'B',PAIR),
                                       ((1000,50,300.3),'A',PAIR),
                                       ((1000,50,300.3),'B',None),
                                       ((1000,50,300.3),'B',(*PAIR[:2],9.))]:
            hull = make()
            self.assertTrue(hull.update((1000,50,300.2), q, 'B', PAIR,
                                        crossing_allowed=True, entrance='A'))
            self.assertFalse(hull.update(next_pose, q, side, pair))
            self.assertFalse(hull.update((1000,50,300.4), q, 'B', PAIR))

    def test_skipped_center_frame_can_finish_accepted_reverse_traversal(self):
        hull = make()
        self.assertFalse(hull.update((1000,50,301.5), IDENTITY, 'B', PAIR,
                                     crossing_allowed=True, entrance='B'))
        self.assertTrue(hull.update((0,0,.4), (0,1,0,0), None, PAIR))


if __name__ == '__main__':
    unittest.main()
