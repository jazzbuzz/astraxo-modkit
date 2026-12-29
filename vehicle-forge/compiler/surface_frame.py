"""Frame generation in final mesh space, including mirrored UVs."""
import itertools
import math
from math import hypot, isfinite

import numpy as np


def sub(a,b):
    return tuple(x-y for x,y in zip(a,b))


def cross(a,b):
    return tuple(a[i-2]*b[i-1]-a[i-1]*b[i-2] for i in range(3))


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def unit(v):
    size=hypot(*v)
    if not isfinite(size) or size<1e-12:
        raise ValueError("degenerate surface vector")
    return tuple(x/size for x in v)


def accumulate(target,face,v):
    for i in face:
        for j in range(3):
            target[i][j]+=v[j]


def normals(points,indices):
    sums=[[0.,0.,0.] for _ in points]
    for k in range(0,len(indices),3):
        a,b,c=face=indices[k:k+3]
        accumulate(sums,face,cross(sub(points[b],points[a]),sub(points[c],points[a])))
    return [unit(v) for v in sums]


def tangents(points,ns,uv,indices):
    ts=[[0.,0.,0.] for _ in points]
    bs=[[0.,0.,0.] for _ in points]
    if uv:
        for k in range(0,len(indices),3):
            a,b,c=face=indices[k:k+3]
            u,v=sub(uv[b],uv[a])
            s,t=sub(uv[c],uv[a])
            d=u*t-v*s
            if abs(d)<1e-12:
                continue
            edges=list(zip(sub(points[b],points[a]),sub(points[c],points[a])))
            accumulate(ts,face,[(t*x-v*y)/d for x,y in edges])
            accumulate(bs,face,[(u*y-s*x)/d for x,y in edges])
    for n,t,b in zip(ns,ts,bs,strict=True):
        n=unit(n)
        proj=dot(n,t)
        axis=sub(t,[proj*x for x in n])
        if hypot(*axis)<1e-12:
            axis=cross((0,0,1) if abs(n[2])<.9 else (1,0,0),n)
        axis=unit(axis)
        yield (*axis,-1 if dot(cross(n,axis),b)<0 else 1)


# The same over whole arrays (Astra XO Modkit). A car has some 300,000 corners, and one at a time in Python took most of a build. Every number has to come out
# the same to the last bit, so these do what Python does: math.hypot of three is CPython's vector_norm, and sum() of floats adds with Neumaier's compensation.

def two_product(x,y):
    """x*y and what rounding lost of it, exactly (Dekker's split; the same as fma(x, y, -x*y))."""
    z=x*y
    t=x*134217729.;xh=t-(t-x);xl=x-xh
    t=y*134217729.;yh=t-(t-y);yl=y-yh
    return z,((xh*yh-z)+xh*yl+xl*yh)+xl*yl


def hypot3(x,y,z):
    """math.hypot(x, y, z) for arrays, the same to the last bit: scaled by a power of two, squared without loss, then one correction step."""
    v=np.abs(x),np.abs(y),np.abs(z)
    top=np.maximum(np.maximum(v[0],v[1]),v[2])
    with np.errstate(all="ignore"):
        e=np.frexp(top)[1]
        scale=np.ldexp(1.,-e)
        total,f1,f2=np.ones_like(top),np.zeros_like(top),np.zeros_like(top)
        for a in v:
            hi,lo=two_product(a*scale,a*scale)
            s=total+hi;f2=f2+((total-s)+hi);total=s;f1=f1+lo
        h=np.sqrt(total-1.+(f1+f2))
        hi,lo=two_product(-h,h)
        s=total+hi;f2=f2+((total-s)+hi);total=s;f1=f1+lo
        h=(h+(total-1.+(f1+f2))/(2.*h))/scale
    out=np.where(top==0,0.,h)
    odd=~np.isfinite(top)|(e<-1021)             # infinities, NaN and the tiniest numbers: rare, Python does them
    if odd.any():
        out[odd]=[math.hypot(*t) for t in zip(*(np.broadcast_to(a,top.shape)[odd].tolist() for a in (x,y,z)))]
    return out


def fsum(*terms):
    """sum() of these, term by term over arrays: Python adds floats with Neumaier's compensation and an int plainly."""
    with np.errstate(invalid="ignore",over="ignore"):         # infinities make NaN in c, and then c is left out, as in Python
        f=0.+terms[0];c=np.zeros_like(f)
        for x in terms[1:]:
            if type(x) is int:
                f=f+x
                continue
            t=f+x
            c=c+np.where(np.abs(f)>=np.abs(x),(f-t)+x,(x-t)+f)
            f=t
        return np.where((c!=0)&np.isfinite(c),f+c,f)


def table(rows,width):
    """Rows of `width` numbers as an (n, width) array of floats: the same numbers as np.asarray(rows, float), three times as fast for a list of tuples."""
    if isinstance(rows,np.ndarray):
        return rows.astype(float,copy=False).reshape(-1,width)
    if len(rows) and len(rows[0])==width:
        out=np.fromiter(itertools.chain.from_iterable(rows),float)
        if len(out)==len(rows)*width:
            return out.reshape(-1,width)
    return np.asarray(rows,float).reshape(-1,width)            # anything else, with the errors of before


def extremes(points):
    """(lowest, highest) in each direction of (n, 3) points, as min() and max() of Python give them: the first of equal ones, so that -0.0 and 0.0 stay what they were."""
    k=np.arange(points.shape[1])
    return tuple(points[points.argmin(0),k].tolist()),tuple(points[points.argmax(0),k].tolist())


def _unit(v):
    size=hypot3(*v.T)
    if not np.isfinite(size).all() or (size<1e-12).any():
        raise ValueError("degenerate surface vector")
    return v/size[:,None]


def _cross(a,b):
    return np.stack([a[...,i-2]*b[...,i-1]-a[...,i-1]*b[...,i-2] for i in range(3)],-1)


def frames(points,ns,uv,indices):
    """tangents() for whole arrays: the directions (n, 3) and the handedness (n,) of +1 and -1."""
    p,n=table(points,3),table(ns,3)
    ts,bs=np.zeros((len(p),3)),np.zeros((len(p),3))
    if uv is not None and len(uv):
        q,f=table(uv,2),np.asarray(indices,np.intp).reshape(-1,3)
        a,b,c=f.T
        u,v=(q[b]-q[a]).T
        s,t=(q[c]-q[a]).T
        d=u*t-v*s
        keep=~(np.abs(d)<1e-12)                 # not >=: a face with a NaN goes in, as before, and then unit() says so
        f,u,v,s,t,d=f[keep],u[keep],v[keep],s[keep],t[keep],d[keep][:,None]
        x,y=p[f[:,1]]-p[f[:,0]],p[f[:,2]]-p[f[:,0]]
        # the faces add up in their order, one corner after the other, as before: bincount adds in the order it is given
        at=f.ravel()
        for target,value in ((ts,(t[:,None]*x-v[:,None]*y)/d),(bs,(u[:,None]*y-s[:,None]*x)/d)):
            value=np.repeat(value,3,0)
            for j in range(3):
                target[:,j]=np.bincount(at,value[:,j],len(p))
    if len(ts)!=len(n):
        raise ValueError("zip() argument 2 is shorter than argument 1" if len(n)<len(ts) else "zip() argument 2 is longer than argument 1")
    n=_unit(n)
    proj=fsum(*(n*ts).T)
    axis=ts-proj[:,None]*n
    flat=hypot3(*axis.T)<1e-12
    if flat.any():
        side=np.where((np.abs(n[flat,2])<.9)[:,None],[0,0,1],[1,0,0])
        axis[flat]=_cross(side,n[flat])
    axis=_unit(axis)
    return axis,np.where(fsum(*(_cross(n,axis)*bs).T)<0,-1,1)
