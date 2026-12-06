# Watch a voxel bar break at portal closure

The two fixed cameras look across the plane at each endpoint. The violet ring marks an open mouth. Teal faces belong to the original hull. Orange hatching marks the cross-section exposed at closure. The metre grid and camera positions stay fixed through closure, so the subsequent motion can be compared against the same reference.

## Render from the workspace root

```powershell
$trace = Join-Path $PWD 'build/voxel-portal-spin/trajectory.json'
python build/run-destiny-python.py -m destiny.portal_voxel_bar $trace --spin
.\trinity_exp001\examples\portal_voxel_cut\Run.ps1 -Trajectory $trace -OutputDirectory build/voxel-portal-spin/native
```

The launcher uses the [prepared native Windows build](../../doc/fixed-portal.md), locally staged unit-cube CMF, Trinity shader compiler and DX11 software device. By default it writes to `build/voxel-portal-close/native`. Use `-OutputDirectory` to retain another capture. Reusing a directory replaces the named outputs.

Open matching PNGs from the `A` and `B` folders or [watch the packaged spin capture](../../../demos/portal-voxel-spin/). The capture contains 101 pairs of 480 × 320 render-target readbacks at 25 simulation ticks per second. Both cameras are stationary. Their elevated viewpoints reveal the diagonal where the portal intersects the bar's grid.

| Tick | What to look for |
| --- | --- |
| 0 | The entire 2 × 2 × 4 bar spins as it approaches A. B is empty. |
| 39 | Both mouths show material from one moving body. The opening clips the exterior faces. |
| 40 | The rings disappear. A retains 10 m³, and B gets 6 m³. Each orange section crosses eight voxels and measures 2√2 m wide by 2 m high. |
| 60–100 | The two fragments tumble freely. Their orange faces turn out of sight as each piece rolls past its camera. |

## Rotating bodies

The recorded shapes use each body's center of mass as the origin. Their reference axes describe the instant of closure. [`capture.py`](capture.py) applies the recorded active `[x, y, z, w]` quaternion to every Trinity mesh transform. It rotates the vertices and outward normals by the same amount when projecting bounds and testing which faces point toward the camera.

While the portal is open, the reference mesh for B already includes the portal half-turn `H`. If the parent's rotation is `R`, the B draw applies `H R H⁻¹` to those vertices. This gives the same result as rotating the whole bar first and then transferring it. At closure both children start with identity rotations relative to their new reference meshes. Each then receives its own recorded attitude and translation. There is no later velocity change in this recording.

The `rotations` and `capNormals` entries in `render.json` record the attitude and cut-face normal used at each endpoint. A back-facing cap disappears naturally. At ticks 0, 39, 40, 60 and 100, `noRotation` controls use the same center positions while holding the shapes in their closure attitudes. At closure they match the ordinary frames. Later differences isolate changes due to rotation. The simulation's optional `--spin-control` is a separate diagnostic that perturbs only the exit's spin.

## Diagonal mesh verification

At closure the 4 × 2 × 2 m bar has 45° yaw about Y and its center is 0.5/√2 m from the entrance plane. The cut crosses the grid diagonally at a constant height profile, so each retained cell can be represented by a convex XZ polygon extruded over the cell's Y interval. The earlier [non-spinning demonstration](../../../demos/portal-voxel-diagonal/) uses `--diagonal` to hold the same orientation for the full run.

[`diagonal_mesh.py`](diagonal_mesh.py) removes faces shared by adjoining prisms, keeps the new seam quads and triangulates the exterior. [`VoxelPatch.fx`](VoxelPatch.fx) uses the unit cube's indexed square to submit each planar quad or triangle to Trinity. The shader receives the actual body-relative corners and original cell coordinates. While the portal is open, the parent appears twice with a clip plane at each mouth. After closure each closed mesh follows its own center of mass. The orange section is part of the geometry and the mouth clip is disabled.

`render.json` records the following checks under `shells`. Each edge must occur twice with opposite directions. For each closed mesh the renderer sums the signed tetrahedral volumes `dot(a, cross(b,c)) / 6` over the exterior triangles before conversion to GPU floats. This calculation is independent of the recorded per-cell volumes.

| Mesh | Exterior triangles | Signed volume | New cut area |
| --- | ---: | ---: | ---: |
| Parent | 80 | 16 m³ | 0 |
| A | 76 | 10 m³ | 5.657 m² |
| B | 60 | 6 m³ | 5.657 m² |

The area is rounded to three decimals. Both child meshes have eight seam quads. The spin is timed so the plane is vertical in the bar's reference frame at the cut. An arbitrary closure attitude would require clipping full polyhedra.

## Earlier axis-aligned captures

To reproduce the [half-cell capture](../../../demos/portal-voxel-half-cut/), use `--nose-depth 0.5` instead of `--diagonal` and choose a separate output path. Omit the geometry argument for the [original grid-face cut](../../../demos/portal-voxel-cut/).

[`capture.py`](capture.py) draws the cells of the parent or fragment IDs present in each recorded Destiny tick. In a straddle it applies the fixed half-turn to the exit copy and uses a vertex clip distance at the mouth. At closure the renderer builds cuboids from the recorded sizes and offsets. Four original voxel IDs have material at both endpoints. Each contributes a half-cube to A and a half-cube to B. A face inside an original voxel becomes a cut face, as does an original grid face whose neighbor belongs to the other fragment. Faces shared within one fragment stay hidden.

The [cuboid material](VoxelSurface.fx) uses the piece's true dimensions and its offset within the original cell to retain the metre grid on the teal hull. Both color and depth draw the same faces. After closure the clip plane is disabled. All geometry, including the orange cross-sections, travels with each Destiny body.

## Camera and controls

The camera and cell transforms use coordinates relative to the viewed endpoint. The 50-million-metre offset is subtracted before conversion to Trinity's render floats. Each panel is a local inspection view of its endpoint. These cameras do not render the remote room through the mouth, cast shadows, or simulate collisions. The native Destiny ballpark supplies the body IDs, positions and velocities. The game-host rigid-body integrator supplies the recorded rotations. Trinity applies no independent animation or integration.

`render.json` includes the backend ID, input SHA-256, fixed camera poses, projected bounds, filenames and control samples. In `controls/`, matching `empty` PNGs omit all cells, and `noCaps` PNGs suppress only the newly exposed faces. At tick 39 the ordinary and cap-hidden images are identical. At tick 40 both comparisons reveal the new cross-sections. The copied `trajectory.json` is the exact input to this render.
