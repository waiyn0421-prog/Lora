# -*- coding: utf-8 -*-
"""Lora Auto Dim helpers. Revit 2023-2026 / IronPython-compatible."""
from Autodesk.Revit.DB import (FilteredElementCollector, BuiltInCategory, BuiltInParameter,
    DimensionType, Wall, Options, PlanarFace, XYZ, Line, ReferenceArray, ViewType,
    RevitLinkInstance, Reference, FamilyInstanceReferenceType, ViewDetailLevel, Dimension)

MM_PER_FOOT = 304.8
# Command-local cache of verified original wrappers for a safe fresh-subtransaction retry.
_raw_link_references = {}

# Use BuiltInCategory IDs rather than localized Category.Name values.
CATEGORY_IDS = {
    'Walls': int(BuiltInCategory.OST_Walls),
    'Doors': int(BuiltInCategory.OST_Doors),
    'Windows': int(BuiltInCategory.OST_Windows),
    'Structural Columns': int(BuiltInCategory.OST_StructuralColumns),
    'Structural Framing': int(BuiltInCategory.OST_StructuralFraming),
    'Grids': int(BuiltInCategory.OST_Grids),
    'Stairs': int(BuiltInCategory.OST_Stairs),
    'Floors': int(BuiltInCategory.OST_Floors),
}


def mm_to_ft(value):
    return float(value) / MM_PER_FOOT


def id_value(eid):
    try:
        return int(eid.Value)
    except Exception:
        try:
            return int(eid.IntegerValue)
        except Exception:
            return -1


def get_view_elements(doc, view):
    return list(FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType().ToElements())


def category_counts(elements):
    counts = dict((name, 0) for name in CATEGORY_IDS)
    for el in elements:
        try:
            cat = el.Category
            if cat is None:
                continue
            cid = id_value(cat.Id)
            for name, target_id in CATEGORY_IDS.items():
                if cid == target_id:
                    counts[name] += 1
                    break
        except Exception:
            pass
    return counts


def get_dimension_types(doc, view=None):
    """Return actual linear DimensionType objects only; spot/angular styles are excluded."""
    candidates = []
    collector_errors = []
    try:
        candidates = list(FilteredElementCollector(doc).OfClass(DimensionType).WhereElementIsElementType().ToElements())
    except Exception as ex:
        collector_errors.append('DimensionType collector: {}'.format(ex))
        try:
            for item in FilteredElementCollector(doc).WhereElementIsElementType().ToElements():
                try:
                    if item.GetType().Name == 'DimensionType':
                        candidates.append(item)
                except Exception:
                    pass
        except Exception as ex2:
            collector_errors.append('Fallback type scan: {}'.format(ex2))

    results = {}
    for item in candidates:
        try:
            if item is None or item.GetType().Name != 'DimensionType':
                continue
            if 'linear' not in str(item.StyleType).lower():
                continue
            name = ''
            try:
                name = item.Name
            except Exception:
                pass
            if not name:
                try:
                    p = item.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_NAME)
                    name = p.AsString() if p else ''
                except Exception:
                    name = ''
            if not name:
                continue
            label = '{} [Id {}] — Linear'.format(name, id_value(item.Id))
            results[label] = item
        except Exception:
            continue
    get_dimension_types.last_diagnostics = {
        'candidate_count': len(candidates),
        'result_count': len(results),
        'collector_errors': collector_errors,
    }
    return results


def _iter_solids(geometry):
    if geometry is None:
        return
    for obj in geometry:
        try:
            if obj.Faces is not None and obj.Volume > 1e-9:
                yield obj
        except Exception:
            try:
                for nested in _iter_solids(obj.GetInstanceGeometry()):
                    yield nested
            except Exception:
                pass


def wall_planar_refs(wall, view=None):
    """Return sorted end-face and side-face references. Curved walls are rejected by caller."""
    try:
        curve = wall.Location.Curve
        start, end = curve.GetEndPoint(0), curve.GetEndPoint(1)
        delta = XYZ(end.X - start.X, end.Y - start.Y, 0)
        if delta.GetLength() < 1e-8:
            return [], []
        direction = delta.Normalize()
        perp = XYZ(-direction.Y, direction.X, 0)
    except Exception:
        return [], []
    opts = Options()
    # A host view cannot be passed into geometry options for another document.
    if view is not None and view.Document.Equals(wall.Document):
        opts.View = view
    else:
        opts.DetailLevel = ViewDetailLevel.Fine
    opts.ComputeReferences = True
    opts.IncludeNonVisibleObjects = False
    ends, sides = [], []
    try:
        geom = wall.get_Geometry(opts)
        # Linked walls: use only original solid geometry (not copied instance
        # geometry, whose references cannot reliably create dimensions).
        solids = _original_solids(geom)
        for solid in solids:
            for face in solid.Faces:
                try:
                    if not isinstance(face, PlanarFace) or face.Reference is None:
                        continue
                    normal = face.FaceNormal
                    origin = face.Origin
                    tolerance = 0.999999
                    if abs(normal.DotProduct(direction)) > tolerance:
                        ends.append(((origin - start).DotProduct(direction), face.Reference))
                    elif abs(normal.DotProduct(perp)) > tolerance:
                        sides.append(((origin - start).DotProduct(perp), face.Reference))
                except Exception:
                    continue
    except Exception:
        pass

    def unique_sorted(items):
        out, seen = [], set()
        for pos, ref in sorted(items, key=lambda x: x[0]):
            try:
                key = ref.ConvertToStableRepresentation(wall.Document)
            except Exception:
                continue
            if key not in seen:
                seen.add(key)
                out.append((pos, ref))
        return out
    return unique_sorted(ends), unique_sorted(sides)


def _original_solids(geometry):
    if geometry is None:
        return
    for obj in geometry:
        try:
            if obj.Faces is not None and obj.Volume > 1e-9:
                yield obj
        except Exception:
            continue


def visible_link_instances(doc, view):
    return list(FilteredElementCollector(doc, view.Id).OfClass(RevitLinkInstance)
                .WhereElementIsNotElementType().ToElements())


def linked_elements_in_view(host_doc, view, link):
    """Revit 2024+ only. Never silently fall back to a whole-document scan."""
    linked_doc = link.GetLinkDocument()
    if linked_doc is None:
        raise ValueError('Link is unloaded or unavailable.')
    return list(FilteredElementCollector(host_doc, view.Id, link.Id)
                .WhereElementIsNotElementType().ToElements())


def linked_pick_elements(doc, refs, allowed_links):
    """Resolve a user-picked direct linked element by instance AND linked ID."""
    result = dict((id_value(link.Id), []) for link in allowed_links)
    seen = set()
    for ref in refs:
        try:
            lid = id_value(ref.ElementId)
            eid = id_value(ref.LinkedElementId)
            if lid not in result or eid < 0 or (lid, eid) in seen:
                continue
            link = doc.GetElement(ref.ElementId)
            linked_doc = link.GetLinkDocument()
            el = linked_doc.GetElement(ref.LinkedElementId) if linked_doc else None
            if el is not None and not isinstance(el, RevitLinkInstance):
                result[lid].append(el)
                seen.add((lid, eid))
        except Exception:
            continue
    return result


def normalize_link_stable(stable):
    """Normalize only the recognized direct-link wrapper; preserve all face tokens."""
    parts = stable.split(':')
    if len(parts) >= 4 and parts[1].startswith('RVTLINK/'):
        return ':'.join([parts[0], '0', 'RVTLINK'] + parts[2:])
    if len(parts) >= 5 and parts[1] == '0' and parts[2].startswith('RVTLINK/'):
        return ':'.join([parts[0], '0', 'RVTLINK'] + parts[3:])
    return stable


def to_host_reference(doc, ref, link):
    """Convert a source geometry reference; never substitute an element reference."""
    if ref is None:
        raise ValueError('Missing geometry reference.')
    if link is None:
        return ref
    expected_link = id_value(link.Id)
    expected_element = id_value(ref.ElementId)
    raw = ref.CreateLinkReference(link)
    if (id_value(raw.ElementId) != expected_link or
            id_value(raw.LinkedElementId) != expected_element or expected_element < 0):
        raise ValueError('Converted reference does not identify the intended linked element.')
    stable = raw.ConvertToStableRepresentation(doc)
    normalized = normalize_link_stable(stable)
    if normalized != stable:
        # NewDimension may reject the hosting-reference wrapper returned by
        # CreateLinkReference. Use the known dimension-style wrapper only
        # when parsing preserves the exact instance and linked element IDs.
        try:
            candidate = Reference.ParseFromStableRepresentation(doc, normalized)
            if (id_value(candidate.ElementId) == expected_link and
                    id_value(candidate.LinkedElementId) == expected_element and
                    normalize_link_stable(candidate.ConvertToStableRepresentation(doc)) == normalized):
                _raw_link_references[normalized] = raw
                return candidate
        except Exception:
            pass
    return raw


def alternate_link_refs(doc, refs):
    """Return verified raw wrappers only if at least one reference can change."""
    result=[]; changed=False
    for ref in refs:
        try:
            stable=ref.ConvertToStableRepresentation(doc)
            raw=_raw_link_references.get(normalize_link_stable(stable))
            if (raw is not None and raw.ConvertToStableRepresentation(doc)!=stable and
                    id_value(raw.ElementId)==id_value(ref.ElementId) and
                    id_value(raw.LinkedElementId)==id_value(ref.LinkedElementId)):
                result.append(raw);changed=True;continue
        except Exception:
            pass
        result.append(ref)
    return result if changed else None


def source_point(point, transform):
    return transform.OfPoint(point) if transform is not None else point


def plan_point(point, elevation):
    return XYZ(point.X, point.Y, elevation)


def source_owner_label(link, wall):
    if link is None:
        return 'Host wall {}'.format(id_value(wall.Id))
    return 'Link {} / wall {}'.format(id_value(link.Id), id_value(wall.Id))


def named_opening_refs(element):
    """Only complete Left/Right pairs; never guess anonymous family geometry."""
    refs = []
    for name, kind in [('Left', FamilyInstanceReferenceType.Left),
                       ('Right', FamilyInstanceReferenceType.Right)]:
        ref = None
        try:
            ref = element.GetReferenceByName(name)
        except Exception:
            pass
        if ref is None:
            try:
                matches = list(element.GetReferences(kind))
                if len(matches) == 1:
                    ref = matches[0]
            except Exception:
                pass
        if ref is None:
            return None
        refs.append(ref)
    return refs


def reference_token(doc, ref):
    # Include the link instance in the stable reference so two instances of
    # one RVT cannot collapse to one signature.
    stable = ref.ConvertToStableRepresentation(doc)
    if not stable:
        raise ValueError('Empty stable reference.')
    return normalize_link_stable(stable)


def reference_key(doc, refs):
    """Stable, order-independent key for duplicate dimension prevention."""
    keys = []
    for ref in refs:
        if ref is None:
            continue
        try:
            key = reference_token(doc, ref)
        except Exception:
            return None
        if key not in keys:
            keys.append(key)
    if len(keys) < 2:
        return None
    return tuple(sorted(keys))


def is_dimension(element):
    return isinstance(element, Dimension)


def existing_dimension_keys(doc, view, dim_type):
    """Collect signatures of existing linear dimensions in this view; failures are non-fatal."""
    signatures = set()
    scan_errors = []
    try:
        elements = FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType().ToElements()
    except Exception as ex:
        return signatures, ['Could not scan existing dimensions: {}'.format(ex)]
    wanted_type_id = id_value(dim_type.Id)
    unreadable = 0
    for element in elements:
        try:
            if not is_dimension(element):
                continue
            try:
                if id_value(element.GetTypeId()) != wanted_type_id:
                    continue
            except Exception:
                continue
            refs = element.References
            key = reference_key(doc, [r for r in refs])
            if key:
                signatures.add(key)
            else:
                unreadable += 1
        except Exception:
            unreadable += 1
            continue
    if unreadable:
        scan_errors.append('{} existing dimensions or elements could not be signature-checked.'.format(unreadable))
    return signatures, scan_errors


def make_dimension(doc, view, refs, line, dim_type):
    make_dimension.last_error = None
    ra = ReferenceArray()
    seen = set()
    for ref in refs:
        if ref is None:
            continue
        try:
            key = reference_token(doc, ref)
        except Exception as ex:
            make_dimension.last_error = str(ex)
            return None
        if key in seen:
            continue
        seen.add(key)
        ra.Append(ref)
    if ra.Size < 2:
        make_dimension.last_error = 'Fewer than two unique references.'
        return None
    try:
        result = doc.Create.NewDimension(view, line, ra, dim_type)
        make_dimension.last_error = None
        return result
    except Exception as ex:
        make_dimension.last_error = str(ex)
        return None


def visible_wall_elements(doc, view):
    try:
        return list(FilteredElementCollector(doc, view.Id).OfClass(Wall).WhereElementIsNotElementType().ToElements())
    except Exception:
        return []


def is_straight_wall(wall):
    try:
        return wall.Location.Curve.GetType().Name == 'Line'
    except Exception:
        return False


def intersects_view_crop(element, view, transform):
    """Conservative rectangular crop rejection in host-view crop coordinates.

    The Revit 2024+ collector already applies linked visibility; its results
    may contain out-of-crop candidates. This does not claim exact nonrectangular
    or split-crop clipping. A missing box is kept for preflight.
    """
    try:
        if not view.CropBoxActive:
            return True
        crop = view.CropBox
        box = element.get_BoundingBox(None)
        if box is None or crop is None:
            return True
        inv = crop.Transform.Inverse
        points = []
        for x in (box.Min.X, box.Max.X):
            for y in (box.Min.Y, box.Max.Y):
                for z in (box.Min.Z, box.Max.Z):
                    point = box.Transform.OfPoint(XYZ(x, y, z))
                    points.append(inv.OfPoint(source_point(point, transform)))
        return not (max(p.X for p in points) < crop.Min.X or
                    min(p.X for p in points) > crop.Max.X or
                    max(p.Y for p in points) < crop.Min.Y or
                    min(p.Y for p in points) > crop.Max.Y)
    except Exception:
        # Never expand beyond the actual collector's candidates.
        return True
