"""Bake glTF factors once before native compression. Pillow is needed only for images."""
from io import BytesIO


def bake(data, factors, *, linear_rg=False):
    from PIL import Image
    from native_materials import srgb
    with Image.open(BytesIO(data)) as source:
        r,g,b,a = source.convert("RGBA").split()
    if linear_rg:
        # glTF metallic=B, roughness=G. The reference encoder accepts RG.
        channels = (b.point(lambda x: round(x*factors[0])),
                    g.point(lambda x: round(x*factors[1])),
                    Image.new("L",r.size,0), Image.new("L",r.size,255))
    else:
        def linear(x):
            return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4
        channels = [ch.point([srgb(linear(v/255)*f) for v in range(256)])
                    for ch,f in zip((r,g,b),factors)]
        channels.append(a.point(lambda x: round(x*factors[3])))
    output=BytesIO()
    Image.merge("RGBA",channels).save(output,format="PNG")
    return output.getvalue()


def grayscale_emission(image):
    from PIL import Image
    gray = image.convert("L")
    return Image.merge("RGBA",(gray,gray,gray,image.convert("RGBA").getchannel("A")))


def colour_spread(image):
    import numpy as np
    return np.ptp(np.asarray(image.convert("RGB")),axis=2)


def neutral_emission(image, uv=None, indices=None, *, spread=None, check=False):
    """Verify neutral emission globally or in the selected triangle UV domain.

    Astra XO Modkit: `spread` reuses one measurement of the picture for many lamps, and
    `check` answers yes or no without building the grey copy nobody asked for.
    """
    import numpy as np
    from PIL import Image
    # Near-grayscale block compression can leave sparse chroma in a mask.
    if spread is None:
        spread = colour_spread(image)
    if spread.max()>36 or np.count_nonzero(spread>2)>.01*spread.size:
        # A mixed atlas can include colored indicators elsewhere. Check every
        # triangle in this primitive, not just its vertices or the whole atlas.
        if uv is None or indices is None:
            return None
        from PIL import ImageDraw
        points = np.asarray(uv,dtype=float)
        triangles = points[indices.reshape(-1,3)]
        triangles -= np.floor(triangles.min(axis=1,keepdims=True))
        if triangles.max()>2:
            return None
        shapes = [np.floor((tri-[x,y])*image.size).astype(int) for tri in triangles
                  for x in range(1+int(tri[:,0].max())) for y in range(1+int(tri[:,1].max()))]
        # Astra XO Modkit: draw only the part of the picture this lamp touches.
        corners = np.concatenate(shapes)
        low = np.clip(corners.min(0),0,np.array(image.size)-1)
        high = np.clip(corners.max(0),low,np.array(image.size)-1)+1
        cover = Image.new("1",tuple((high-low).tolist()))
        draw = ImageDraw.Draw(cover)
        for pixels in shapes:
            draw.polygon((pixels-low).ravel().tolist(),fill=1)
        active = spread[low[1]:high[1],low[0]:high[0]][np.asarray(cover)]
        if not active.size or active.max()>20 or np.median(active)>8:
            return None
    return True if check else grayscale_emission(image)
