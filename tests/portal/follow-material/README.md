# Clipping a ship at a portal

The follow capture uses two effects. Static geometry keeps its ordinary material. Each draw of the ship owns a [PortalFollowHull](PortalFollowHull.fx) effect with its own `PortalHullClipPlane` parameter. Sharing a mutable effect between the source and exit draws would give both copies the same plane.

The [shared shader include](../../../shaders/include/Carbon/SpaceScene/PortalHullClip.fxh) evaluates a plane in the original mesh's local coordinates. For a local vertex `p` and plane `(nx, ny, nz, d)`, the kept part satisfies `dot(p, n) + d >= 0`. The default `(0, 0, 0, 1)` keeps the entire ship. A plane of `(0, 0, 0, -1)` rejects the entire ship.

If the instance maps an authored vertex to `origin + L * p`, and a world-space plane retains `dot(worldPosition - pointOnPlane, worldNormal) >= 0`, supply `n = transpose(L) * worldNormal` and `d = dot(origin - pointOnPlane, worldNormal)`. Include the actual mesh offset, scaling and orientation in that conversion. The entry and exit draws of the rigid hull use opposite inequalities in the same authored coordinates.

### Adapting another hull effect

1. Include `Carbon/SpaceScene/PortalHullClip.fxh`. Add a `float` vertex output with semantic `SV_ClipDistance0` and assign `PortalHullClipDistance(localPosition)`. Evaluate at the geometry position expressed in the same coordinates used to construct the plane.
2. Use that vertex output in all relevant drawing techniques. This fixture shares a vertex shader between `Main` and `Depth`, including the depth-only pass with no pixel shader. Any shadow, picking, outline or motion-vector technique that needs the cut has to emit its own matching clip distance.
3. Set `PortalHullClipPlane` before each draw using its own effect instance. Retain one full instance outside the crossing. If skinning or displacement moves vertices, evaluate the plane on the posed position in a matching coordinate frame.
4. Ensure the lighting convention is continuous across the portal. This capture evaluates its simple face lighting in hull coordinates, so the half-turn at the exit does not produce a false brightness seam. Production materials can instead transform their physical light directions consistently.

This shader clips rasterized triangles at their intersection with the plane. It does not cap the exposed cross-section or change collision, targeting or damage geometry. The measured path here is DX11. Other backends need their own shader and readback checks.

The [native readback](../native_hull_clip_smoke.py) draws a red cube in front of a green one, then checks both complementary cuts with the driver selecting either `Depth` or `Main` during the prepass. The union must match the full red silhouette, the halves must be disjoint, and every removed red pixel must expose the green surface behind it.
