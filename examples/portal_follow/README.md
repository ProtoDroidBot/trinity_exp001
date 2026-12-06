# Follow a ship through a fixed portal

Run the following command from the prepared Carbon workspace in Windows PowerShell. It opens a live window, draws the corvette and its surroundings with the native Trinity DX11 software device, then opens a frame-by-frame replay.

```powershell
.\trinity_exp001\examples\portal_follow\Run.ps1 -Live -Play
```

Omit `-Live` for an unattended capture, or omit `-Play` to leave the browser closed. The window presents each newly rendered frame, so its speed depends on the workstation. The video plays at 30 fps. The launcher also accepts `-OutputDirectory` and `-MediaPython`. Repeat runs replace the named demo outputs in that directory.

## What to watch

The copper corvette approaches the ring at A. A green beacon and an orange cargo crate are at B. The camera stays 3.90 units behind the ship along its direction of travel, with a small lateral and vertical offset. While the ship is at B and the eye is still at A, you see the ship through the entrance. When the eye crosses its own plane, the camera pose rotates by the same half-turn as the ship. The direct view of B takes over. The camera never interpolates through the physical distance between the two endpoints.

| Transition | Frames (zero-based) | When to inspect the recording |
| --- | --- | --- |
| Ship center moves to B | 35 → 36 | 1.167–1.200 s |
| Camera moves to B | 47 → 48 | 1.567–1.600 s |

The fixed offsets and camera attitude make the handoff easy to examine. The ship pose comes from a fresh Destiny client-curve sample on every draw. The scene uses an existing locally installed corvette mesh and a simple demo material. The exit is a purpose-built test bay.

## Recording and checks

Default output is `build/portal-follow/` in the parent workspace.

| File | Use |
| --- | --- |
| `portal-follow.mp4` | All 76 native frames at 30 fps, with ship and camera locations labeled below the picture. |
| `replay.html` | Standalone, lossless frame viewer. Jump to either crossing, step forward or back, slow playback, or overlay predicted and measured beacon positions. The file includes its images and works offline. |
| `portal-follow.gif` | Smaller looping preview with fewer frames. Use the MP4 or replay to inspect an individual crossing frame. |
| `frames/`, `trajectory.json` | Original 640 × 360 PNGs, native ship and camera poses, portal geometry and crossing brackets. |
| `verification.json` | [Independent beacon measurements](../../tests/portal/verify_follow.py) for every frame, including the displacement error at each crossing. |
| `controls/`, `hull-visibility.json` | [Seven paired renders](../../tests/portal/verify_hull.py) with only the hull hidden, used to check that the corvette actually contributes visible pixels, including when the camera and ship are on opposite sides. |
| `split-review.html`, `split-hull-parts.png` | Magnified, lossless crops of the isolated entrance half, isolated exit half, finished chase frame and uncut reference. The viewer includes samples one millisecond apart. |
| `controls/split/`, `split-silhouette.json` | The [split verifier](../../tests/portal/verify_split_hull.py) compares whole-frame masks at every overlapping movie frame and around the native center crossing. It also checks the union of both isolated cuts with the portal surface disabled. |

Watch the stern as the center crosses. The bow is already visible through the entrance while the stern is still in front of it. The [split hull binding](../../python/fixed_portal_hull.py) transfers the rendered hull progressively while Destiny transfers the ship center once. The camera enters later, and the same geometry then appears in the direct view of the bay. Open `split-review.html` to step across the transfer in one-millisecond increments.

![Isolated entrance and exit geometry, final chase frame and uncut reference at the first sample with the center at B](../../doc/images/split-hull-crossing.png)

At 1.167 s and 1.168 s the finished outline covered exactly the same 2,880 pixels. Across five overlapping movie frames and five finer samples, intersection-over-union with the uncut silhouette was at least **99.93%**. The two isolated cuts covered exactly the full reference mask in all ten samples. At movie frame 36 the earlier whole-mesh render missed 463 reference pixels. The corrected render missed one edge pixel. A small clearance between adjacent ring segments also removes unrelated flicker from coplanar faces in the test bay.

To compare a new run with a saved capture made before the fix, pass `-LegacyCapture <previous-output-directory>` to the launcher and select a different `-OutputDirectory`. The optional comparison requires the original native frames, camera poses and hull-hidden control PNGs. It rejects captures that use different poses.

## Dependencies

The [launcher](Run.ps1) uses the workspace's compiled Blue host, the Trinity DX11 module, the active `destiny_exp001_mergehere` build with `GetFixedPortalTraversal`, and its `_destiny_portal_probe` client-curve test extension. It checks for the compiled FixedPortal effect and uses Trinity's shader compiler to stage the [level and clipped hull materials](../../tests/portal/follow-material/README.md) if needed. The local `build/trinity-render-check/res` mount supplies the unit cube, Dataist corvette and standard effects. These client resources are not included in this repository. See the parent workspace's `build/trinity-render-check/validation.md` for its native build and cache setup.

Rendering and measurement need no external service. MP4 and GIF packaging uses Pillow and PyAV with the libx264 encoder. On this workstation those are available in `build/portal-follow-tools`. To use another installation, pass `-MediaPython C:\path\to\python.exe`. If you're working outside this workspace layout, supply the equivalent mount and native module directories to [the capture script](../../tests/portal/native_follow_capture.py) in a Blue Exefile host.
