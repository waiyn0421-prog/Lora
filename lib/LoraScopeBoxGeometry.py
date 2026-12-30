# -*- coding: utf-8 -*-
"""Scope Box Studio's host-independent geometry. All coordinates are internal feet.

No Revit or CLR imports; compatible with Python 2.7 and Python 3.
"""
import math

MM_PER_FOOT = 304.8
POS_TOL = 1.0 / MM_PER_FOOT
DIM_TOL = 2.0 / MM_PER_FOOT
ANG_TOL = math.radians(0.05)


def finite(value):
    return not (math.isnan(value) or math.isinf(value))


def number(value, label):
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError('%s must be a number.' % label)
    if not finite(result):
        raise ValueError('%s must be finite.' % label)
    return result


def add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def scale(a, factor):
    return (a[0] * factor, a[1] * factor)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def norm(a):
    return math.hypot(a[0], a[1])


def unit(a):
    length = norm(a)
    if length <= POS_TOL:
        raise ValueError('An edge is too short (minimum 1 mm).')
    return scale(a, 1.0 / length)


def perp(a):
    return (-a[1], a[0])


def angle(a):
    return math.atan2(a[1], a[0])


def signed_axis_delta(source, target):
    """Smallest signed angle from source to target, treating both as undirected axes."""
    return (target - source + math.pi / 2.0) % math.pi - math.pi / 2.0


def close(a, b, tol=POS_TOL):
    return norm(sub(a, b)) <= tol


def unique(points, tol=POS_TOL):
    result = []
    for p in points:
        if not any(close(p, q, tol) for q in result):
            result.append(p)
    return result


def rectangle(center, u, length, width):
    length, width = number(length, 'Length'), number(width, 'Width')
    center = (number(center[0], 'Center X'), number(center[1], 'Center Y'))
    u = unit((number(u[0], 'Axis X'), number(u[1], 'Axis Y')))
    if min(length, width) <= POS_TOL:
        raise ValueError('Both dimensions must exceed 1 mm.')
    return {'center': center, 'u': u, 'length': length, 'width': width}


def corners(rect):
    c, u = rect['center'], rect['u']
    a = scale(u, rect['length'] / 2.0)
    b = scale(perp(u), rect['width'] / 2.0)
    return [sub(sub(c, a), b), add(sub(c, b), a),
            add(add(c, a), b), add(sub(c, a), b)]


def same_points(a, b, tol=DIM_TOL):
    """Bidirectional one-to-one corner match (not an axis-aligned bounding box)."""
    if len(a) != len(b):
        return False
    remaining = list(b)
    for p in a:
        matches = [(norm(sub(p, q)), i) for i, q in enumerate(remaining)]
        if not matches:
            return False
        distance, idx = min(matches)
        if distance > tol:
            return False
        del remaining[idx]
    return not remaining


def rectangle_from_points(points):
    pts = unique(points)
    if len(pts) != 4:
        raise ValueError('Expected exactly four distinct rectangular corners.')
    c = (sum(p[0] for p in pts) / 4.0, sum(p[1] for p in pts) / 4.0)
    pts.sort(key=lambda p: angle(sub(p, c)))
    vectors = [sub(pts[(i + 1) % 4], pts[i]) for i in range(4)]
    directions = [unit(v) for v in vectors]
    lengths = [norm(v) for v in vectors]
    if any(abs(dot(directions[i], directions[(i + 1) % 4])) > math.sin(ANG_TOL)
           for i in range(4)):
        raise ValueError('The corners do not form a rectangle (90 degree corners required).')
    if abs(lengths[0] - lengths[2]) > DIM_TOL or abs(lengths[1] - lengths[3]) > DIM_TOL:
        raise ValueError('Opposite sides must have equal lengths.')
    i = 0 if lengths[0] >= lengths[1] else 1
    rect = rectangle(c, directions[i], (lengths[i] + lengths[i + 2]) / 2.0,
                     (lengths[(i + 1) % 4] + lengths[(i + 3) % 4]) / 2.0)
    if not same_points(pts, corners(rect)):
        raise ValueError('Rectangular corner fit exceeds 2 mm.')
    return rect


def rectangle_from_lines(lines3):
    """Require exactly four coplanar straight segments that form a closed rectangle."""
    if len(lines3) != 4:
        raise ValueError('Select exactly four straight boundary lines.')
    points = [p for line in lines3 for p in line]
    if max(p[2] for p in points) - min(p[2] for p in points) > POS_TOL:
        raise ValueError('Boundary lines must lie in the same horizontal plane.')
    lines = [(a[:2], b[:2]) for a, b in lines3]
    rect = rectangle_from_points([p for ln in lines for p in ln])
    ordered = corners(rect)
    edges = [(ordered[i], ordered[(i + 1) % 4]) for i in range(4)]
    for x, y in lines:
        found = [i for i, (a, b) in enumerate(edges)
                 if ((close(x, a, DIM_TOL) and close(y, b, DIM_TOL)) or
                     (close(x, b, DIM_TOL) and close(y, a, DIM_TOL)))]
        if len(found) != 1:
            raise ValueError('Lines must be the four perimeter edges, not diagonals.')
        edges.pop(found[0])
    if edges:
        raise ValueError('Boundary is not closed.')
    return rect


def rectangle_from_three(a, b, c):
    """First edge fixes length and orientation; third point defines the signed perpendicular width."""
    a, b, c = a[:2], b[:2], c[:2]
    ab = sub(b, a)
    u = unit(ab)
    width = dot(sub(c, a), perp(u))
    center = add(add(a, scale(ab, 0.5)), scale(perp(u), width / 2.0))
    return rectangle(center, u, norm(ab), abs(width))


def box_from_points(points):
    """Read a vertical rectangular prism from actual geometry vertices."""
    if not points:
        raise ValueError('No scope box geometry could be read.')
    bottom, top = min(p[2] for p in points), max(p[2] for p in points)
    if top - bottom <= POS_TOL:
        raise ValueError('Scope box height is too small.')
    if any(min(abs(p[2] - bottom), abs(p[2] - top)) > POS_TOL for p in points):
        raise ValueError('Unexpected scope box geometry: intermediate elevations.')
    lower = unique([p[:2] for p in points if abs(p[2] - bottom) <= POS_TOL])
    upper = unique([p[:2] for p in points if abs(p[2] - top) <= POS_TOL])
    rect = rectangle_from_points(lower)
    if not same_points(lower, upper):
        raise ValueError('Scope box is not a vertical rectangular prism.')
    return {'rect': rect, 'bottom': bottom, 'top': top}


def fit_rotation(source, target):
    """Return smallest valid rotation mapping matching side lengths to target axes."""
    candidates = []
    a, b = source['length'], source['width']
    c, d = target['length'], target['width']
    sa, ta = angle(source['u']), angle(target['u'])
    if abs(a - c) <= DIM_TOL and abs(b - d) <= DIM_TOL:
        candidates.append(signed_axis_delta(sa, ta))
    if abs(a - d) <= DIM_TOL and abs(b - c) <= DIM_TOL:
        candidates.append(signed_axis_delta(sa + math.pi / 2.0, ta))
    if not candidates:
        raise ValueError('Native scope box footprint does not match the target dimensions (2 mm tolerance). '
                         'Adjust the native grips or recreate it on the guide, then retry.')
    return min(candidates, key=abs)


def rotate_rect(rect, radians):
    c, s = math.cos(radians), math.sin(radians)
    x, y = rect['u']
    return rectangle(rect['center'], (c*x-s*y, s*x+c*y), rect['length'], rect['width'])


def align_rotation(rect, reference, side, offset_deg):
    """Choose long/short/nearest physical edge and align it to a reference direction."""
    theta = angle(reference) + math.radians(number(offset_deg, 'Angle offset'))
    current = angle(rect['u'])
    axes = {'long': [current if rect['length'] >= rect['width'] else current + math.pi/2],
            'short': [current + math.pi/2 if rect['length'] >= rect['width'] else current],
            'nearest': [current, current + math.pi/2]}
    return min([signed_axis_delta(a, theta) for a in axes[side]], key=abs)


def edge_shift(rect, origin, direction, offset):
    """Move the nearest of two parallel edges onto the offset reference line."""
    n = perp(unit(direction))
    projections = [dot(sub(p, origin), n) for p in corners(rect)]
    nearest = min([min(projections), max(projections)], key=lambda v: abs(v - offset))
    return scale(n, offset - nearest)


def vertical(bottom_level, bottom_offset_mm, top_level, top_offset_mm):
    lo = number(bottom_level, 'Bottom level') + number(bottom_offset_mm, 'Bottom offset') / MM_PER_FOOT
    hi = number(top_level, 'Top level') + number(top_offset_mm, 'Top offset') / MM_PER_FOOT
    if hi - lo <= POS_TOL:
        raise ValueError('Top elevation must exceed bottom elevation by more than 1 mm.')
    return lo, hi
