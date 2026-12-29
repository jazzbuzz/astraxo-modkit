"""Encoder for measured vehicle mesh streams. Input vectors use target axes."""
import math
import struct

import numpy as np


def unit(vector):
    if len(vector) != 3 or not all(map(math.isfinite, vector)):
        raise ValueError("expected three finite components")
    length = math.hypot(*vector)
    if not math.isclose(length, 1, abs_tol=0.005):
        raise ValueError("expected a unit direction")
    return tuple(v / length for v in vector)


def quantize10(value):
    return min(1023, max(0, round((value + 1) * 511.5)))


def normal_word(normal, auxiliary):
    """Format 0x21. Caller supplies bits 20..30 from its mesh layout."""
    if not 0 <= auxiliary < 2048:
        raise ValueError("invalid auxiliary normal bits")
    x, y, z = unit(normal)
    scale = abs(x) + abs(y) + abs(z)
    x, y = x / scale, y / scale
    if z < 0:
        x, y = math.copysign(1 - abs(y), x), math.copysign(1 - abs(x), y)
    return 0x80000000 | auxiliary << 20 | quantize10(y) << 10 | quantize10(x)


def frame_bits(normal, tangent):
    """The bits 20 to 30 of the normal: which way the first texture coordinate runs over the surface (Astra XO Modkit). Bumps and the light on paint need it.

    Ten bits are the angle around the normal, counted backwards from the first direction of the frame of Duff and others (Building an Orthonormal Basis, Revisited), the
    eleventh is 1 where the picture is not mirrored. Measured on the 100,679 corners of the Phoenix that have it: the same number on seven of ten, the next one on most others.
    With 0 here, as before, the light turned on every other face, and glossy paint looked like satin.
    """
    # the frame turns round where the normal crosses the horizon, so it has to be the normal as it is rounded in the file
    word = normal_word(normal, 0)
    x, y = (word & 1023) / 511.5 - 1, (word >> 10 & 1023) / 511.5 - 1
    z = 1 - abs(x) - abs(y)
    if z < 0:
        x, y = math.copysign(1 - abs(y), x), math.copysign(1 - abs(x), y)
    size = math.hypot(x, y, z)
    x, y, z = x / size, y / size, z / size
    s = 1. if z >= 0 else -1.
    a = -1 / (s + z)
    b = x * y * a
    first, second = (1 + s * x * x * a, s * b, -s * x), (b, s + y * y * a, -y)
    turn = math.atan2(sum(p * q for p, q in zip(tangent, second)), sum(p * q for p, q in zip(tangent, first))) / math.tau % 1
    return round((1 - turn) * 1023) | (1024 if tangent[3] > 0 else 0)


def tangent_word(tangent):
    """Format 0x27 uses 10-bit RGB direction and two-bit handedness."""
    if len(tangent) != 4 or tangent[3] not in (-1, 1):
        raise ValueError("invalid tangent handedness")
    x, y, z = map(quantize10, unit(tangent[:3]))
    return x | y << 10 | z << 20 | (3 if tangent[3] < 0 else 0) << 30


def nearer(uv, indices, room=3.99):
    """(for each new corner the old one it copies, the triangles, the places of the corners in the picture), all of them near enough to the middle for the short format
    (Astra XO Modkit). A picture that repeats looks the same one picture further, so every triangle moves by whole pictures, by four at once where that is enough: then
    neighbours stay together, and only a corner between two moves is there twice. None when one triangle reaches over more pictures than the format holds."""
    values, tri = np.asarray(uv, float), np.asarray(indices, np.int64).reshape(-1, 3)
    if not np.isfinite(values).all():
        return None
    low, high = values[tri].min(1), values[tri].max(1)
    outside = lambda way: (np.maximum(np.abs(low - way), np.abs(high - way)) > room).any(1)
    way = 4 * np.round((low + high) / 8)
    far = outside(way)
    way[far] = np.round((low[far] + high[far]) / 2)
    if outside(way).any():
        return None
    key, corner = np.unique(np.concatenate([tri.reshape(-1, 1), np.repeat(way, 3, 0).astype(np.int64)], 1), axis=0, return_inverse=True)
    return key[:, 0], corner.reshape(-1), values[key[:, 0]] - key[:, 1:]


def encode_uv(uvs, fmt):
    if fmt not in (0x28, 0x42):
        raise ValueError("unsupported UV stream format")
    from surface_frame import table
    try:
        values = table(uvs, 2) if len(uvs) else np.zeros((0, 2))
    except ValueError:
        values = np.zeros((0, 3))
    if values.ndim == 2 and values.shape[1] == 2 and len(values) == len(uvs) and np.isfinite(values).all():         # all at once (Astra XO Modkit). Anything odd goes the old way, with its errors
        if fmt == 0x42:
            with np.errstate(over="ignore"):
                packed = values.astype("<f4")
            if np.isfinite(packed).all():
                return packed.tobytes()
        else:
            fixed = np.rint(values * 8192)              # round() is half to even, and so is rint
            if ((fixed >= -32768) & (fixed <= 32767)).all():
                return fixed.astype("<i2").tobytes()
    out = bytearray()
    for uv in uvs:
        if len(uv) != 2 or not all(map(math.isfinite, uv)):
            raise ValueError("expected two finite UV coordinates")
        if fmt == 0x42:
            out.extend(struct.pack("<ff", *uv))
        else:
            values = tuple(round(v * 8192) for v in uv)
            if any(not -32768 <= n <= 32767 for n in values):
                raise ValueError("UV outside the fixed-point range")
            out.extend(struct.pack("<hh", *values))
    return bytes(out)

def shading_words(normals, axes, signs):
    """normal_word(n, frame_bits(n, t)) and tangent_word(t) for whole arrays (Astra XO Modkit): the same words, to the bit. normals (n, 3), the frames as
    surface_frame.frames() gives them: axes (n, 3) and signs (n,) of +1 and -1."""
    from surface_frame import hypot3, fsum, table
    n, axes, signs = table(normals, 3), np.asarray(axes, float).reshape(-1, 3), np.asarray(signs)
    if len(n) != len(axes) or len(n) != len(signs):
        raise ValueError("zip() arguments of different length")
    if not np.isin(signs, (-1, 1)).all():
        raise ValueError("invalid tangent handedness")

    def unit(v):
        if not np.isfinite(v).all():
            raise ValueError("expected three finite components")
        length = hypot3(*v.T)
        if not ((length == 1) | (np.abs(length - 1) <= np.maximum(1e-09 * np.maximum(np.abs(length), 1), 0.005))).all():       # math.isclose
            raise ValueError("expected a unit direction")
        return v / length[:, None]

    def quantize10(value):
        return np.clip(np.rint((value + 1) * 511.5), 0, 1023).astype(np.int64)

    x, y, z = unit(n).T
    scale = np.abs(x) + np.abs(y) + np.abs(z)
    x, y = x / scale, y / scale
    down = z < 0
    x, y = np.where(down, np.copysign(1 - np.abs(y), x), x), np.where(down, np.copysign(1 - np.abs(x), y), y)
    qx, qy = quantize10(x), quantize10(y)
    # frame_bits(): the frame of the normal as it is rounded in the file
    x, y = qx / 511.5 - 1, qy / 511.5 - 1
    z = 1 - np.abs(x) - np.abs(y)
    down = z < 0
    x, y = np.where(down, np.copysign(1 - np.abs(y), x), x), np.where(down, np.copysign(1 - np.abs(x), y), y)
    size = hypot3(x, y, z)
    x, y, z = x / size, y / size, z / size
    s = np.where(z >= 0, 1., -1.)
    a = -1 / (s + z)
    b = x * y * a
    ax, ay, az = axes.T
    along = fsum(ax * (1 + s * x * x * a), ay * (s * b), az * (-s * x))
    across = fsum(ax * b, ay * (s + y * y * a), az * -y)
    turn = np.array(list(map(math.atan2, across.tolist(), along.tolist()))) / math.tau % 1        # math.atan2 itself: the same function as before, whatever numpy uses
    bits = np.rint((1 - turn) * 1023).astype(np.int64) | np.where(signs > 0, 1024, 0)
    if not ((bits >= 0) & (bits < 2048)).all():
        raise ValueError("invalid auxiliary normal bits")
    normal = (0x80000000 | bits << 20 | qy << 10 | qx).astype("<u4")
    tx, ty, tz = quantize10(unit(axes)).T
    tangent = (tx | ty << 10 | tz << 20 | np.where(signs < 0, 3, 0) << 30).astype("<u4")
    return normal, tangent


def encode_shading_streams(normals, tangents, texcoords, auxiliary, *, uv_format):
    """Build slots 2, 11 and 3 from glTF attributes and per-vertex auxiliary bits.

    Converts glTF Y-up directions to RAGE Z-up using a proper rotation.
    """
    normal_data, tangent_data = bytearray(), bytearray()
    for normal, tangent, extras in zip(normals, tangents, auxiliary, strict=True):
        x, y, z = normal
        tx, ty, tz, sign = tangent
        normal_data.extend(struct.pack("<I", normal_word((x, -z, y), extras)))
        tangent_data.extend(struct.pack("<I", tangent_word((tx, -tz, ty, sign))))
    uv_data = encode_uv(texcoords, uv_format)
    uv_stride = 4 if uv_format == 0x28 else 8
    if not normal_data or len(normal_data)//4 != len(uv_data)//uv_stride:
        raise ValueError("inconsistent shading attribute counts")
    return {2:bytes(normal_data), 3:uv_data, 11:bytes(tangent_data)}
