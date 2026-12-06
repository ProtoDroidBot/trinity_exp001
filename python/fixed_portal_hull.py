"""Draw a rigid opaque hull through one fixed Destiny portal pair.

Supply two EveRootTransforms in the same scene. Use the same geometry resource
and distinct effects with a PortalHullClipPlane vector parameter on each. The
shader must clip authored vertex positions in every participating pass. The
objects must have no parent, transform curves, or view-dependent modifiers.
"""

import math


_FULL = (0., 0., 0., 1.)


def _vec(value, count):
    result = tuple(float(x) for x in value)
    if len(result) != count or not all(math.isfinite(x) for x in result):
        raise ValueError("invalid finite vector")
    return result


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _cross(a, b):
    x, y, z = a
    i, j, k = b
    return y*k-z*j, z*i-x*k, x*j-y*i


def _rotate(q, v):
    cross = _cross(q[:3], v)
    twice = _cross(q[:3], cross)
    return tuple(x + 2*(q[3]*y + z) for x, y, z in zip(v, cross, twice))


def _pair(value):
    try:
        a, b, r = value
        a, b, r = _vec(a, 3), _vec(b, 3), float(r)
        dx, dy, dz = _vec(tuple(y-x for x, y in zip(a, b)), 3)
        if math.isfinite(r) and r > 0 and (dz != 0 or math.hypot(dx*.5, dy*.5) > r):
            return a, b, r
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _section_fits(points, radius):
    """Every vertex of the box/plane intersection must clear the circular rim."""
    for i, a in enumerate(points):
        for bit in (1, 2, 4):
            if i & bit:
                continue
            b = points[i | bit]
            if a[2] * b[2] > 0:
                continue
            if a[2] == b[2]:
                if max(math.hypot(*a[:2]), math.hypot(*b[:2])) >= radius:
                    return False
            else:
                t = a[2] / (a[2] - b[2])
                if math.hypot(a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1])) >= radius:
                    return False
    return True


class FixedPortalHull:
    """Place two render instances using a native center pose and an approved passage.

    native_bounds and pivot use authored mesh coordinates. The pivot is the
    point placed at the Destiny center and defaults to the bounds midpoint.
    Per-instance parameters must persist for the lifetime of the hull.
    """

    def __init__(self, primary, linked, primary_clip, linked_clip, native_bounds, scale, pivot=None):
        if primary is linked or primary_clip is linked_clip:
            raise ValueError("the two transforms and clip parameters must be distinct")
        lo, hi = (_vec(v, 3) for v in native_bounds)
        if any(a > b for a, b in zip(lo, hi)):
            raise ValueError("reversed mesh bounds")
        self.pivot = (_vec(pivot, 3) if pivot is not None else
                      tuple(a + (b-a)*.5 for a, b in zip(lo, hi)))
        self.scale = _vec((scale,)*3 if isinstance(scale, (int, float)) else scale, 3)
        if any(v <= 0 for v in self.scale):
            raise ValueError("mesh scale must be positive")
        self._pivot_scaled = tuple(p*s for p, s in zip(self.pivot, self.scale))
        self._corners = [tuple(((hi if i & (1 << j) else lo)[j] - self.pivot[j])*self.scale[j]
                               for j in range(3)) for i in range(8)]
        self.primary, self.linked = primary, linked
        self.primary_clip, self.linked_clip = primary_clip, linked_clip
        primary.scaling = linked.scaling = self.scale
        self._tail = None
        self._visible = True
        self._show(True, False)
        primary_clip.value = linked_clip.value = _FULL

    def _show(self, primary, linked):
        self._primary_active, self._linked_active = primary, linked
        self.primary.display = self._visible and primary
        self.linked.display = self._visible and linked

    def set_visible(self, visible):
        """Hide or restore precisely the instances used by the last update."""
        self._visible = bool(visible)
        self._show(self._primary_active, self._linked_active)

    def _place(self, obj, relative_position, q):
        obj.rotation = q
        offset = _rotate(q, self._pivot_scaled)
        obj.translation = tuple(a-b for a, b in zip(relative_position, offset))

    def update(self, position, rotation, side, pair=None, *, crossing_allowed=False,
               entrance=None, origin=(0., 0., 0.), ship_radius=0.):
        """Update before the scene draws, returning True when both halves are active.

        position, origin and both endpoint centers are absolute doubles.
        origin is the render origin for this sample. Supply the rotation in
        Trinity/Destiny (x,y,z,w) order. For an approved client tick use the
        entrance, current side, endpoints and radius from GetFixedPortalTraversal.
        On later samples pass the currently configured pair for this same ship
        (None if removed). A still-overlapping tail can finish onto its known
        exit while the center continues outward. Passing side=None on these
        samples uses the retained exit. A missing pair clears the history.
        Keep one helper per ship. Before Destiny approves the center crossing
        there is no prediction of a future split. Bounds can conservatively
        reject a mesh wider than the simulation sphere.
        """
        p, q, origin = _vec(position, 3), _vec(rotation, 4), _vec(origin, 3)
        norm = math.hypot(*q)
        if not 0 < norm < math.inf:
            raise ValueError("ship quaternion must have finite nonzero length")
        q = tuple(v/norm for v in q)
        self._place(self.primary, tuple(v-o for v, o in zip(p, origin)), q)
        self.primary_clip.value = self.linked_clip.value = _FULL
        self._show(True, False)
        tail = self._tail
        self._tail = None
        portals = _pair(pair)
        if portals is None:
            return False
        a, b, radius = portals
        if crossing_allowed and side not in ('A', 'B'):
            return False
        approved = crossing_allowed
        exit_side = None
        last_z = 0.
        if approved and entrance in ('A', 'B'):
            exit_side = 'B' if entrance == 'A' else 'A'
        elif not approved:
            if not tail or tail[0] != portals or (side is not None and side != tail[1]):
                return False
            _, exit_side, last_z = tail
            side = exit_side
        here, there = (a, b) if side == 'A' else (b, a)
        offset = tuple(v-c for v, c in zip(p, here))
        if not approved and offset[2] < last_z:
            return False
        if not 0 <= ship_radius < radius:
            return False
        if abs(offset[2]) <= ship_radius:
            section = math.sqrt(max(0., (ship_radius-abs(offset[2]))*(ship_radius+abs(offset[2]))))
            if math.hypot(*offset[:2]) + section >= radius:
                return False
        # Compute in aperture-relative doubles before conversion to any float
        # object property. Applying the half-turn negates the local Z distance.
        points = [tuple(a+b for a, b in zip(offset, _rotate(q, c))) for c in self._corners]
        low, high = min(v[2] for v in points), max(v[2] for v in points)
        if low >= 0:
            if approved and exit_side is not None and side != exit_side:
                self._tail = (portals, exit_side, 0.)
            return False
        if high <= 0:
            # A caller may use an off-center mount point outside the geometry.
            # Its center can still be on this side while the whole mesh is across.
            if any(math.hypot(*v[:2]) >= radius for v in points):
                return False
        elif not _section_fits(points, radius):
            return False
        if exit_side is not None:
            self._tail = (portals, exit_side, max(0., offset[2]) if side == exit_side else 0.)
        linked_position = tuple((v-o)+d for v, o, d in
                                zip(there, origin, (-offset[0], offset[1], -offset[2])))
        self._place(self.linked, linked_position, (q[2], q[3], -q[0], -q[1]))
        if high <= 0:
            self._show(False, True)
            return False
        # Plane in raw mesh coordinates. The native world transform applies
        # scale, then quaternion, then translation. Its pivot includes recentering.
        local_z = _rotate((-q[0], -q[1], -q[2], q[3]), (0., 0., 1.))
        normal = tuple(n*s for n, s in zip(local_z, self.scale))
        plane = normal + (offset[2] - _dot(normal, self.pivot),)
        self.primary_clip.value = plane
        self.linked_clip.value = tuple(-x for x in plane)
        self._show(True, True)
        return True
