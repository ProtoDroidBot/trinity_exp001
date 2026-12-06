"""Render a Destiny-linked portal in a native DX11 Trinity job and read pixels.

Run in the Windows Blue Exefile host with Destiny and the DX11 Trinity module
on PYTHONPATH. Pass the mounted local resource folder and output folder.
The mount must contain the compiled FixedPortal effect and the client cube,
White effect and normal space-renderer resources. A blue.paths alias only
applies in this process. Images and measurements go to the output folder.
"""

import argparse
from pathlib import Path
import json
import math
import os
import sys


def run(resource_root, output):
    import blue
    import trinity
    import destiny
    from destiny.test.net.server.helpers import add_ball_to_park
    from fixed_portal_bridge import install_fixed_portals

    output.mkdir(parents=True, exist_ok=True)
    blue.paths.SetSearchPath("res", str(resource_root.resolve()) + os.sep)
    cube = "dx9/model/ui/creation/module_placeholder/unit_cube_1m.cmf"
    white = "Graphics/Effect/Managed/Space/Visualizer/White.fx"
    for real in (cube, "Graphics/Effect.dx11/Managed/Space/Visualizer/White.sm_hi",
                 "Graphics/Effect.dx11/Managed/Space/System/FixedPortal.sm_hi",
                 "Graphics/Effect.dx11/Managed/Space/PostProcess/ToneMapping.sm_hi"):
        if not (resource_root / real).is_file():
            raise FileNotFoundError(resource_root / real)

    width, height = 384, 256
    dev = trinity.TriDevice()
    dev.deviceType = trinity.TriDeviceType.SOFTWARE
    dev.CreateWindowlessDevice()
    park = destiny.Ballpark()
    park.isMaster = True
    ship = add_ball_to_park(park, ball_id=23, radius=0.5, mass=13000000.,
                            agility=0.9, max_velocity=100., x=1., y=.5, z=2., vz=-12.)
    if not park.ConfigureFixedPortalPair(ship.id, 0., 0., 0., 100., 0., 60., 4.):
        raise RuntimeError("Destiny rejected the pair")
    park.Evolve()
    position = (ship.x, ship.y, ship.z)
    assert abs(position[0] - 99.) < 1e-6 and position[2] > 60., position
    scene = trinity.EveSpaceScene()
    scene.ballpark = park
    def cube_mesh(effect):
        mesh = trinity.Tr2Mesh()
        mesh.geometryResPath = "res:/" + cube
        material = trinity.Tr2Effect()
        material.effectFilePath = "res:/" + effect
        area = trinity.Tr2MeshArea()
        area.effect, area.index, area.count = material, 0, 1
        mesh.opaqueAreas.append(area)
        return mesh

    def block(mesh, center, size):
        obj = trinity.EveRootTransform()
        obj.mesh, obj.translation, obj.scaling = mesh, center, size
        obj.boundingSphereRadius = .5 * math.sqrt(sum(v*v for v in size))
        scene.objects.append(obj)

    white_mesh = cube_mesh(white)
    block(white_mesh, position, (1., 1., 1.))
    view = trinity.TriView()
    projection = trinity.TriProjection()
    projection.PerspectiveFov(math.radians(60.), width / height, .1, 700.)
    view.SetLookAtPosition((0., 0., 10.), (0., 0., 0.), (0., 1., 0.))
    driver = trinity.EveSpaceSceneRenderDriver()
    driver.scene, driver.view, driver.projection = scene, view, projection
    driver.enableUpscaling, driver.enableDistortion = False, False
    driver.antiAliasingQuality = 0
    # Both stock visualizer materials contain only Main. With its usual
    # "Depth" selector the opaque prepass would skip these fixture objects.
    # Dispatch their vertex shaders under the native depth-only render state.
    driver.depthPassTechnique = "Main"
    driver.clearColor = (0.015, 0.025, 0.04, 1.)
    rt = trinity.Tr2RenderTarget(width, height, 1, trinity.PIXEL_FORMAT.B8G8R8A8_UNORM)
    step = trinity.Tr2StepExecuteRenderNode()
    step.node, step.destinationTarget = driver, rt
    job = trinity.TriRenderJob()
    job.steps.append(step)
    jobs = trinity.Tr2RenderJobs()
    jobs.recurring.append(job)
    dev.SetRenderJobs(jobs)
    link = install_fixed_portals(job, driver)

    def read_target(label=None):
        bitmap = trinity.Tr2HostBitmap(rt)
        if not bitmap.isValid or (label and not bitmap.Save(str((output / (label + ".png")).resolve()))):
            raise RuntimeError("failed to read or save render target")
        data, w, h, pitch = bitmap.GetRawData()
        assert (w, h) == (width, height)
        return b"".join(bytes(data[y * pitch:y * pitch + w * 4]) for y in range(h))

    def capture(label):
        for _ in range(3):
            blue.resMan.Wait()
            dev.Render()
        return read_target(label)

    silhouettes = {}

    def measure(name, eye_x, eye_y):
        view.SetLookAtPosition((eye_x, eye_y, 10.), (eye_x, eye_y, 0.), (0., 1., 0.))
        link.set_enabled(False)
        off = capture(name + "-off")
        link.set_enabled(True)
        on = capture(name + "-on")
        silhouettes[name] = {j for j in range(width * height) if min(on[4*j:4*j+3]) > 140}
        # TriView uses XMMatrixLookAtRH. Looking down -Z with +Y up makes
        # +X positive on screen. Undo the fixed half-turn to obtain the cube's
        # source-space image, then project relative to this camera's eye.
        focal = height / (2. * math.tan(math.radians(30.)))
        z = 10. + position[2] - 60.
        px = width / 2. + (100. - position[0] - eye_x) * focal / z
        py = height / 2. - (position[1] - eye_y) * focal / z
        opening_x = width / 2. - eye_x * focal / 10.
        opening_y = height / 2. + eye_y * focal / 10.
        hits = []
        exterior = 0
        aperture = 4. * focal / 10.
        for y in range(height):
            for x in range(width):
                i = (y * width + x) * 4
                diff = max(abs(on[i + k] - off[i + k]) for k in range(3))
                if math.hypot(x + .5 - opening_x, y + .5 - opening_y) > aperture + 2.:
                    if diff > 3:
                        exterior += 1
                # Search the whole frame. The predicted position never selects
                # pixels used to calculate the observed centroid.
                if min(on[i:i + 3]) > 140 and min(on[i + k] - off[i + k] for k in range(3)) > 50:
                    hits.append((x + .5, y + .5))
        center = [sum(p[k] for p in hits) / len(hits) for k in (0, 1)] if hits else None
        return dict(eye=[eye_x, eye_y, 10.], expected=[px, py], measured=center,
                    errorPixels=math.dist(center, (px, py)) if hits else None,
                    changedBrightPixels=len(hits), changedExteriorPixels=exterior)

    def room():
        # The long exit-side grid extends beyond the aperture on every edge.
        # Its clipped ends show the circular silhouette. The ship marker is
        # closer than the grid. The separate near-side block must hide both.
        view.SetLookAtPosition((0., 0., 10.), (0., 0., 0.), (0., 1., 0.))
        for k in range(-5, 6):
            block(white_mesh, (100. + 2*k, 0., 76.), (.11, 26., .18))
            block(white_mesh, (100., 2*k, 76.), (26., .11, .18))
        link.set_enabled(False)
        empty = capture("native-room-empty")
        link.set_enabled(True)
        clear = capture("native-room-unoccluded")
        green = cube_mesh("Graphics/Effect/Managed/Space/Visualizer/GreenScreen.fx")
        block(green, (-1.3, -1.6, 3.), (.55, 4.6, .4))
        link.set_enabled(False)
        off = capture("native-room-off")
        link.set_enabled(True)
        on = capture("native-room-on")
        inside, outside, stable, occluded, green_count, green_base, worst = 0, 0, 0, 0, 0, 0, 0
        foreground = set()
        differences = {}
        radius = 4. * height / (20. * math.tan(math.radians(30.)))
        for j in range(width * height):
            i = j * 4
            change = lambda a, b: max(abs(a[i+k] - b[i+k]) for k in range(3))
            if change(off, empty) > 30:
                x, y = j % width, j // width
                foreground.add((x, y))
                delta = change(on, off)
                differences[x, y] = delta
                stable += delta <= 3
                worst = max(worst, delta)
                # The bitmap is BGRA. The green foreground material has no
                # red or blue even at the shade variations along its edge.
                if off[i] == off[i+2] == 0 and off[i+1] > 100:
                    green_base += 1
                    green_count += on[i] == on[i+2] == 0 and on[i+1] > 100
                occluded += change(clear, empty) > 30
            if change(on, off) > 30:
                x, y = j % width + .5, j // width + .5
                if math.hypot(x - width/2., y - height/2.) <= radius + 2.:
                    inside += 1
                else:
                    outside += 1
        interior = {(x,y) for x,y in foreground if
                    all((x+dx,y+dy) in foreground for dx in (-1,0,1) for dy in (-1,0,1))}
        return dict(linkedPixels=inside, changedExteriorPixels=outside, foregroundPixels=len(foreground),
                    foregroundPixelsWithin3=stable, greenForegroundPixels=green_count,
                    originalGreenForegroundPixels=green_base,
                    maxForegroundChannelChange=worst, interiorPixels=len(interior),
                    exactInteriorPixels=sum(differences[p] == 0 for p in interior),
                    blockedGridPixels=occluded,
                    blockedInteriorGridPixels=sum(max(abs(clear[4*(y*width+x)+k] - empty[4*(y*width+x)+k])
                                                       for k in range(3)) > 30 for x,y in interior))

    def successive_renders():
        # Both calls issue a distinct Render/BeginFrame without yielding to
        # Blue. The physics tick and tick counter must stay fixed. The linked
        # view must follow each camera even within that same tick.
        tick = trinity.GetCurrentFrameCounter()
        for name, x, y in (("native-portal", 0., 0.), ("native-strafe", 3., .8)):
            view.SetLookAtPosition((x,y,10.), (x,y,0.), (0.,1.,0.))
            dev.Render()
            pixels = read_target()
            shape = {j for j in range(width * height) if min(pixels[4*j:4*j+3]) > 140}
            if not shape or shape != silhouettes[name] or trinity.GetCurrentFrameCounter() != tick:
                raise AssertionError("consecutive renders at one Blue tick did not follow their cameras")

    try:
        reports = {name: measure(name, x, y)
                   for name, x, y in (("native-portal", 0., 0.), ("native-strafe", 3., 0.8))}
        successive_renders()
        room_stats = room()
        report = dict(destinationShip=position, views=reports, room=room_stats, sameTickRenders=2)
        (output / "native-portal-report.json").write_text(json.dumps(report, indent=2))
        print(json.dumps(report), flush=True)
        for name, r in reports.items():
            if r["changedBrightPixels"] < 8 or r["errorPixels"] > 1.5 or r["changedExteriorPixels"]:
                raise AssertionError(f"{name} did not reveal the expected destination marker")
        r = room_stats
        if (r["linkedPixels"] < 800 or r["changedExteriorPixels"] or
                r["blockedInteriorGridPixels"] < 10 or r["interiorPixels"] < 100 or
                r["exactInteriorPixels"] != r["interiorPixels"] or
                r["greenForegroundPixels"] != r["originalGreenForegroundPixels"] or
                r["greenForegroundPixels"] < r["interiorPixels"] or r["maxForegroundChannelChange"] > 8):
            raise AssertionError("the linked grid or foreground depth check failed")
        print("PASS native portal scene readback", flush=True)
    finally:
        link.close()
        park.ClearAll()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("resource_root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dll-dir", action="append", type=Path, default=[])
    args = parser.parse_args()
    handles = [os.add_dll_directory(str(d.resolve())) for d in args.dll_dir]
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
    import blue
    sys.modules['_scheduler'] = blue.LoadExtension('_scheduler')
    import scheduler
    failures = []

    def main():
        try:
            run(args.resource_root, args.output)
        except Exception as e:
            failures.append(e)

    task = scheduler.tasklet(main)
    task()
    while task.alive:
        blue.os.Pump()
    if failures:
        raise failures[0]
