"""Render a chase-camera crossing in the native Destiny and Trinity DX11 host.

The two path arguments are the prepared Blue resource mount and a capture
directory. Run in Exefile with the native Destiny client curve probe available.
"""

import argparse
import json
import math
import os
from pathlib import Path
import sys


WIDTH, HEIGHT, FPS, FRAME_COUNT = 640, 360, 30, 76
FOV = 56.
A, B, RADIUS = (0., 0., 0.), (100., 0., 60.), 4.
LANDMARK = (97.2, 1.7, 82.)
LANDMARK_SIZE = (.65, .65, .18)
EYE_OFFSET = (.26, .97, 3.90)
CUBE = "res:/dx9/model/ui/creation/module_placeholder/unit_cube_1m.cmf"
HULL = "res:/dx9/model/ship/dataist/corvette/ship_data_corv_01/ship_data_corv_01.cmf"
MAT = "res:/Graphics/Effect/Managed/Space/System/PortalFollowFixture.fx"
HULL_MAT = "res:/Graphics/Effect/Managed/Space/System/PortalFollowHull.fx"


def add(a,b):
    return tuple(x+y for x,y in zip(a,b))


def sub(a,b):
    return tuple(x-y for x,y in zip(a,b))


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def cross(a,b):
    x,y,z = a
    X,Y,Z = b
    return (y*Z-z*Y,z*X-x*Z,x*Y-y*X)


def unit(v):
    norm = math.sqrt(dot(v,v))
    return tuple(x/norm for x in v)


def half(v):
    return (-v[0],v[1],-v[2])


def map_point(p, origin, dest):
    return add(dest, half(sub(p, origin)))


def rotate(q, v):
    u = q[:3]
    c = cross(u, v)
    return add(v, tuple(2*x for x in add(tuple(q[3]*k for k in c), cross(u,c))))


def project(p, eye, at, up):
    forward = unit(sub(at, eye))
    right = unit(cross(forward, up))
    up = cross(right, forward)
    delta = sub(p, eye)
    depth = dot(delta, forward)
    f = HEIGHT / (2*math.tan(math.radians(FOV/2)))
    return (WIDTH/2 + f*dot(delta,right)/depth, HEIGHT/2 - f*dot(delta,up)/depth)


def native_samples(park, timestamps=None):
    import _destiny_portal_probe as probe
    from destiny.test.net.server.helpers import add_ball_to_park

    # A separate, stationary ego preserves the scene's absolute coordinate frame.
    # The chased ship is a real client ball, with the native two-tick curve delay.
    park.isMaster = False
    second = 10_000_000
    # Timestamp zero has special meaning to Ballpark::Evolve. Advance the
    # empty park once so each populated tick records a real interpolation span.
    probe.tick(park, second)
    park.ego = add_ball_to_park(park, ball_id=7, is_free=False, is_massive=False).id
    ship = add_ball_to_park(park, ball_id=23, radius=.96, mass=13000000., agility=.9,
                            max_velocity=100., x=-.7, y=.3, z=12., vx=.45, vy=0., vz=-10.8)
    if not park.ConfigureFixedPortalPair(ship.id, *A, *B, RADIUS):
        raise RuntimeError("Destiny rejected follow-camera pair")
    prev_tick = None
    if timestamps is None:
        timestamps = [round(i*second/FPS) for i in range(FRAME_COUNT)]
    for index,timestamp in enumerate(timestamps):
        tick = int(timestamp // second)
        if tick != prev_tick:
            probe.tick(park, (tick+2)*second)
            prev_tick = tick
        # One Blue clock quantum avoids the native "never sampled" timestamp
        # at shifted time zero on a freshly constructed client ball.
        native_time = 2*second + timestamp + 1
        position, rotation = probe.sample(ship, native_time)
        ship_side = 'B' if position[0] > 50. else 'A'
        passage = park.GetFixedPortalTraversal(ship.id, native_time)
        if passage is not None and passage[1] != ship_side:
            raise AssertionError("native approved passage and sampled position disagree")
        reference = map_point(position, B, A) if ship_side == 'B' else position
        eye_a = add(reference, EYE_OFFSET)
        ahead = (0., -.10, -1.)
        camera_side = 'B' if eye_a[2] <= 0. else 'A'
        if camera_side == 'B':
            eye = map_point(eye_a, A, B)
            ahead = half(ahead)
            green = LANDMARK
        else:
            eye = eye_a
            green = map_point(LANDMARK, B, A)
        at = add(eye, ahead)
        up = (0.,1.,0.)
        yield dict(index=index,t=timestamp/second,nativeTime=native_time,
                   filename=f"frames/frame-{index:04d}.png",ship=position,
                   rotation=rotation,shipSide=ship_side,eye=eye,at=at,up=up,
                   cameraSide=camera_side,sourceShip=reference,sourceEye=eye_a,
                   landmarkPixel=project(green, eye, at, up),approvedTraversal=passage)


def dense_schedule(crossing):
    # Evaluate at native client times. Include prior movie frames so the
    # rotation curve has the same sampling history until this small interval.
    before = round(crossing['beforeTime']*1e7)
    after = round(crossing['afterTime']*1e7)
    coarse = [round(i*1e7/FPS) for i in range(crossing['beforeFrame']+1)]
    fine = range((before//10_000-2)*10_000,(after//10_000+4)*10_000,10_000)
    return sorted(set(coarse).union(fine))


def make_trajectory(park):
    frames = list(native_samples(park))
    def bracket(field):
        changes = [i for i in range(1,len(frames)) if frames[i][field] != frames[i-1][field]]
        if len(changes) != 1:
            raise AssertionError((field, changes))
        i = changes[0]
        return dict(beforeFrame=i-1,afterFrame=i,beforeTime=frames[i-1]['t'],afterTime=frames[i]['t'])
    ship_cross, camera_cross = bracket('shipSide'), bracket('cameraSide')
    if ship_cross['afterFrame'] >= camera_cross['beforeFrame']:
        raise AssertionError("no interval with the ship on B and the observer on A")
    for a,b in zip(frames,frames[1:]):
        if math.dist(a['sourceShip'], b['sourceShip']) > .40:
            raise AssertionError(('noncontinuous native sample',a['index'],b['index'],
                                  a['sourceShip'],b['sourceShip']))
    return dict(width=WIDTH,height=HEIGHT,fps=FPS,verticalFovDegrees=FOV,frames=frames,
                apertures=dict(A=A,B=B,radius=RADIUS), landmark=dict(position=LANDMARK,size=LANDMARK_SIZE),
                eyeOffsetSource=EYE_OFFSET, shipCrossing=ship_cross,cameraCrossing=camera_cross)


def capture(resource_root, output, live=False):
    import blue
    import trinity as t
    import destiny
    from fixed_portal_bridge import install_fixed_portals
    from fixed_portal_hull import FixedPortalHull

    blue.paths.SetSearchPath('res', str(resource_root.resolve()) + os.sep)
    (output/'frames').mkdir(parents=True, exist_ok=True)
    (output/'controls').mkdir(parents=True, exist_ok=True)
    (output/'controls'/'split').mkdir(exist_ok=True)
    dev = t.TriDevice()
    dev.deviceType = t.TriDeviceType.SOFTWARE
    dev.CreateWindowlessDevice()
    # The reference run determines which frames bracket the two crossings.
    # A fresh park advances independently when the corresponding frame draws.
    reference = destiny.Ballpark()
    try:
        trajectory = make_trajectory(reference)
    finally:
        reference.ClearAll()
    park = destiny.Ballpark()
    scene = t.EveSpaceScene()
    scene.ballpark = park
    mesh_cache = {}

    def material(path, color, count=1, *, clipped=False):
        key = path, color, count
        if not clipped and key in mesh_cache:
            return mesh_cache[key]
        m = t.Tr2Mesh()
        m.geometryResPath = path
        f = t.Tr2Effect()
        f.effectFilePath = (HULL_MAT if clipped else MAT if color is not None else
                            "res:/Graphics/Effect/Managed/Space/Visualizer/GreenScreen.fx")
        if color is not None:
            p = t.Tr2Vector4Parameter()
            p.name, p.value = 'FixtureColor', (*color, 1.)
            f.parameters.append(p)
        if clipped:
            clip=t.Tr2Vector4Parameter()
            clip.name,clip.value='PortalHullClipPlane',(0.,0.,0.,1.)
            f.parameters.append(clip)
        area = t.Tr2MeshArea()
        area.effect, area.index, area.count = f, 0, count
        m.opaqueAreas.append(area)
        if clipped:
            # Mesh/area/effect/parameter state is independent per side.
            # Trinity's resource manager shares only the immutable CMF.
            return m,clip
        if color is None:
            # Stock GreenScreen has no Depth technique. Give the landmark a
            # depth-only area so that normal and linked hulls can use real Depth.
            df=t.Tr2Effect()
            df.effectFilePath=MAT
            da=t.Tr2MeshArea()
            da.effect,da.index,da.count=df,0,count
            m.depthAreas.append(da)
        mesh_cache[key] = m
        return m

    def obj(m, center, size, rotation=(0.,0.,0.,1.)):
        o = t.EveRootTransform()
        o.mesh, o.translation, o.scaling, o.rotation = m, center, size, rotation
        o.boundingSphereRadius = max(2.,math.sqrt(dot(size,size)))
        scene.objects.append(o)
        return o

    def block(center, size, color, rotation=(0.,0.,0.,1.)):
        return obj(material(CUBE,color),center,size,rotation)

    # High luminance copper, cool structural panels and restrained white cues.
    steel = (.19,.27,.40)
    graphite = (.055,.085,.145)
    copper = (.86,.31,.075)
    ivory = (.94,.82,.61)
    blue_light = (.13,.35,.79)
    soft = (.52,.62,.79)
    def ring(center, band, trim):
        ox,oy,oz=center
        n=44
        for i in range(n):
            angle=2*math.pi*i/n
            q=(0.,0.,math.sin((angle+math.pi/2)/2),math.cos((angle+math.pi/2)/2))
            k=4.17
            # Bound the tangential length at the inner radius. Overlapping
            # coplanar trim faces would sometimes win the depth tie when a
            # control hides a hull batch, even on the far side of the image.
            length=2*(k-.26/2)*math.tan(math.pi/n)*.995
            block((ox+k*math.cos(angle),oy+k*math.sin(angle),oz),
                  (length,.26,.34),trim if i%11 in (0,1) else band,q)
        for i in (-1,1):
            block((ox+i*4.8,oy-.92,oz),(.85,1.15,.74),graphite)
            block((ox+i*4.75,oy-.75,oz+.38),(.58,.12,.1),trim)
    ring(A,steel,ivory)
    ring(B,graphite,copper)

    # Approach decking and paired lamps terminate before the entrance floor.
    for z in (2.2,6.,9.8,13.6,17.4):
        block((0.,-3.2,z),(10.6,.34,3.68),graphite)
        for side in (-1,1):
            block((side*3.4,-3.01,z),(.085,.05,2.7),ivory)
            block((side*5.12,-2.42,z),(.35,1.1,.6),steel)
            block((side*5.12,-1.83,z),(.4,.1,.7),blue_light)

    # The destination is an asymmetric industrial bay. One green in-world
    # sign is used by the independent image-space test. Nothing else is green.
    for k,z in enumerate((64.,70.,76.,82.,88.,94.,100.)):
        block((100.,-3.18,z),(17.,.38,5.9),steel if k%2 else graphite)
        for dist in (-5.2,5.2):
            block((100.+dist,-2.96,z),(.13,.055,5.5),copper)
        block((106.4,-.25,z),(.52,5.6,.7),steel)
        block((106.4,2.58,z-0.13),(.64,.19,.9),ivory)
        block((93.5,.0,z+1.1),(.75,6.5,1.05),graphite)
        block((93.5,2.65,z+1.1),(.83,.18,1.14),copper)
        if k%2:
            block((100.,4.88,z),(14.0,.40,.78),steel)
            block((102.,4.64,z), (3.1,.06,.46),ivory)
    for y in (-1.1,1.0,3.1):
        block((106.7,y,82.),(.32,.13,33.),blue_light)
    block((97.2,.13,82.23),(.20,3.25,.24),graphite)
    block((97.2,1.7,82.15),(.81,.81,.1),ivory)
    block(LANDMARK,LANDMARK_SIZE,None)
    block((101.6,-1.7,86.),(1.9,2.4,2.9),copper)
    block((104.,-1.95,88.),(1.6,1.95,2.0),graphite)

    # Draw the real staged corvette geometry, uniformly resized to this
    # prototype ship. Its authored local +Z nose follows the native quaternion.
    hull_geometry = blue.resMan.GetResource(HULL)
    blue.resMan.Wait()
    if not hull_geometry or not hull_geometry.isGood or not hull_geometry.GetMeshCount():
        raise RuntimeError("missing or unusable native corvette CMF")
    lo,hi = hull_geometry.GetBoundingBox(0)
    extent = sub(hi,lo)
    size = 1.82/max(extent)
    center = tuple(-size*(a+b)/2 for a,b in zip(lo,hi))
    level_objects=list(scene.objects)
    area_count=hull_geometry.GetMeshAreaCount(0)
    color=(.77,.47,.22)
    instances=[]
    planes=[]
    for name in ('Destiny client ship','Linked visual instance'):
        mesh,plane=material(HULL,color,area_count,clipped=True)
        inst=obj(mesh,(0.,0.,0.),(size,size,size))
        inst.name,inst.boundingSphereRadius=name,1.2
        instances.append(inst)
        planes.append(plane)
    hull=FixedPortalHull(*instances,*planes,(tuple(lo),tuple(hi)),size)
    # This separate ordinary material has no plane and is never present in
    # beauty frames. It provides a same-camera, complete silhouette reference.
    reference_hull=obj(material(HULL,color,area_count),(0.,0.,0.),(size,size,size))
    reference_hull.name,reference_hull.boundingSphereRadius='Unclipped reference',1.2
    reference_hull.display=False
    trajectory['hull'] = dict(path=HULL, nativeBounds=[lo,hi], scale=size,
                              areaCount=hull_geometry.GetMeshAreaCount(0))

    view = t.TriView()
    projection = t.TriProjection()
    projection.PerspectiveFov(math.radians(FOV), WIDTH/HEIGHT, .015, 250.)
    driver = t.EveSpaceSceneRenderDriver()
    driver.scene,driver.view,driver.projection = scene,view,projection
    driver.enableUpscaling,driver.enableDistortion,driver.antiAliasingQuality = False,False,0
    driver.depthPassTechnique='Depth'
    driver.clearColor=(.018,.028,.049,1.)
    target=t.Tr2RenderTarget(WIDTH,HEIGHT,1,t.PIXEL_FORMAT.B8G8R8A8_UNORM)
    step=t.Tr2StepExecuteRenderNode()
    step.node,step.destinationTarget=driver,target
    job=t.TriRenderJob()
    job.steps.append(step)
    jobs=t.Tr2RenderJobs()
    jobs.recurring.append(job)
    dev.SetRenderJobs(jobs)
    link=install_fixed_portals(job,driver)
    sc,cc=trajectory['shipCrossing'],trajectory['cameraCrossing']
    control_indices={0,sc['beforeFrame'],sc['afterFrame'],(sc['afterFrame']+cc['beforeFrame'])//2,
                     cc['beforeFrame'],cc['afterFrame'],FRAME_COUNT-1}
    controls=[]
    split_controls=[]
    def rgb_bytes(bitmap):
        data,w,h,pitch=bitmap.GetRawData()
        return b''.join(bytes(data[y*pitch:y*pitch+4*w]) for y in range(h))

    def shot(path, *, initial=False):
        for _ in range(4 if initial else 1):
            if initial:
                blue.resMan.Wait()
            dev.Render()
        bitmap=t.Tr2HostBitmap(target)
        if not bitmap.isValid or not bitmap.Save(str((output/path).resolve())):
            raise RuntimeError("native readback failed for "+path)
        return bitmap

    def apply(frame):
        passage=frame['approvedTraversal']
        configured=scene.ballpark.GetFixedPortalPair()
        pair=configured[1:] if configured is not None and configured[0]==23 else None
        if passage is not None and tuple(passage[2:])!=tuple(pair or ()):
            raise AssertionError("configured pair changed between the native sample and draw")
        active=hull.update(frame['ship'],frame['rotation'],frame['shipSide'],pair,
                           crossing_allowed=passage is not None,entrance=passage[0] if passage else None,
                           origin=(0.,0.,0.),ship_radius=.96)
        view.SetLookAtPosition(frame['eye'],frame['at'],frame['up'])
        return bool(active)

    def split_shots(frame,key,kind,beauty):
        if frame['cameraSide'] != 'A' or frame['approvedTraversal'][0] != 'A':
            raise AssertionError("this reference setup expects the chase eye on the entrance side")
        primary,peer=instances
        sideA,sideB=(primary,peer) if frame['shipSide']=='A' else (peer,primary)
        planeA,planeB=planes if frame['shipSide']=='A' else reversed(planes)
        paths={'beauty':beauty}
        prefix='controls/split/'+key+'-'
        def take(label):
            paths[label]=prefix+label+'.png'
            return shot(paths[label])
        try:
            sideA.display=sideB.display=False
            take('noHull')
            sideA.display=True
            take('sourceOnly')
            sideA.display,sideB.display=False,True
            take('destOnly')
            # Nothing from the real level or the portal can mask an uncut
            # copy here. These native images isolate each material's plane.
            link.set_enabled(False)
            for o in level_objects:
                o.display=False
            sideA.display=sideB.display=False
            take('referenceEmpty')
            q=frame['rotation']
            rq=q if frame['shipSide']=='A' else (q[2],q[3],-q[0],-q[1])
            reference_hull.rotation=rq
            reference_hull.translation=add(frame['sourceShip'],rotate(rq,center))
            reference_hull.display=True
            take('referenceFull')
            reference_hull.display=False
            sideA.display=True
            take('isolatedA')
            sideA.display=False
            view.SetLookAtPosition(map_point(frame['eye'],A,B),map_point(frame['at'],A,B),half(frame['up']))
            take('isolatedEmptyB')
            sideB.display=True
            take('isolatedB')
        finally:
            reference_hull.display=False
            sideA.display=sideB.display=True
            for o in level_objects:
                o.display=True
            view.SetLookAtPosition(frame['eye'],frame['at'],frame['up'])
            link.set_enabled(True)
        return dict(key=key,kind=kind,index=frame['index'] if kind=='frame' else None,
                    t=frame['t'],nativeTime=frame['nativeTime'],shipSide=frame['shipSide'],
                    cameraSide=frame['cameraSide'],ship=frame['ship'],rotation=frame['rotation'],
                    eye=frame['eye'],at=frame['at'],up=frame['up'],
                    clipA=tuple(planeA.value),clipB=tuple(planeB.value),images=paths)

    window=None
    dense_park=None
    try:
        if live:
            from follow_window import FollowWindow
            window=FollowWindow(WIDTH,HEIGHT,FPS)
        for expected,frame in zip(trajectory['frames'],native_samples(park)):
            if frame != expected:
                raise AssertionError(("render-time native samples diverged",frame['index']))
            active=apply(frame)
            expected['hullSplit']=active
            bitmap=shot(frame['filename'],initial=frame['index']==0)
            if window is not None:
                window.show(bitmap)
            if active:
                split_controls.append(split_shots(frame,'frame-%04d'%frame['index'],'frame',frame['filename']))
            if frame['index'] in control_indices:
                filename=f"controls/frame-{frame['index']:04d}-no-ship.png"
                visible=rgb_bytes(bitmap)
                hull.set_visible(False)
                try:
                    control=shot(filename)
                    hidden=rgb_bytes(control)
                finally:
                    hull.set_visible(True)
                changes=sum(any(abs(visible[i+k]-hidden[i+k])>=15 for k in (0,1,2))
                            for i in range(0,len(visible),4))
                if changes < 20:
                    raise AssertionError(("ship not visible in native color target",frame['index'],changes))
                controls.append(dict(index=frame['index'],filename=filename,changedPixels=changes))
        # Find the actual center transition from an independent fine curve.
        # Render both adjacent native samples plus three neighbors in a fresh
        # live park, without changing the timing of the 30 fps sequence.
        times=dense_schedule(sc)
        clock_probe=destiny.Ballpark()
        try:
            fine=list(native_samples(clock_probe,times))
        finally:
            clock_probe.ClearAll()
        flip=next(i for i in range(1,len(fine)) if fine[i-1]['shipSide']!=fine[i]['shipSide'])
        if not 0 < fine[flip]['nativeTime']-fine[flip-1]['nativeTime'] <= 10_000:
            raise AssertionError("failed to bracket center crossing within one millisecond")
        dense_park=destiny.Ballpark()
        scene.ballpark=dense_park
        selected=set(range(flip-2,flip+3))
        for k,f in enumerate(native_samples(dense_park,times)):
            if f != fine[k]:
                raise AssertionError("fine native curve did not repeat")
            if k not in selected:
                continue
            if not apply(f):
                raise AssertionError("expected overlapping native-approved passage at center")
            key='center-%08d'%round(f['t']*1e6)
            path='controls/split/'+key+'-beauty.png'
            shot(path)
            split_controls.append(split_shots(f,key,'center',path))
        trajectory['subframeCenterCrossing']={
            'beforeTime':fine[flip-1]['t'],'afterTime':fine[flip]['t'],
            'beforeNativeTime':fine[flip-1]['nativeTime'],'afterNativeTime':fine[flip]['nativeTime']}
        trajectory['hullControls']=controls
        trajectory['splitControls']=split_controls
        trajectory['renderTimeNativeSamples']=FRAME_COUNT
        (output/'trajectory.json').write_text(json.dumps(trajectory,indent=2))
    finally:
        if window is not None:
            window.close()
        link.close()
        if dense_park is not None:
            dense_park.ClearAll()
        park.ClearAll()
    print('PASS native portal follow', flush=True)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('resource_root',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--dll-dir',type=Path,action='append',default=[])
    parser.add_argument('--live',action='store_true')
    args=parser.parse_args()
    handles=[os.add_dll_directory(str(p.resolve())) for p in args.dll_dir]
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'python'))
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import blue
    sys.modules['_scheduler']=blue.LoadExtension('_scheduler')
    import scheduler
    errors=[]
    def main():
        try:
            capture(args.resource_root,args.output,args.live)
        except Exception as exc:
            errors.append(exc)
    task=scheduler.tasklet(main)
    task()
    while task.alive:
        blue.os.Pump()
    if errors:
        raise errors[0]
