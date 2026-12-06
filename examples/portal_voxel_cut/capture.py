"""Draw two fixed local camera views of a recorded Destiny solid and its fragments."""

import argparse
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import sys

W, H, FOV = 480, 320, 39.
CUBE = "res:/dx9/model/ui/creation/module_placeholder/unit_cube_1m.cmf"
MATERIAL = "res:/Graphics/Effect/Managed/Space/System/"
CAMERAS = {
    "A": ((9.6, 5.7, -5.8), (0., -.05, .70)),
    "B": ((-8.3, 5.7, -5.9), (.9, -.05, .95)),
}
DIAGONAL_CAMERAS = {
    "A": ((8.8, 7.3, -7.4), (.4, -.10, -.6)),
    "B": ((10.3, 7.3, -5.), (1.8, -.10, 1.8)),
}
# The two freely moving centers drift in opposite vertical directions. Keep each
# camera fixed for the whole recording, including the full tilted hull at entry.
SPIN_CAMERAS = {
    "A": ((9.9, 7.85, -8.15), (.4, -.4, -.35)),
    "B": ((9.8, 7.85, -5.3), (1.6, .32, 1.6)),
}
U_CAMERAS = {
    "A": ((-2.5, -13.8, -12.8), (.60, -.54, .25)),
    "B": ((-4., -11.75, -11.8), (-.24, -.12, 2.45)),
}
IDENTITY = (0.,0.,0.,1.)


def add(a, b):
    return tuple(x+y for x, y in zip(a,b))


def sub(a, b):
    return tuple(x-y for x, y in zip(a,b))


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def norm(x):
    return tuple(a / math.sqrt(dot(x,x)) for a in x)


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def half(v):
    return (-v[0], v[1], -v[2])


def rotate(q,v):
    """Active xyzw quaternion applied about the native center of mass."""
    xyz=q[:3]
    a=cross(xyz,v)
    b=cross(xyz,a)
    return tuple(x+2*(q[3]*y+z) for x,y,z in zip(v,a,b))


def attitude(ball, side, closed):
    q=tuple(ball['rotation'])
    if len(q)!=4 or not math.isclose(math.hypot(*q),1.,abs_tol=1e-8):
        raise ValueError("expected a normalized physical orientation")
    if not closed and side=='B':
        # H maps A to B. Vertices of the B reference shell are already H*v,
        # so apply H*R*H^-1 to recover H*(R*v). Closed B uses its own pose.
        q=(*half(q[:3]),q[3])
    return q


def material_offsets(d, original):
    """Cuboid-center offset from the original voxel center, in mouth-local axes.

    Calculate at closure only. Afterward the fragment carries its material frame
    with it, even as the underlying native body moves away from the opening.
    """
    event=d['closeEvent']
    f=next(row for row in d['frames'] if row['tick']==event['tick'])
    parent=sub(event['parent']['position'],d['A'])
    offsets={}
    for child in f['balls']:
        side=child['side']
        center=sub(child['position'],d[side])
        for part in d['shapes'][str(child['id'])]:
            i=part['id']
            orig=add(parent,original[i])
            if side=='B':
                orig=half(orig)
            delta=sub(add(center,part['offset']),orig)
            size=part.get('size',(1.,1.,1.))
            if not all(0<s<=1. and abs(v)+s/2<=.5+1e-7 for s,v in zip(size,delta)):
                raise ValueError(f"piece of cell {i} outside its source voxel")
            offsets[child['id'],i]=tuple(0. if abs(v)<1e-7 else v for v in delta)
    return offsets


def project(camera, p):
    eye, at = camera
    f = norm(sub(at,eye))
    r = norm(cross(f,(0,1,0)))
    u = cross(r,f)
    d = sub(p,eye)
    k = H / (2*math.tan(math.radians(FOV/2))*dot(d,f))
    return [W/2 + dot(d,r)*k, H/2 - dot(d,u)*k]


def fit_camera(camera, points, radius, margin=12):
    """Keep a fixed camera for the run. Reframe only if the solid would leave it."""
    eye,at=camera
    f=norm(sub(at,eye))
    r=norm(cross(f,(0,1,0)))
    u=cross(r,f)
    focal=H/(2*math.tan(math.radians(FOV/2)))
    slopes=((W/2-margin)/focal,(H/2-margin)/focal)
    # A point (x,z) in view axes requires x-k*z <= cameraShift <= x+k*z.
    # Retreating by d expands both ends of this interval by k*d.
    low,high=[-math.inf]*2,[math.inf]*2
    def include(p):
        v=sub(p,eye)
        z=dot(v,f)
        for j,axis in enumerate((r,u)):
            x=dot(v,axis)
            low[j]=max(low[j],x-slopes[j]*z)
            high[j]=min(high[j],x+slopes[j]*z)
    for p in points:
        include(p)
    if all(a<=0<=b for a,b in zip(low,high)):
        return camera
    for i in range(64):
        angle=2*math.pi*i/64
        for z in (-.08,.08):
            include(((radius+.18)*math.cos(angle),(radius+.18)*math.sin(angle),z))
    retreat=max(0.,max((a-b)/(2*k) for a,b,k in zip(low,high,slopes)))
    dx,dy=((a+b)/2 for a,b in zip(low,high))
    shift=tuple(dx*x+dy*y-retreat*z for x,y,z in zip(r,u,f))
    return add(eye,shift),add(at,shift)


def capture(resources, input_file, output):
    import blue
    import trinity as t

    raw = input_file.read_bytes()
    d = json.loads(raw)
    multi=d['schema']=='destiny.portal-voxel-bar.v6'
    polyhedra=multi or d['schema']=='destiny.portal-voxel-bar.v5'
    spin=polyhedra or d['schema']=='destiny.portal-voxel-bar.v4'
    diagonal=spin or d['schema']=='destiny.portal-voxel-bar.v3'
    cameras=SPIN_CAMERAS if spin else DIAGONAL_CAMERAS if diagonal else CAMERAS
    if multi:
        cameras=U_CAMERAS
    if (not diagonal and d['schema'] not in ('destiny.portal-voxel-bar.v1','destiny.portal-voxel-bar.v2')) or d['cellSize'] != 1.:
        raise ValueError("expected the unit-cell native bar trajectory")
    (output/'controls').mkdir(parents=True, exist_ok=True)
    for side in cameras:
        (output/side).mkdir(exist_ok=True)
    (output/'trajectory.json').write_bytes(raw)
    blue.paths.SetSearchPath('res', str(resources.resolve())+os.sep)
    dev = t.TriDevice()
    dev.deviceType = t.TriDeviceType.SOFTWARE
    dev.CreateWindowlessDevice()
    if dev.GetRenderingPlatformID() != 2:
        raise RuntimeError("capture requires the native Trinity DX11 device")
    g = blue.resMan.GetResource(CUBE)
    blue.resMan.Wait()
    if not g or not g.isGood or any(abs(v - e) > .0001 for ends,e in
            zip(g.GetBoundingBox(0),(-.5,.5)) for v in ends):
        raise RuntimeError("requires a one-metre cube centered at the mesh origin")
    scene = t.EveSpaceScene()

    def mesh(effect, values):
        m, f = t.Tr2Mesh(), t.Tr2Effect()
        m.geometryResPath = CUBE
        f.effectFilePath = MATERIAL + effect + ".fx"
        params = {}
        for key,val in values.items():
            p=t.Tr2Vector4Parameter()
            p.name, p.value = key, val
            f.parameters.append(p)
            params[key]=p
        area = t.Tr2MeshArea()
        area.effect,area.index,area.count = f,0,1
        m.opaqueAreas.append(area)
        return m, params

    def place(m, pos, size, q=(0,0,0,1)):
        o=t.EveRootTransform()
        o.mesh,o.translation,o.scaling,o.rotation = m,pos,size,q
        o.boundingSphereRadius = max(2.,math.sqrt(dot(size,size)))
        scene.objects.append(o)
        return o

    fixtures={}
    def block(pos, size, color, q=(0,0,0,1)):
        if color not in fixtures:
            fixtures[color]=mesh('PortalFollowFixture',{'FixtureColor': (*color,1.)})[0]
        return place(fixtures[color],pos,size,q)

    # The two scenes reuse a local coordinate system; B's offset is subtracted in
    # double precision before a position is submitted to a float render transform.
    ring=[]
    radius=d['radius']
    arc=.365*radius/4.
    for i in range(64):
        a=2*math.pi*i/64
        q=(0.,0.,math.sin((a+math.pi/2)/2),math.cos((a+math.pi/2)/2))
        ring.append(block(((radius+.09)*math.cos(a),(radius+.09)*math.sin(a),0.),
                          (arc,.16,.16),(.52,.36,.83) if i%8 else (.88,.86,1.),q))
    if multi:
        # The cameras look up through the U. A two-metre reference grid behind
        # the whole trajectory keeps the arms in view without a foreground deck.
        grid,_=mesh('VoxelPatch',dict(Corner0=(-50,-30,14,0),Corner1=(50,-30,14,0),
                                     Corner2=(50,60,14,0),Corner3=(-50,60,14,0),
                                     Uv01=(-50,-30,50,-30),Uv23=(50,60,-50,60),
                                     PatchColor=(.021,.031,.049,-1)))
        place(grid,(0,0,0),(1,1,1)).boundingSphereRadius=80.
    else:
        # A dim neutral floor with metre markings remains after the ring disappears.
        block((0,-4.36,1),(22,.18,24),(.065,.082,.105))
        for i in range(-10,11):
            block((i,-4.256,1),(.022,.012,23.8),(.14,.16,.19))
            block((0,-4.242,i),(21.8,.012,.022),(.14,.16,.19))
        for x in (-4.2,4.2):
            block((x,-4.05,0),(.6,.4,1.1),(.22,.23,.27))
            block((x,-3.815,0),(.47,.06,.11),(.60,.61,.67))

    parent_id=d['parentId']
    original={} if diagonal else {c['id']:tuple(c['offset']) for c in d['shapes'][str(parent_id)]}
    at_original={p:i for i,p in original.items()}
    offsets={} if diagonal else material_offsets(d,original)
    cells={}
    for i in original:
        tint = (.033,.57+.035*(i%3),.72+.035*(i%2),1)
        m,params=mesh('VoxelSurface',{'FacePlus':(1,1,1,0),'FaceMinus':(1,1,1,0),
                                      'KeepPlane':(0,0,0,1),'CellTint':tint,
                                      'PieceSize':(1,1,1,0),'MaterialOffset':(0,0,0,0)})
        cells[i]=(place(m,(0.,0.,0.),(1.,1.,1.)),params)

    shells,patches={},{}
    if diagonal:
        import diagonal_mesh
        exits=d['exitIds'] if multi else [d['exitId']]
        components=[(parent_id,'A','parent'),(parent_id,'B','parent'),(d['sourceId'],'A','A')]
        components.extend((body,'B',f'B{i+1}' if multi else 'B') for i,body in enumerate(exits))
        for body,side,label in components:
            faces=diagonal_mesh.shell(d,body,side)
            info=diagonal_mesh.measure(faces,polyhedra)
            if multi:
                regions=diagonal_mesh.region_areas([p for p in faces if p.cap])
                info.update(bodyId=body,connectedComponents=len(diagonal_mesh.region_areas(faces)),
                            capRegions=len(regions),capRegionAreasM2=regions)
                if info['connectedComponents']!=1:
                    raise ValueError(f"body {body} contains multiple unconnected exterior shells")
            shells[label]=info
            batch=patches[body,side]=[]
            for face in faces:
                # Supply the exact COM-relative vertices, sharing only the index
                # template. A repeated final vertex degenerates the second triangle.
                points=face.vertices+[face.vertices[-1]]*(4-len(face.vertices))
                uv=face.uv+[face.uv[-1]]*(4-len(face.uv))
                values={f'Corner{i}':(*p,float(body==parent_id)) for i,p in enumerate(points)}
                values.update(Uv01=(*uv[0][:2],*uv[1][:2]),Uv23=(*uv[2][:2],*uv[3][:2]),PatchColor=face.color)
                if polyhedra and face.cap:
                    values['CellZ']=tuple(v[2] for v in uv)
                surface,_=mesh('VoxelPatch',values)
                obj=place(surface,(0.,0.,0.),(1.,1.,1.))
                obj.boundingSphereRadius=max(5.,radius)
                batch.append((obj,face))
        total=math.fsum(s['signedVolumeM3'] for k,s in shells.items() if k!='parent')
        if abs(total-shells['parent']['signedVolumeM3'])>1.e-8:
            raise ValueError("rendered fragment volumes do not conserve the original volume")
        if multi:
            source_areas=shells['A']['capRegionAreasM2']
            exit_areas=sorted(shells[f'B{i+1}']['capAreaM2'] for i in range(len(exits)))
            if (len(source_areas)!=len(exits) or any(shells[f'B{i+1}']['capRegions']!=1 for i in range(len(exits)))
                    or any(abs(a-b)>1.e-8 for a,b in zip(source_areas,exit_areas))):
                raise ValueError("the retained base must have one matching cap per distal arm")

    view, proj = t.TriView(), t.TriProjection()
    proj.PerspectiveFov(math.radians(FOV),W/H,.1,80.)
    driver=t.EveSpaceSceneRenderDriver()
    driver.scene,driver.view,driver.projection=scene,view,proj
    driver.antiAliasingQuality=0
    driver.enableUpscaling=driver.enableDistortion=False
    driver.depthPassTechnique='Depth'
    driver.clearColor=(.022,.030,.045,1)
    target=t.Tr2RenderTarget(W,H,1,t.PIXEL_FORMAT.B8G8R8A8_UNORM)
    step=t.Tr2StepExecuteRenderNode()
    step.node,step.destinationTarget=driver,target
    job=t.TriRenderJob()
    job.steps.append(step)
    jobs=t.Tr2RenderJobs()
    jobs.recurring.append(job)
    dev.SetRenderJobs(jobs)

    def save(path):
        blue.resMan.Wait()
        dev.Render()
        bm=t.Tr2HostBitmap(target)
        if not bm.isValid or not bm.Save(str((output/path).resolve())):
            raise IOError("Trinity render-target readback failed: "+path)

    def shell_origin(ball,side,closed):
        rel=sub(ball['position'],d[ball['side']])
        return half(rel) if not closed and side=='B' else rel

    def draw_shell(ball,side,closed,kind,eye,q):
        rel=shell_origin(ball,side,closed)
        points=[]
        for obj,face in patches[ball['id'],side]:
            vertices=[add(rel,rotate(q,p) if spin else p) for p in face.vertices]
            points.extend(diagonal_mesh.corners(vertices,closed))
            if kind=="empty" or (kind=="noCaps" and face.cap):
                continue
            obj.translation=rel
            if spin:
                obj.rotation=q
            normal=rotate(q,face.normal) if spin else face.normal
            obj.display=dot(sub(eye,vertices[0]),normal)>0
        return points

    def bounds(side,corners):
        pixels=[project(cameras[side],p) for p in corners]
        if not pixels:
            return None,None
        extent=[min(x for x,y in pixels), min(y for x,y in pixels),
                max(x for x,y in pixels), max(y for x,y in pixels)]
        center=[(min(p[k] for p in corners)+max(p[k] for p in corners))*.5 for k in range(3)]
        return extent,project(cameras[side],center)

    def bodies(f,side):
        return sorted((b for b in f['balls'] if not f['closed'] or b['side']==side),key=lambda b:b['id'])

    def draw(f,side,kind="beauty",record_pose=None):
        closed=f['closed']
        for o in ring:
            o.display=not closed
        for obj,params in cells.values():
            obj.display=False
        eye,at=cameras[side]
        view.SetLookAtPosition(eye,at,(0.,1.,0.))
        observed=bodies(f,side)
        if diagonal:
            # Clear once per camera. All active pieces share one depth buffer.
            for batch in patches.values():
                for obj,_ in batch:
                    obj.display=False
            corners=[]
            for ball in observed:
                if kind.startswith('only-') and kind!=f"only-{ball['id']}":
                    continue
                q=attitude(ball,side,closed) if spin else IDENTITY
                if kind=='noRotation':
                    q=attitude(d['closeEvent']['parent'],side,False) if polyhedra and not closed else IDENTITY
                points=draw_shell(ball,side,closed,kind,eye,q)
                corners.extend(points)
                if spin and record_pose is not None:
                    normal=rotate(q,(0.,0.,-1.)) if closed else None
                    record_pose['rotations'][side]=q if len(observed)==1 else None
                    record_pose['capNormals'][side]=normal if len(observed)==1 else None
                    if multi:
                        position=shell_origin(ball,side,closed)
                        record_pose['bodies'][side].append(dict(id=ball['id'],rotation=q,capNormal=normal,
                            center=project(cameras[side],position),bounds=bounds(side,points)[0]))
            return bounds(side,corners)
        ball=observed[0]
        parts=d['shapes'][str(ball['id'])]
        same={c['id'] for c in parts}
        rel=sub(ball['position'], d[ball['side']])
        corners=[]
        for c in parts:
            i=c['id']
            pos=add(rel,c['offset'])
            if not closed and side=='B':
                pos=half(pos)
            size=tuple(c.get('size',(1.,1.,1.)))
            extent=tuple(s*.5 for s in size)
            delta=offsets[ball['id'],i] if closed else (0.,0.,0.)
            lo=sub(pos,extent)
            hi=add(pos,extent)
            if not closed:
                if hi[2] <= 0:
                    continue
                lo=(lo[0],lo[1],max(0.,lo[2]))
            corners.extend(itertools.product(*zip(lo,hi)))
            if kind=="empty":
                continue
            obj,params=cells[i]
            obj.translation=pos
            obj.scaling=size
            obj.display=True
            params['PieceSize'].value=(*size,0)
            params['MaterialOffset'].value=(*delta,0)
            params['KeepPlane'].value=(0,0,0,1) if closed else (0,0,size[2],pos[2])
            for sign,key in [(1,'FacePlus'),(-1,'FaceMinus')]:
                flags=[]
                for axis in range(3):
                    step=tuple(sign*int(axis==j) for j in range(3))
                    # Positions for B were rotated about Y half a turn, including
                    # offsets from the child COM. Undo it for the parent ID lookup.
                    neighbor=at_original.get(add(original[i],half(step) if side=='B' else step))
                    # A plane through a voxel creates two cuboids with the same
                    # parent ID on opposite shores. Their new face lies *inside*
                    # the original unit cell, regardless of neighbor membership.
                    interior_cut=abs(delta[axis]+sign*extent[axis]-sign*.5)>1e-7
                    flag=(2 if interior_cut else 1 if neighbor is None else 2 if neighbor not in same else 0)
                    # Remove back faces even in the open-ended straddling section.
                    if (eye[axis]-(pos[axis]+sign*extent[axis]))*sign <= 0 or (kind=='noCaps' and flag==2):
                        flag=0
                    flags.append(flag)
                params[key].value=(*flags,0)
        return bounds(side,corners)

    if polyhedra:
        # A tiny chip can carry a large tangential velocity. Fit the whole
        # recorded path once, preserving the original angle and physical scale.
        cameras=dict(cameras)
        for side,camera in cameras.items():
            points=[]
            for f in d['frames']:
                for ball in bodies(f,side):
                    q=attitude(ball,side,f['closed'])
                    points.extend(draw_shell(ball,side,f['closed'],'empty',camera[0],q))
            cameras[side]=fit_camera(camera,points,d['radius'])

    record=dict(width=W,height=H,fps=d['fps'],backend='Trinity DX11',softwareDevice=True,
                platformId=dev.GetRenderingPlatformID(),trajectory='trajectory.json',
                trajectorySha256=hashlib.sha256(raw).hexdigest(),cameras=cameras,verticalFov=FOV,
                controls=[],frames=[])
    if diagonal:
        record['shells']=shells
    if multi:
        record['colors']=diagonal_mesh.U_COLORS
    check_ticks={0,d['closeTick']-1,d['closeTick'],d['controlTick'] if spin else d['kickTick'],d['frames'][-1]['tick']}
    control_kinds=['empty','noCaps']+(['noRotation'] if spin else [])
    for f in d['frames']:
        tick=f['tick']
        row=dict(index=tick,t=f['t'],closed=f['closed'],phase='closed' if f['closed'] else 'open',
                 bounds={},centers={})
        if spin:
            row.update(rotations={},capNormals={})
        if multi:
            row['bodies']={side:[] for side in cameras}
        for side in cameras:
            row['bounds'][side],row['centers'][side]=draw(f,side,record_pose=row)
            path=f"{side}/frame-{tick:04d}.png"
            if tick==0:
                for _ in range(3):
                    blue.resMan.Wait()
                    dev.Render()
            save(path)
            row[side]=path
            controls=list(control_kinds) if tick in check_ticks else []
            if multi and f['closed'] and side=='B':
                controls.extend(f"only-{ident}" for ident in exits)
            for kind in controls:
                draw(f,side,kind)
                path=f"controls/{side}-{tick:04d}-{kind}.png"
                save(path)
                record['controls'].append(dict(index=tick,side=side,kind=kind,path=path))
        record['frames'].append(row)
    (output/'render.json').write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    print(f"PASS native voxel capture: {len(record['frames'])} samples, two DX11 views",flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('resources','trajectory','output'):
        p.add_argument(name,type=Path)
    p.add_argument('--dll-dir',action='append',type=Path,default=[])
    a=p.parse_args()
    handles=[os.add_dll_directory(str(path)) for path in a.dll_dir]
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import blue
    sys.modules['_scheduler']=blue.LoadExtension('_scheduler')
    import scheduler
    errors=[]
    def run():
        try:
            capture(a.resources,a.trajectory,a.output)
        except Exception as e:
            errors.append(e)
    task=scheduler.tasklet(run)
    task()
    while task.alive:
        blue.os.Pump()
    if errors:
        raise errors[0]
