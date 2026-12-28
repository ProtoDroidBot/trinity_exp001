# One-hop portal in the EVE space scene

The space render driver can show opaque geometry at the other end of Destiny's fixed portal pair. The driver renders the same loaded scene from a linked camera into an HDR texture, then samples that texture through a circular opening in the main view. The opening writes local plane depth. Nearer opaque objects hide it and local transparency draws afterward.

The [DirectX 12 implementation guide](fixed-portal-dx12.md) traces the capture and aperture draw through TrinityAL and includes the native RTX 5090 frame, pixel measurements and reproduction commands.

![Native Trinity scene, first with the portal disabled and then with the same camera looking through the entrance](images/one-hop-native.png)

These are render-target captures from the native Blue space-scene job. The grid and white cube are at the exit. The cube marks the ship's post-crossing position. The green column stands in front of the entrance and hides part of the grid.

## Cross-system previews

`driver.ConfigureSystemPortal(linked, ax, ay, az, bx, by, bz, radius, spherical)` accepts a private `EveSpaceScene` with no ballpark. The main scene owns the entrance and renders normally. Place preview objects in the linked scene relative to the exit, subtracting B exactly once in double precision. The two absolute centers may coincide because they belong to different solar systems.

Render the detached background and opaque objects before gathering lights for the active scene. A disk uses one view. A sphere requires six complete views. The driver increments `GetSystemPortalRenderCount()` once after the composite and main frame succeed. Compare its value with the value recorded before configuring a new pair. The main view also advances `GetSceneRenderCount()` independently, so the pilot camera can wait for a live frame when reverting from the detached preview.

Changing the driver scene, clearing the pair or configuring a local pair releases the linked scene. Both counters remain cumulative for the lifetime of the driver. The [native scene test](../tests/portal/native_scene_smoke.py) checks the detached marker, equal and distant coordinates, both shapes, and teardown.

## Spherical portals

For the [3767371 server commands](../../3767371custom3_portals/docs/FRONTIER_PORTALS.md), use `/portal arm sphere 250` for a 250 m radius, or `/portal test sphere 250` to start a flight. Disks remain the default. For a standalone render job, call `driver.ConfigureSphericalPortalPair(ax, ay, az, bx, by, bz, radius)` with two absolute centers separated by more than twice the common radius. `ClearFixedPortalPair()` clears either shape. The [park bridge](../python/fixed_portal_bridge.py) selects the matching method for parks with a spherical pair.

The [driver](../trinity/Eve/EveSpaceSceneRenderDriver.cpp) selects the nearest visible opening whose eye is outside the sphere. It captures the loaded scene at the exit center in six 90° views each frame, each at most 512 × 512 pixels. These faces include sky and opaque geometry. They exclude recursive portal views. All six leases stay alive through the local opaque pass and the [sphere draw](../trinity/Eve/EveFixedPortalComposite.cpp). A failed capture skips the entire aperture.

The sphere mesh encloses the mathematical surface. The [managed effect](../shaders/Managed/Space/System/FixedPortal.fx) intersects each eye ray with the sphere, writes the near surface's reversed depth, and adds a narrow rim. At the hit normal `n`, it reflects the incoming ray in the tangent plane, then flips world X. The server applies this same rotation to velocity and attitude. At a +Z hit this is the disk half-turn. The spherical crossing point maps to the exit surface with X flipped. Approaching from any side works.

The six views share one origin, so the sky is directionally correct and nearby objects have approximate parallax. Geometry between the face near planes and the exit shell can be visible. The capture uses whatever the client already has in its scene. It does not request another system or stream remote objects. The planar split-hull demo remains disk-only.

## Follow the ship through the opening

Run the [chase-camera demo](../examples/portal_follow/README.md) to watch a corvette traverse the pair. The demo samples the native Destiny client curve as each frame is drawn. Its camera stays behind the ship and crosses the plane about 0.4 seconds later. The recording includes both the view through the entrance and the direct view after the camera arrives. The offline replay lets you step between those frames.

### A hull that straddles the opening

The [Trinity hull binding](../python/fixed_portal_hull.py) places two render instances of the same rigid mesh at poses related by the portal half-turn. The instance at A keeps the part of the hull on A's positive-Z side. The instance at B keeps the complementary part. The cut is expressed in authored mesh coordinates, including the mesh pivot, orientation and scale. A shader clip distance cuts triangles at the plane in both the opaque and depth passes. Once the bounds clear the opening, Trinity draws a single whole hull again. Destiny still simulates only one ball.

Use separate effect parameters per instance. The [shader integration guide](../tests/portal/follow-material/README.md) shows how to add the plane to a rigid hull material. The chase obtains the accepted passage from `park.GetFixedPortalTraversal(ship.id, nativeSampleTime)` so proximity to a portal alone cannot make a second ship appear. The [silhouette test](../tests/portal/verify_split_hull.py) compares the final rendered outline with an independently drawn, uncut corvette at the same apparent pose.

## Enable it in a space-scene job

Use a Blue host with this Trinity build, the Destiny build that exposes `GetFixedPortalPair()`, and the [compiled aperture effect](../shaders/Managed/Space/System/FixedPortal.fx) in its resource path. For DX11 the high-quality effect resolves to `res:/Graphics/Effect.dx11/Managed/Space/System/FixedPortal.sm_hi`. Compile the other quality tiers if the host uses them.

For an existing space driver, render job and ballpark with one eligible ship:

```python
from fixed_portal_bridge import install_fixed_portals

driver.scene.ballpark = park
driver.antiAliasingQuality = 0       # Disabled
driver.enableUpscaling = False
assert park.ConfigureFixedPortalPair(ship.id, 0, 0, 0, 100, 0, 60, 4)
binding = install_fixed_portals(job, driver)
```

The job must already contain the step that executes `driver`. The [binding](../python/fixed_portal_bridge.py) reads the scene's current park immediately before that step, including after a park or pair replacement. The driver subtracts the scene's double-precision render origin after the scene update. `binding.set_enabled(False)` disables the visual without affecting flight. Use `binding.close()` when removing the job. Clearing the Destiny pair removes the opening on the next refresh.

## Disk crossing and drawing rules

- Both apertures face world +Z. A viewer on the positive-Z side sees through the entrance. The camera and ship use the same 180-degree turn about Y. The [linked camera](../trinity/Eve/EveFixedPortalCamera.h) preserves screen X, Y and W and changes the depth projection to clip triangles at the exit plane. This also works when the viewer looks across the opening at an angle.
- The driver updates the scene once, draws the exit first, then draws the [depth-tested disk](../trinity/Eve/EveFixedPortalComposite.cpp) after local opaque geometry and before transparency. The destination view does not draw another portal. If both front faces are visible, the nearer eligible disk gets the view.
- The portal view draws the scene's nebula, starfield and opaque space objects with an ordinary perspective camera. Active TAA, upscaling or debug visualization suppresses the portal. An unavailable effect, invalid camera or an aperture below floating-point resolution also leaves the ordinary scene visible. The rigid hull cut is verified in DX11 color and depth. Transparent materials, temporal effects, animated hulls and through-portal picking remain outside this prototype.

## Verify the alignment

The [native scene test](../tests/portal/native_scene_smoke.py) creates a windowless Trinity DX11 device in Blue, attaches a real Destiny park to an `EveSpaceScene`, and submits its driver through a recurring render job. A cube marks the ship's actual post-crossing position. The test reads back portal-off and portal-on frames and measures **all** newly bright pixels. On a 384 × 256 target the centroid was 0.34 pixels from the expected position head-on and 0.28 pixels away after translating the camera. Both views had 132 marker pixels and zero changed pixels outside the aperture tolerance. This run used the compiled portal effect and client cube and material assets from a local resource mount.

The scene test also renders two camera positions within one Blue simulation tick and compares each with its reference image. In the grid scene, all 2,514 interior pixels of the foreground column retained their exact RGB values. Its simple visualizer material supplies a `Main` technique, so the fixture explicitly selects that technique for the scene depth prepass. Ordinary opaque materials must participate in the prepass to occlude the portal.

![Diagnostic DX11 raster readbacks with a head-on and strafed camera, with the transported ship center marked in gold](images/one-hop-fixed-portal.png)

The [DX11 WARP readback test](../tests/portal/portal_readback.cpp) uses the production camera projection and aperture shader with diagnostic geometry. The cyan pylons and the ship are at the exit. The rust-colored pylon is on the entrance side. The gold marker stays on the ship as the camera moves.

The [native Destiny fixture](../tests/portal/destiny_fixture.py) evolves matched parks with and without the portal and samples native client curves on either side of the crossing. With A at `(0, 0, 0)` and B at `(100, 0, 60)`, the one-second unported position was `(1, 0.5, -9.501483)`. The transported position was `(99, 0.5, 69.501483)`. The client curve was still on the source side at 167 ms and had emerged at 168 ms.

The readback test projects the unported control position through the main camera, draws the actual ship location on its physical side, and measures the centroid of the resulting gold pixels. The table gives the distance from the control projection, in pixels.

| 576 × 384 view | Before crossing, 167 ms | After crossing, 168 ms | End of tick |
| --- | ---: | ---: | ---: |
| Head-on | 0.23 | 0.27 | 0.14 |
| Camera strafed | 0.05 | 0.09 | 0.30 |

The same test checks that a source-side occluder survives the composite, every changed pixel matches the same exit-texture pixel, a fully wrong-side object contributes no pixels, and a triangle crossing the exit plane matches a geometrically clipped reference. With the eye only 0.0125 units from the entrance and a 0.05 near plane, the exit still filled all 221,184 pixels. This catches an opening that disappears one near-plane distance before the camera crosses.

To repeat the native Blue demo from this prepared Windows workspace, run `./build/run-portal-demo.ps1`. It saves the raw render targets, the side-by-side comparison and the pixel measurements. On another installation, run `tests/portal/native_scene_smoke.py RESOURCE_ROOT OUTPUT` in the Blue host with the Trinity and Destiny modules available. The resource mount must include the compiled portal effect, cube, visualizer materials and ordinary space-renderer effects.

To repeat the separate crossing readback, supply a matching Carbon Math package prefix and a compiler compatible with its libraries. Run the following commands from the parent workspace.

```powershell
$out = "$PWD/build/portal-visual"
New-Item -Force -ItemType Directory $out | Out-Null
python build/run-destiny-python.py "$PWD/trinity_exp001/tests/portal/destiny_fixture.py" "$out/destiny-crossing.txt"
cmake -S trinity_exp001/tests/portal -B $out -G "Visual Studio 18 2026" -A x64 -T v145 `
    "-DCMAKE_GENERATOR_INSTANCE=C:/Program Files (x86)/Microsoft Visual Studio/18/BuildTools,version=18.8.12021.73" `
    "-DCMAKE_PREFIX_PATH=$PWD/build/installed/x64-windows-145-internal" `
    "-DCMAKE_MAP_IMPORTED_CONFIG_RELEASE=Internal" "-DDESTINY_PORTAL_FIXTURE=$out/destiny-crossing.txt"
cmake --build $out --config Release
ctest --test-dir $out -C Release -V
```

The generator instance above is the one used with this workspace's cached libraries. Other installations should select the compiler that matches their Carbon Math binaries. The test writes raw PPM images of the ordinary main view, the exit target and the composite to `captures/` under that build directory. A full Trinity DX11 test configuration also registers this CTest when `DESTINY_PORTAL_FIXTURE` is supplied.
