"""Verify complementary color and depth clipping on two overlapping native DX11 meshes.

Run inside the Blue Exefile interpreter with the compiled PortalFollowHull effect
and unit cube in the supplied resource mount. All readbacks are offscreen.
"""

import argparse
import json
import math
import os
import sys
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("resources", type=Path)
parser.add_argument("report", type=Path)
parser.add_argument("--dll-dir", type=Path, action="append", default=[])
args = parser.parse_args()
handles = [os.add_dll_directory(str(folder.resolve())) for folder in args.dll_dir]

import blue, trinity as t

sys.modules["_scheduler"] = blue.LoadExtension("_scheduler")
import scheduler


def run():
    blue.paths.SetSearchPath("res", str(args.resources.resolve()) + os.sep)
    dev = t.TriDevice()
    dev.deviceType = t.TriDeviceType.SOFTWARE
    dev.CreateWindowlessDevice()
    scene = t.EveSpaceScene()

    def obj(color, z, scale):
        m = t.Tr2Mesh()
        m.geometryResPath = (
            "res:/dx9/model/ui/creation/module_placeholder/unit_cube_1m.cmf"
        )
        f = t.Tr2Effect()
        f.effectFilePath = (
            "res:/Graphics/Effect/Managed/Space/System/PortalFollowHull.fx"
        )
        c = t.Tr2Vector4Parameter()
        c.name = "FixtureColor"
        c.value = color
        f.parameters.append(c)
        plane = t.Tr2Vector4Parameter()
        plane.name = "PortalHullClipPlane"
        plane.value = (0, 0, 0, 1)
        f.parameters.append(plane)
        a = t.Tr2MeshArea()
        a.effect = f
        a.index = 0
        a.count = 1
        m.opaqueAreas.append(a)
        o = t.EveRootTransform()
        o.mesh = m
        o.translation = (0, 0, z)
        o.scaling = (scale, scale, 0.25)
        o.boundingSphereRadius = 8
        scene.objects.append(o)
        return plane

    back = obj((0.01, 0.85, 0.01, 1), -1.0, 3.0)
    front = obj((0.85, 0.01, 0.01, 1), 0.0, 2.0)
    view = t.TriView()
    view.SetLookAtPosition((0, 0, 5), (0, 0, 0), (0, 1, 0))
    pp = t.TriProjection()
    pp.PerspectiveFov(math.radians(60), 1.0, 0.1, 100)
    dr = t.EveSpaceSceneRenderDriver()
    dr.scene = scene
    dr.view = view
    dr.projection = pp
    dr.antiAliasingQuality = 0
    dr.enableUpscaling = False
    dr.enableDistortion = False
    rt = t.Tr2RenderTarget(256, 256, 1, t.PIXEL_FORMAT.B8G8R8A8_UNORM)
    step = t.Tr2StepExecuteRenderNode()
    step.node = dr
    step.destinationTarget = rt
    job = t.TriRenderJob()
    job.steps.append(step)
    jobs = t.Tr2RenderJobs()
    jobs.recurring.append(job)
    dev.SetRenderJobs(jobs)

    def capture(plane):
        front.value = plane
        for _ in range(3):
            blue.resMan.Wait()
            dev.Render()
        bmp = t.Tr2HostBitmap(rt)
        data, width, height, pitch = bmp.GetRawData()
        data = bytes(data)
        red = set()
        green = set()
        for y in range(height):
            for x in range(width):
                idx = y * pitch + x * 4
                b, g, r = data[idx : idx + 3]
                if r > g + 50 and r > b + 50:
                    red.add((x, y))
                if g > r + 50 and g > b + 50:
                    green.add((x, y))
        return red, green

    report = {}
    for tech in ("Depth", "Main"):
        dr.depthPassTechnique = tech
        U, gu = capture((0, 0, 0, 1))
        L, gl = capture((1, 0, 0, 0))
        R, gr = capture((-1, 0, 0, 0))
        N, gn = capture((0, 0, 0, -1))
        report[tech] = dict(
            full=len(U),
            positive=len(L),
            negative=len(R),
            overlap=len(L & R),
            unionError=len((L | R) ^ U),
            cleared=len(N),
            positiveRevealsBehind=len((U - L) & gl),
            negativeRevealsBehind=len((U - R) & gr),
        )
        print(tech, report[tech], flush=True)
        assert (
            min(len(L), len(R)) > 1000
            and not N
            and not (L & R)
            and (L | R) == U
            and (U - L) <= gl
            and (U - R) <= gr
        )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


errors = []


def main():
    try:
        run()
    except BaseException as e:
        errors.append(e)


task = scheduler.tasklet(main)
task()
while task.alive:
    blue.os.Pump()
if errors:
    raise errors[0]
