"""Render a Destiny-linked portal in a native Trinity job and read pixels.

Run in the Windows Blue Exefile host with Destiny and a DX11 or DX12 Trinity module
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


def hidden_window(width, height):
    """Supply the HWND required by the DX12 swap chain without showing a window."""
    import atexit
    import ctypes
    from ctypes import wintypes as w
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    create = user32.CreateWindowExW
    create.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                       ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
    create.restype = w.HWND
    hwnd = create(0, "STATIC", "Trinity DX12 portal test", 0x00CF0000, 0, 0,
                  width, height, None, None, None, None)  # WS_OVERLAPPEDWINDOW, no WS_VISIBLE
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    user32.DestroyWindow.argtypes = [w.HWND]
    atexit.register(user32.DestroyWindow, hwnd)
    return hwnd


def run(resource_root, output, expected_backend=None, dx12_info_queue=False):
    import blue
    import trinity
    import destiny
    from destiny.test.net.server.helpers import add_ball_to_park
    from fixed_portal_bridge import install_fixed_portals

    output.mkdir(parents=True, exist_ok=True)
    backend = trinity.platform
    if backend not in ('dx11', 'dx12') or (expected_backend and backend != expected_backend):
        raise RuntimeError(f"unexpected Trinity backend {backend!r} (requested {expected_backend!r})")
    if dx12_info_queue and backend != 'dx12':
        raise ValueError("D3D12 diagnostics require the DX12 backend")
    native_name = '_trinity_' + backend
    native = next(m for n, m in sys.modules.items() if n == native_name or n.startswith(native_name + '_'))
    runtime = dict(backend=backend, module=Path(native.__file__).name)
    blue.paths.SetSearchPath("res", str(resource_root.resolve()) + os.sep)
    cube = "dx9/model/ui/creation/module_placeholder/unit_cube_1m.cmf"
    white = "Graphics/Effect/Managed/Space/Visualizer/White.fx"
    effects = f"graphics/effect.{backend}/managed/space"
    portal_file = f"{effects}/system/fixedportal.sm_hi"
    for real in (cube, f"{effects}/visualizer/white.sm_hi", f"{effects}/visualizer/greenscreen.sm_hi",
                 portal_file, f"{effects}/postprocess/tonemapping.sm_hi"):
        if not (resource_root / real).is_file():
            raise FileNotFoundError(resource_root / real)

    width, height = 384, 256
    dev = trinity.TriDevice()
    if backend == 'dx12':
        # DX12 initializes its back buffers from a swap chain. The image is
        # still read from the render job's own target, independent of the HWND.
        dev.deviceType = trinity.TriDeviceType.HARDWARE
        dev.CreateWindowedDevice(hidden_window(width, height), width, height)
        info = trinity.Tr2VideoAdapters().GetAdapterInfo(dev.adapter)
        name = info.description.decode() if isinstance(info.description, bytes) else info.description
        runtime.update(adapter=name, vendorID=info.vendorID, deviceID=info.deviceID)
    else:
        dev.deviceType = trinity.TriDeviceType.SOFTWARE
        dev.CreateWindowlessDevice()
    print("Native runtime", native.__file__, runtime, flush=True)
    portal_effect = trinity.Tr2Effect()
    portal_effect.effectFilePath = "res:/Graphics/Effect/Managed/Space/System/FixedPortal.fx"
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

    def block(mesh, center, size, owner=scene):
        obj = trinity.EveRootTransform()
        obj.mesh, obj.translation, obj.scaling = mesh, center, size
        obj.boundingSphereRadius = .5 * math.sqrt(sum(v*v for v in size))
        owner.objects.append(obj)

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

    def system_views():
        # The same-system bridge must release control before the pilot switches scenes.
        link.close()
        front, back = trinity.EveSpaceScene(), trinity.EveSpaceScene()
        driver.scene = front
        view.SetLookAtPosition((0., 0., 10.), (0., 0., 0.), (0., 1., 0.))
        zero = (0., 0., 0.)
        if driver.ConfigureSystemPortal(front, *zero, *zero, 4., False):
            raise AssertionError("the active scene cannot be its own detached preview")
        if driver.ConfigureSystemPortal(scene, *zero, *zero, 4., False):
            raise AssertionError("the preview must not hold a live Destiny ballpark")
        if driver.ConfigureFixedPortalPair(*zero, *zero, 4.):
            raise AssertionError("same-system overlap was accepted")
        # Only the detached scene contains this marker. The coordinates passed to
        # Trinity are absolute, while the private mesh is already relative to B.
        block(white_mesh, (0., 0., 8.), (1.5, 1.5, 1.5), back)
        results = {}
        for shape, exit_center in (("disk", zero), ("sphere", (1.e15, -2.e15, 2.e14))):
            if not driver.ConfigureSystemPortal(back, *zero, *exit_center, 4., shape == "sphere"):
                raise AssertionError(f"{shape} rejected a detached preview")
            capture(None)
            before = driver.GetSystemPortalRenderCount(), driver.GetSceneRenderCount()
            dev.Render()
            on = read_target("native-system-" + shape)
            after = driver.GetSystemPortalRenderCount(), driver.GetSceneRenderCount()
            if after != (before[0] + 1, before[1] + 1) or driver.scene is not front:
                raise AssertionError(f"{shape} render counters or primary scene changed unexpectedly")
            if shape == "disk":
                driver.ClearFixedPortalPair()
            else:
                driver.scene = trinity.EveSpaceScene()
            dev.Render()
            off = read_target()
            if driver.GetSystemPortalRenderCount() != after[0] or driver.GetSceneRenderCount() != after[1] + 1:
                raise AssertionError("linked render survived teardown or counted an extra face")
            center = [(y * width + x) * 4 for y in range(height//2 - 8, height//2 + 8)
                      for x in range(width//2 - 8, width//2 + 8)]
            count = sum(min(on[i:i+3]) > 140 and max(off[i:i+3]) < 140 for i in center)
            if count < 8:
                raise AssertionError(f"{shape} did not isolate the destination marker")
            results[shape] = count
        return results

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
        resource = portal_effect.effectResource
        if not (resource and resource.isGood and resource.isPrepared and
                resource.path.lower() == "res:/" + portal_file):
            raise AssertionError("the expected platform's aperture effect was not prepared")
        runtime["preparedEffect"] = resource.path
        report = dict(runtime=runtime, targetSize=[width, height], destinationShip=position,
                      views=reports, room=room_stats, sameTickRenders=2, linkedMarkerPixels=system_views())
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
    finally:
        link.close()
        park.ClearAll()
        if dx12_info_queue:
            from dx12_diagnostics import collect
            queue = collect(dev, output)
            if any(m["severity"] in (0, 1) for m in queue["messages"]):
                raise AssertionError("D3D12 reported a device error. See dx12-debug-queue.json")
    print("PASS native portal scene readback", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("resource_root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--backend", choices=("dx11", "dx12"), help="fail if a different native backend loads")
    parser.add_argument("--dx12-info-queue", action="store_true", help="record D3D12 diagnostics with /deviceDebug=1")
    parser.add_argument("--dll-dir", action="append", type=Path, default=[])
    args = parser.parse_args()
    handles = [os.add_dll_directory(str(d.resolve())) for d in args.dll_dir]
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import blue
    sys.modules['_scheduler'] = blue.LoadExtension('_scheduler')
    import scheduler
    failures = []

    def main():
        try:
            run(args.resource_root, args.output, args.backend, args.dx12_info_queue)
        except Exception as e:
            failures.append(e)

    task = scheduler.tasklet(main)
    task()
    while task.alive:
        blue.os.Pump()
    if failures:
        raise failures[0]
