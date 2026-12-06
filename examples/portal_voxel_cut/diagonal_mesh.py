"""Build the shell of Destiny's Y-extruded convex polygons, in body coordinates."""

from collections import namedtuple
import math


Patch = namedtuple('Patch', 'vertices uv color normal cap')


def add(a,b):
    return tuple(x+y for x,y in zip(a,b))


def sub(a,b):
    return tuple(x-y for x,y in zip(a,b))


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def turn(p):
    return (-p[0],p[1],-p[2])


def key(p):
    # Adjacent prisms can compute a shared intersection by traversing the
    # underlying edge in opposite directions. Reconcile double roundoff only.
    return tuple(round(x,8) for x in p)


def shell(trace, body_id, side):
    """Cull paired internal faces, then triangulate convex upper/lower surfaces."""
    parent = body_id == trace['parentId']
    close = trace['closeEvent']
    source = sub(close['parent']['position'],trace['A'])
    at_close = next(f for f in trace['frames'] if f['tick']==close['tick'])
    if parent:
        origin = turn(source) if side=='B' else source
    else:
        ball = next(b for b in at_close['balls'] if b['id']==body_id)
        origin = sub(ball['position'],trace[side])
    theta = math.radians(trace['yawDegrees'])
    c,s = math.cos(theta),math.sin(theta)
    original = {v['id']:v['center'] for v in trace['cells']}
    pending = {}

    def face(points,cell_id,cap=False):
        # Parent is drawn at both mouths. Child vertices already use their own
        # endpoint's axes, including the exit's half-turn.
        if parent and side=='B':
            points = [turn(p) for p in points]
        match = tuple(sorted(key(p) for p in points))
        if match in pending:
            del pending[match]
        else:
            pending[match] = (points, cell_id, cap)

    for cell in trace['shapes'][str(body_id)]:
        i = cell['id']
        bottom = [(x,cell['yMin'],z) for x,z in cell['polygonXZ']]
        top = [(x,cell['yMax'],z) for x,z in cell['polygonXZ']]
        # CCW in the numeric XZ plane points toward -Y in 3D.
        face(bottom,i)
        face(top[::-1],i)
        for j in range(len(top)):
            k = (j+1)%len(top)
            face([bottom[j],top[j],top[k],bottom[k]],i,j==cell['seamEdge'])

    result = []
    for points,i,cap in pending.values():
        local = []
        for p in points:
            v = add(origin,p)
            x,y,z = sub(turn(v) if side=='B' else v,source)
            local.append(sub((c*x-s*z,y,s*x+c*z),original[i]))
        if any(abs(x)>.500001 for v in local for x in v):
            raise ValueError(f'face of cell {i} lies outside its original material')
        normal = cross(sub(points[1],points[0]),sub(points[2],points[0]))
        if cap:
            width = abs(points[2][0]-points[0][0])
            mid = .5*(points[2][0]+points[0][0])
            uv = [(p[0]-mid,q[1]) for p,q in zip(points,local)]
            color = (.98,.30,.045,width*.5)
        else:
            # Project onto the two varying *original* axes. Trimming a cell
            # preserves both the physical grid spacing and its material tint.
            axis = min(range(3),key=lambda k:max(p[k] for p in local)-min(p[k] for p in local))
            uv = [tuple(v for k,v in enumerate(p) if k!=axis) for p in local]
            shade = (.64,1.,.82)[axis]
            color = (.033*shade,(.57+.035*(i%3))*shade,(.72+.035*(i%2))*shade,0)
        if len(points)<=4:
            result.append(Patch(points,uv,color,normal,cap))
        else:
            for j in range(1,len(points)-1):
                indices = (0,j,j+1)
                result.append(Patch([points[k] for k in indices],[uv[k] for k in indices],color,normal,cap))
    return result


def measure(patches):
    """Integrate the *rendered* shell independently of the prism volume fields."""
    edges = {}
    signed, seam = [], []
    for patch in patches:
        p = patch.vertices
        for a,b in zip(p,p[1:]+p[:1]):
            a,b=key(a),key(b)
            edge=tuple(sorted((a,b)))
            edges.setdefault(edge,[]).append(a<b)
        for j in range(1,len(p)-1):
            a,b,c=p[0],p[j],p[j+1]
            signed.append(dot(a,cross(b,c))/6)
            if patch.cap:
                seam.append(.5*math.hypot(*cross(sub(b,a),sub(c,a))))
    if not edges or any(sorted(x)!=[False,True] for x in edges.values()):
        raise ValueError("the oriented surface has a boundary or non-manifold edge")
    return dict(signedVolumeM3=math.fsum(signed),capAreaM2=math.fsum(seam),
                capQuads=sum(p.cap for p in patches),triangles=len(signed),closed=True)


def corners(points,closed):
    """Corners for the projected bounds, including new plane intersections."""
    if closed:
        yield from points
        return
    for a,b in zip(points,points[1:]+points[:1]):
        if a[2]>=0:
            yield a
        if a[2]*b[2]<0:
            t=a[2]/(a[2]-b[2])
            yield tuple(x+t*(y-x) for x,y in zip(a,b))
