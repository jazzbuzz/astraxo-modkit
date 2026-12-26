"""Array helpers the preview shares with the project checks. No Qt or OpenGL here, so a build runs without them."""
import numpy as np

OCCUPANT_COLOR=(1,.66,.17)


def array(doc,blob,key):
    a=doc["accessors"][key]
    view=doc["bufferViews"][a["bufferView"]]
    dt=np.dtype({5121:"u1",5123:"<u2",5125:"<u4",5126:"<f4"}[a["componentType"]])
    width={"VEC4":4,"VEC3":3,"VEC2":2,"SCALAR":1}[a["type"]]
    return np.ndarray((a["count"],width),dt,blob,view.get("byteOffset",0)+a.get("byteOffset",0),
                      strides=(view.get("byteStride",dt.itemsize*width),dt.itemsize))
