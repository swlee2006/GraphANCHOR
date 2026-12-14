"""Deterministic display identity from a local PDF cover; no remote image service."""
import colorsys,hashlib
from collections import Counter
from pathlib import Path
from functools import lru_cache
import fitz

@lru_cache(maxsize=128)
def _palette(path,mtime,size):
    with fitz.open(path) as pdf:
        page=pdf[0];image=page.get_pixmap(matrix=fitz.Matrix(120/page.rect.width,120/page.rect.width),alpha=False,colorspace=fitz.csRGB)
    buckets=Counter()
    for r,g,b in zip(image.samples[0::3],image.samples[1::3],image.samples[2::3]):
        h,l,s=colorsys.rgb_to_hls(r/255,g/255,b/255)
        if .13<l<.88 and s>.22:buckets[int(h*36)%36]+=s
    if buckets:
        hue=(buckets.most_common(1)[0][0]+.5)/36;origin='pdf_cover'
    else:
        hue=int(hashlib.sha256(image.samples).hexdigest()[:8],16)/0xffffffff;origin='neutral_cover_fallback'
    # Adjust luminance for a usable map stroke while retaining the cover hue.
    lightness=.39
    def contrast(rgb):
        linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
        return 1.05/(sum(v*w for v,w in zip(linear,[.2126,.7152,.0722]))+.05)
    while contrast(colorsys.hls_to_rgb(hue,lightness,.52))<4.6:lightness-=.01
    color='#'+''.join(f'{round(c*255):02x}' for c in colorsys.hls_to_rgb(hue,lightness,.52))
    return dict(color=color,color_origin=origin,color_policy='cover_hue_accessible_luminance_v2')

def palette(pdf):
    pdf=Path(pdf);stat=pdf.stat();return dict(_palette(str(pdf),stat.st_mtime_ns,stat.st_size))
