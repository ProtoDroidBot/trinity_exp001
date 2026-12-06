# Watch a tumbling U split into three pieces

[Step through the U-shaped solid in Trinity](../../../demos/portal-voxel-u/replay.html). The violet ring marks each open mouth. A teal bridge joins a blue arm and a green arm. At 1.60 s the portal closes across both arms. The connected base stays at A. Two detached pieces tumble separately at B. The retained stubs keep their original colors. Orange hatching marks the four exposed sections.

## Render from the workspace root

```powershell
$trace = Join-Path $PWD 'build/voxel-portal-u/trajectory.json'
python build/run-destiny-python.py -m destiny.portal_voxel_bar $trace --u-shape
.\trinity_exp001\examples\portal_voxel_cut\Run.ps1 -Trajectory $trace -OutputDirectory build/voxel-portal-u/native
```

The launcher uses the [prepared native Windows build](../../doc/fixed-portal.md), locally staged unit-cube CMF, Trinity shader compiler and DX11 software device. Use distinct output directories to retain several runs. Reusing one replaces the named outputs.

## What the two cameras measure

The opening cuts across the separated arms, leaving empty space between them. [`diagonal_mesh.py`](diagonal_mesh.py) removes the faces shared by neighboring cells and checks how the remaining surface patches connect along complete edges. The base is one connected shell with two separate orange sections. Each detached arm is a separate closed shell with one matching section. The two sides of each cut have the same area, about 2.106534 m².

| Body | Visible at | Exterior triangles | Enclosed volume | Cut regions |
| --- | --- | ---: | ---: | ---: |
| Original U (100) | Both mouths while open | 212 | 34 m³ | 0 |
| Base and stubs (101) | A | 160 | 21.839448 m³ | 2 |
| Blue arm (102) | B | 66 | 7.822194 m³ | 1 |
| Green arm (103) | B | 46 | 4.338358 m³ | 1 |

Both arms share one native depth buffer at B. In each of the 61 post-closure samples, `only-102` and `only-103` controls draw one arm at a time with the same camera. Their individual silhouettes stay at least 73 pixels apart horizontally in this capture. The fixed reference grid behind the U is spaced every two metres. In `render.json`, `shells` records connectivity, volumes and areas. Each frame's `bodies` lists body IDs, projected centers of mass, bounds, rotations and cut-face normals per camera.

The U uses its original grid axes as its reference. The main trajectory lets all three fragments tumble freely. To check any one body in isolation, add `--control-id 101`, `--control-id 102` or `--control-id 103` to the U export and use a different filename. The diagnostic changes only the selected body's angular velocity at tick 60.

## Earlier oblique bar capture

```powershell
$trace = Join-Path $PWD 'build/voxel-portal-oblique/trajectory.json'
python build/run-destiny-python.py -m destiny.portal_voxel_bar $trace --spin --close-tick 31
.\trinity_exp001\examples\portal_voxel_cut\Run.ps1 -Trajectory $trace -OutputDirectory build/voxel-portal-oblique/native
```

Open matching PNGs from the `A` and `B` folders or [step through the oblique cut](../../../demos/portal-voxel-oblique/replay.html). The capture contains 101 pairs of 480 × 320 render-target readbacks at 25 simulation ticks per second. Use another `--close-tick` to sample the same spin at a different 40 ms tick while material straddles the opening. Choose separate output paths to keep both runs. Tick 53 cuts eleven cells after the center has crossed. Ticks 9 and 75 each separate a tiny tetrahedral chip that covers only a few pixels in the wide view.

| Tick | What to look for |
| --- | --- |
| 0 | The entire 2 × 2 × 4 bar spins as it approaches A. B is empty. |
| 30 | Both mouths show material from one moving body. The opening clips the exterior faces. |
| 31 | At 1.24 s the rings disappear. A retains 12.301946 m³ and B gets 3.698054 m³. The orange faces expose a cut across all three grid axes. |
| 60–100 | The two fragments tumble freely. Their orange faces turn out of sight as each piece rolls past its camera. |

## Rotating bodies

The recorded shapes use each body's center of mass as the origin. The oblique bar starts with the same tumbling motion as the [earlier spin capture](../../../demos/portal-voxel-spin/). Its reference mesh has a 45° yaw. Each child's reference mesh includes the actual attitude sampled at closure. [`capture.py`](capture.py) applies the recorded active `[x, y, z, w]` quaternion to every Trinity mesh transform. It rotates the vertices and outward normals by the same amount when projecting bounds and testing which faces point toward the camera.

While the portal is open, the reference mesh for B already includes the portal half-turn `H`. If the parent's rotation is `R`, the B draw applies `H R H⁻¹` to those vertices. This gives the same result as rotating the whole bar first and then transferring it. At closure both children start with identity rotations relative to their new reference meshes. Each then receives its own recorded attitude and translation. There is no later velocity change in this recording.

The `rotations` and `capNormals` entries in `render.json` record the attitude and cut-face normal used at each endpoint. A back-facing cap disappears naturally. At ticks 0, 30, 31, 60 and 100, `noRotation` controls use the same center positions while holding the shapes in their closure attitudes. At closure they match the ordinary frames. Later differences isolate changes due to rotation. The simulation's optional `--spin-control` is a separate diagnostic that perturbs only the exit's spin.

## Oblique mesh verification

At tick 31 the plane normal in the bar's grid is approximately `(-0.413299, -0.286623, 0.864310)`. Seven voxels intersect the plane. The game host clips each cell as a convex polyhedron and records its outward-wound face loops in body-relative coordinates. At both ends the cut contains two triangles, three quadrilaterals and two pentagons. Triangulating those polygons gives 14 triangles on each new surface.

[`diagonal_mesh.py`](diagonal_mesh.py) removes shared interior faces and triangulates the remaining polygons. It undoes the endpoint transform, the parent's sampled rotation and the reference yaw to recover each point's original voxel coordinates. [`VoxelPatch.fx`](VoxelPatch.fx) uses the unit cube's indexed square to submit each planar quad or triangle to Trinity. All three original coordinates vary across an oblique cap. Interpolating them lets the material draw seams exactly at voxel boundaries, leaving internal triangle diagonals invisible. After closure each mesh follows its own center of mass with the mouth clip disabled.

`render.json` records the following checks under `shells`. Each edge must occur twice with opposite directions. For each closed mesh the renderer sums the signed tetrahedral volumes `dot(a, cross(b,c)) / 6` over the exterior triangles before conversion to GPU floats. This calculation is independent of the recorded per-cell volumes.

| Mesh | Exterior triangles | Signed volume | New cut area |
| --- | ---: | ---: | ---: |
| Parent | 80 | 16 m³ | 0 |
| A | 80 | 12.301946 m³ | 4.627971 m² |
| B | 48 | 3.698054 m³ | 4.627971 m² |

Volumes and areas are rounded to six decimal places. The two child volumes sum to 16 m³. The equal areas measure opposite sides of the same cut. The count and number of vertices of each original cap polygon are preserved in `capPolygons` and `capVertexCounts`.

Omit `--close-tick` to reproduce the earlier 1.60 s spin cut, or use `--diagonal` alone for the [non-spinning demonstration](../../../demos/portal-voxel-diagonal/). Both earlier cases cut the bar at 45° yaw with no pitch or roll at closure and use extruded XZ polygons. They yield 10 m³ and 6 m³.

## Earlier axis-aligned captures

To reproduce the [half-cell capture](../../../demos/portal-voxel-half-cut/), use `--nose-depth 0.5` instead of `--diagonal` and choose a separate output path. Omit the geometry argument for the [original grid-face cut](../../../demos/portal-voxel-cut/).

[`capture.py`](capture.py) draws the cells of the parent or fragment IDs present in each recorded Destiny tick. In a straddle it applies the fixed half-turn to the exit copy and uses a vertex clip distance at the mouth. At closure the renderer builds cuboids from the recorded sizes and offsets. Four original voxel IDs have material at both endpoints. Each contributes a half-cube to A and a half-cube to B. A face inside an original voxel becomes a cut face, as does an original grid face whose neighbor belongs to the other fragment. Faces shared within one fragment stay hidden.

The [cuboid material](VoxelSurface.fx) uses the piece's true dimensions and its offset within the original cell to retain the metre grid on the teal hull. Both color and depth draw the same faces. After closure the clip plane is disabled. All geometry, including the orange cross-sections, travels with each Destiny body.

## Camera and controls

The camera and cell transforms use coordinates relative to the viewed endpoint. The 50-million-metre offset is subtracted before conversion to Trinity's render floats. For a different closure tick, the recorder checks projected vertex positions over the whole run before drawing. If the solid would reach the edge of the image, it reframes that endpoint once, including the open ring. Both cameras stay fixed for all 101 frames. The chip keeps its physical dimensions even when it becomes too small to resolve reliably.

Each panel is a local inspection view of its endpoint. These cameras do not render the remote room through the mouth, cast shadows, or simulate collisions. The native Destiny ballpark supplies the body IDs, positions and velocities. The game-host rigid-body integrator supplies the recorded rotations. Trinity applies no independent animation or integration.

`render.json` includes the backend ID, input SHA-256, fixed camera poses, projected bounds, filenames and control samples. In `controls/`, matching `empty` PNGs omit all cells, and `noCaps` PNGs suppress only the newly exposed faces. Compare the last open tick and the first closed tick to isolate the two sides of every cut. The copied `trajectory.json` is the exact input to this render.
