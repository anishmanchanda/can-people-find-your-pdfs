"""Normalised silhouettes for comparing embedded glyphs."""
from fontTools.pens.basePen import BasePen
from fontTools.pens.pointPen import PointToSegmentPen
import numpy as np
from PIL import Image, ImageChops, ImageDraw


class _ContourPen(BasePen):
    def __init__(self):
        super().__init__(None)
        self.contours = []

    def _moveTo(self, point):
        self.contours.append([point])

    def _lineTo(self, point):
        self.contours[-1].append(point)

    def _qCurveToOne(self, control, end):
        self._curve((self._getCurrentPoint(), control, end))

    def _curveToOne(self, first, second, end):
        self._curve((self._getCurrentPoint(), first, second, end))

    def _curve(self, points):
        for t in np.linspace(0, 1, 9)[1:]:
            step = np.array(points)
            while len(step) > 1:
                step = (1-t) * step[:-1] + t * step[1:]
            self._lineTo(tuple(step[0]))


def silhouette(shape, size=24):
    signature, points = shape
    pen = _ContourPen()
    if isinstance(signature[0][0], str):  # CFF segment recording
        start = 0
        for operator, count in signature:
            getattr(pen, operator)(*points[start:start+count])
            start += count
    else:
        endpoints, flags = signature
        point_pen = PointToSegmentPen(pen)
        start = 0
        for end in endpoints:
            point_pen.beginPath()
            for i in range(start, end+1):
                point_pen.addPoint(tuple(points[i]), 'qcurve' if flags[i] else None)
            point_pen.endPath()
            start = end+1
    points = np.concatenate(pen.contours)
    origin = points.min(axis=0)
    extent = np.ptp(points, axis=0)
    scale = (size - 1) / max(extent.max(), 1)
    offset = (size - 1 - extent * scale) / 2
    mask = Image.new('1', (size, size))
    for contour in pen.contours:
        layer = Image.new('1', mask.size)
        xy = (np.array(contour) - origin) * scale + offset
        xy[:, 1] = size - 1 - xy[:, 1]
        if len(xy) >= 3:
            ImageDraw.Draw(layer).polygon([tuple(point) for point in xy], fill=1)
        mask = ImageChops.logical_xor(mask, layer)
    return mask


# Verified straight half forms. Each reference is a packed 24×24 silhouette.
_REFERENCES = {
    '"': (
        # ajmer.pdf devlys010
        '7fff007fff007fff0003f00003f80003bc00039e00038f000387000383800381c00380e0'
        '03807003803803801c03800c03800403c00001c00401e01c00f83c007ffc001ff0000100',
        # delhihc.pdf krutidev010
        '7fff007fff007fff0003f00003f80003bc00039e00038f000387000383800381c00380e0'
        '03807003803803801c03800c03800403c00001c00400e01c00f83c007ffc001ff0000100',
        # ncpsl.pdf krutidev010
        '0ffe000ffe0001f00001d80001cc0001c60001c20001c10001c18001c0c001c06001c020'
        '00c00000c02000f0e0003fe0000f80000000000000000000000000000000000000000000',
        # ddp.pdf krutidev041
        '7fffe07fffe07fffe07fffe00f78000f3c000f1c000f0e000f0f000f07800f03800f01c0'
        '0f00e00f00700f00700f00380f801c07c00c07e01c03f8fc01fffc00fffc007fe0000200',
        # ddp.pdf krutidev016
        '3fff003fff003fff0001f00001f80001b800019c00018e00018f000187800183c00181c0'
        '0180e001807001807801803801c01801c00801c01800f03800fc78003ff0001fe0000100',
        # ddp.pdf krutidev043
        '1ffff81ffff83ffff03ffff007bc000f9c000f9e000f0e000f0f001f07001f03801e0380'
        '3e01c03e00c03e00e03e00603e00703e00303f01e01fc7e00fffe007ffc003fc00002000',
        # ddp.pdf krutidev044
        '1fff801fff801fff8003b800039800039c00038c00038e00038600038700038380038180'
        '0381c00380c00380e003806003807003c03001c07000f07000fff0007fe0003f80000400',
        # doitc.pdf devlys040
        '7fffe07fffe07fffe00f78000f38000f1c000f0e000f0f000f07000f03800f01c00f00c0'
        '0f00600f00300f00380f001807000c07800407c01c03e03c01fffc00fffc003fe0000200',
        # rajcomp.pdf krutidev010
        '7fff007fff007fff0003f00003f80003bc00039e00038f000387000383800381c00380e0'
        '03807003803803801c03800c03800403c00001c00400e01c00f83c003ffc001ff0000100',
    ),
    "'": (
        # ajmer.pdf devlys010
        '1ffff01fe3f00181c00180c00180e00180600180e001c1e000ffe0003ee00001e00003c0'
        '010f8007ff8003fe0001f80000f000007800001c00000f000007800003c0000180000080',
        # ddp.pdf krutidev043
        '003fc0007fe000fff001f9f001f0f001e0f003e0f001fff001fef001ffe0003fe00807c0'
        '0c7fc00fff801ffe001ff80003e00003e00001e00001e30001ff0001fe0000fe00001000',
        # rajcomp.pdf krutidev010
        '1ffff01fe3f00181c00180c00180e00180600180e001c1e000ffe0003ee00001c00003c0'
        '010f8007ff8003fe0001f80000f000007800001c00000f000007800003c0000180000080',
    ),
}


def quote_shape(shapes):
    """Require at most 12% differing pixels and a lead of at least 8 percentage points."""
    if not shapes:
        return None, None
    choices = {}
    for shape in shapes:
        bits = int.from_bytes(silhouette(shape).tobytes())
        scores = sorted((min((bits ^ int(ref, 16)).bit_count() for ref in refs), char)
                        for char, refs in _REFERENCES.items())
        (best, char), (other, _) = scores
        if best > 69 or other - best < 47:
            return None, None
        choices[char] = max(best, choices.get(char, 0))
    return next(iter(choices.items())) if len(choices) == 1 else (None, None)
