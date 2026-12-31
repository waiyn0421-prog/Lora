# -*- coding: utf-8 -*-
"""Auto Dim Studio V2: read-only proposal planning, scoped sources, native commit.
Plan views only. No speculative proxy geometry, and no transactions in preflight.
IronPython 2.7 compatible source; native runtime qualification is separate.
"""
import math
import Autodesk.Revit.DB as DB
from Autodesk.Revit.DB import XYZ, Line
import LoraAutoDim as H

CATEGORIES = ('Walls', 'Doors', 'Windows', 'Grids', 'Structural Columns', 'Structural Framing', 'Floors', 'Stairs')
SUPPORTED = ('Walls', 'Doors', 'Windows', 'Grids', 'Structural Columns')
RULES = (
    ('overall', 'Straight wall length', ('Walls',)),
    ('openings', 'Opening and wall-gap chain', ('Doors', 'Windows')),
    ('opening_width', 'Individual opening widths', ('Doors', 'Windows')),
    ('thickness', 'Wall thickness', ('Walls',)),
    ('extent', 'Overall parallel-wall outer extents', ('Walls',)),
    ('clear', 'Clear face-to-face (exactly two parallel walls)', ('Walls',)),
    ('grid', 'Parallel grid spacing chain', ('Grids',)),
    ('column_size', 'Column reference-plane width / depth', ('Structural Columns',)),
)
PROFILE_RULES = (
    ('Architectural - General arrangement', ('overall', 'openings', 'extent'), ('Walls', 'Doors', 'Windows')),
    ('Architectural - Exterior / overall', ('extent', 'overall', 'openings'), ('Walls', 'Doors', 'Windows')),
    ('Architectural - Interior / working', ('overall', 'openings', 'thickness'), ('Walls', 'Doors', 'Windows')),
    ('Architectural - Opening plan', ('opening_width', 'openings'), ('Doors', 'Windows')),
    ('Wall thickness', ('thickness',), ('Walls',)),
    ('Clear width - select two walls', ('clear',), ('Walls',)),
    ('Structural - grids and columns', ('grid', 'column_size'), ('Grids', 'Structural Columns')),
    ('Custom', (), ()),
)
RULE_LABEL = dict((key, label) for key, label, _ in RULES)
EPS = 1e-6
PARALLEL = 0.999999
MAX_PROPOSALS = 2000


def category(element):
    try:
        cid = H.id_value(element.Category.Id)
        return next((name for name in CATEGORIES if H.CATEGORY_IDS[name] == cid), None)
    except Exception:
        return None


def valid_number(value):
    n = float(value)
    if math.isnan(n) or math.isinf(n) or n <= 0 or n > 100000:
        raise ValueError('Enter a finite positive value no greater than 100,000 mm.')
    return n


def validate_settings(settings, scale):
    result = dict(settings)
    if not result.get('sources'):
        raise ValueError('Select at least one model source.')
    cats = set(result.get('categories', [])) & set(SUPPORTED)
    rules = set(result.get('rules', [])) & set(RULE_LABEL)
    rules = set(key for key, _, required in RULES if key in rules and cats.intersection(required))
    if not cats or not rules:
        raise ValueError('Choose categories and at least one compatible dimension rule.')
    if result.get('scope') not in ('view', 'picked', 'area'):
        raise ValueError('Invalid scope.')
    if 'clear' in rules and result['scope'] == 'view':
        raise ValueError('Clear face-to-face requires Pick elements or Pick area and exactly two walls.')
    result['categories'] = sorted(cats)
    result['rules'] = sorted(rules)
    result['offset'] = valid_number(result['offset'])
    result['spacing'] = valid_number(result['spacing'])
    factor = float(scale) if result.get('paper') else 1.0
    result['offset_ft'] = H.mm_to_ft(result['offset'] * factor)
    result['spacing_ft'] = H.mm_to_ft(result['spacing'] * factor)
    return result


def top_level_link_type(link_type):
    """Only root RevitLinkTypes in the host document are selectable."""
    if link_type is None:
        return False
    try:
        return not bool(link_type.IsNestedLink)
    except Exception:
        try:
            # GetParentId returns InvalidElementId for a top-level link.
            parent = link_type.GetParentId()
            return parent is not None and (int(parent.Value) if hasattr(parent, 'Value') else int(parent.IntegerValue)) == -1
        except Exception:
            return False


def link_type_name(link_type):
    # Revit's type name is the Project Browser file label, unlike an instance
    # Name (which can include placement/workset information).
    try:
        name = link_type.Name
        if name:
            return name
    except Exception:
        pass
    try:
        return DB.Element.Name.GetValue(link_type)
    except Exception:
        return 'Revit link type {}'.format(H.id_value(link_type.Id))


def scan_sources(doc, view):
    """Collect visible DIRECT link instances; root type controls UI grouping.
    Keep each instance/transform separately for correct dimensions.
    """
    host = H.get_view_elements(doc, view)
    result = [{'key': 'host', 'label': 'Host model', 'doc': doc, 'link': None, 'transform': None,
               'elements': host, 'state': 'auto', 'note': '', 'group': 'host', 'group_name': 'Host model'}]
    root_types = {}
    try:
        for typ in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkType).WhereElementIsElementType().ToElements():
            if top_level_link_type(typ):
                root_types[H.id_value(typ.Id)] = typ
    except Exception:
        # Still identify types individually from visible direct instances.
        pass
    seen_types = set()
    seen_instances = set()
    for link in H.visible_link_instances(doc, view):
        try:
            if not link.Document.Equals(doc):
                continue
            typ = doc.GetElement(link.GetTypeId())
            if not top_level_link_type(typ):
                continue
            tid = H.id_value(typ.Id)
            iid = H.id_value(link.Id)
            if tid < 0 or iid < 0 or iid in seen_instances:
                continue
            seen_instances.add(iid)
            seen_types.add(tid)
            name = link_type_name(typ)
        except Exception:
            # Unknown link ancestry must not become a selectable source.
            continue
        row = {'key': str(iid), 'label': 'Link: {} [I{}]'.format(name, iid),
               'group': 'type:{}'.format(tid), 'group_name': name, 'doc': None,
               'link': link, 'transform': None, 'elements': [], 'state': 'blocked', 'note': ''}
        result.append(row)
        try:
            if hasattr(link, 'IsHidden') and link.IsHidden(view):
                row['note'] = 'Hidden in this view.'
                continue
            row['doc'] = link.GetLinkDocument()
            if row['doc'] is None:
                row['note'] = 'Unloaded or unavailable.'
                continue
            row['transform'] = link.GetTotalTransform()
            if abs(abs(row['transform'].BasisZ.Z) - 1.0) > EPS:
                row['note'] = 'Tilted link is outside the supported plan scope.'
                continue
            row['state'] = 'manual'
            if int(doc.Application.VersionNumber) < 2024:
                row['note'] = 'Revit 2023: pick linked elements explicitly.'
                continue
            try:
                row['elements'] = [el for el in H.linked_elements_in_view(doc, view, link)
                                   if el.Document.Equals(row['doc']) and
                                   not isinstance(el, DB.RevitLinkInstance) and
                                   H.intersects_view_crop(el, view, row['transform'])]
                row['state'] = 'auto'
                if not any(category(el) in SUPPORTED for el in row['elements']):
                    row['state'] = 'manual'
                    row['note'] = 'No supported elements returned by the view collector; explicit linked picks available.'
            except Exception as ex:
                row['note'] = 'Automatic scan unavailable; pick linked elements: {}'.format(ex)
        except Exception as ex:
            row['state'] = 'blocked'
            row['note'] = str(ex)
    # The browser lists loaded and unloaded root types. Show types without a
    # visible placement as disabled, never as geometry-bearing host rows.
    for tid, typ in sorted(root_types.items()):
        if tid not in seen_types:
            name = link_type_name(typ)
            result.append({'key': 'unavailable:{}'.format(tid), 'label': name,
                           'group': 'type:{}'.format(tid), 'group_name': name,
                           'doc': None, 'link': None, 'transform': None, 'elements': [],
                           'state': 'blocked', 'note': 'No visible placement in this view or link unloaded.'})
    return result


def source_groups(rows):
    """One checkbox per top-level link type. Expand into instance keys internally."""
    grouped = {}
    for row in rows:
        key = row['group']
        if key not in grouped:
            grouped[key] = {'key': key, 'name': row['group_name'], 'rows': []}
        grouped[key]['rows'].append(row)
    result = sorted(grouped.values(), key=lambda g: (g['key'] != 'host', g['name'].lower(), g['key']))
    names = {}
    for group in result:
        names[group['name'].lower()] = names.get(group['name'].lower(), 0) + 1
    for group in result:
        eligible = [r for r in group['rows'] if r['state'] != 'blocked']
        group['keys'] = [r['key'] for r in eligible]
        group['enabled'] = bool(eligible)
        group['default'] = any(r['state'] == 'auto' for r in eligible)
        group['label'] = group['name']
        if names[group['name'].lower()] > 1:
            group['label'] += ' ({})'.format(group['key'])
        if group['key'] != 'host':
            count = sum(1 for r in eligible if r['link'] is not None)
            if count:
                group['label'] += ' ({} placement{})'.format(count, '' if count == 1 else 's')
            if any(r['state'] == 'manual' for r in eligible):
                group['label'] += ' - explicit element picks needed'
            if not eligible:
                details = sorted(set(r['note'] for r in group['rows'] if r['note']))
                group['label'] += ' - ' + '; '.join(details)
            elif len(eligible) < len(group['rows']):
                group['label'] += ' - unavailable placements skipped'
    return result


def box_corners(element, transform):
    """Original element bbox transformed into host coordinates; never create geometry."""
    box = element.get_BoundingBox(None)
    if box is None:
        return []
    return [H.source_point(box.Transform.OfPoint(XYZ(x,y,z)), transform)
            for x in (box.Min.X, box.Max.X) for y in (box.Min.Y, box.Max.Y)
            for z in (box.Min.Z, box.Max.Z)]


def in_picked_area(element, transform, view, area):
    try:
        right, up = view.RightDirection, view.UpDirection
        a, b = area
        corners = box_corners(element, transform)
        if not corners:
            return False
        for direction in (right, up):
            lo, hi = sorted((a.DotProduct(direction), b.DotProduct(direction)))
            vals = [point.DotProduct(direction) for point in corners]
            # Enclosing scope deliberately rejects partially intersecting elements.
            if min(vals) < lo-EPS or max(vals) > hi+EPS:
                return False
        return True
    except Exception:
        return False


def scope_sources(rows, selected, scope, host_ids=None, linked_picks=None, area=None, view=None):
    """Apply explicit selections from the host UI, by link instance not RVT title."""
    result = []
    for original in rows:
        if original['key'] not in selected or original['state'] == 'blocked':
            continue
        row = dict(original)
        if row['state'] == 'manual' or (scope == 'picked' and row['link'] is not None):
            elements = list((linked_picks or {}).get(H.id_value(row['link'].Id), []))
            # Native visible-element picks are authoritative even if the automatic
            # view collector omitted an element. Validate document and ID again.
            elements = [el for el in elements if el.Document.Equals(row['doc']) and
                        row['doc'].GetElement(el.Id) is not None]
        elif scope == 'picked':
            elements = [el for el in row['elements'] if H.id_value(el.Id) in (host_ids or set())]
        else:
            elements = list(row['elements'])
        if scope == 'area':
            if area is None:
                raise ValueError('No area was picked.')
            elements = [el for el in elements if in_picked_area(el, row['transform'], view, area)]
        row['elements'] = elements
        result.append(row)
    return result


def point(x, y, z):
    return XYZ(float(x), float(y), float(z))


def add(p, v, d):
    return point(p.X+v.X*d, p.Y+v.Y*d, p.Z+v.Z*d)


def unit(a, b):
    d = point(b.X-a.X, b.Y-a.Y, 0)
    if d.GetLength() < EPS:
        raise ValueError('Zero length or non-planar axis.')
    return d.Normalize()


def perpendicular(v):
    return point(-v.Y, v.X, 0)


def canonical(v):
    return v if v.X > EPS or (abs(v.X)<=EPS and v.Y>=0) else point(-v.X,-v.Y,0)


def projected(p, elevation):
    return point(p.X,p.Y,elevation)


def axis_point(t, u, n, d, z):
    return point(t.X*u+n.X*d,t.Y*u+n.Y*d,z)


def proposal(doc, refs, a, b, label, owner, movable=False, shift=None):
    key = H.reference_key(doc, refs)
    if key is None or len(refs) != len(key) or (b-a).GetLength() < EPS:
        raise ValueError('Repeated, unresolved or zero-length dimension references.')
    return {'refs': refs, 'line': Line.CreateBound(a,b), 'rule': label,
            'owner': owner, 'key': key, 'movable': movable, 'shift': shift}


def wall_record(host, view, row, wall, elevation):
    if not H.is_straight_wall(wall):
        raise ValueError('Curved or unsupported wall.')
    curve = wall.Location.Curve
    a,b = [H.source_point(curve.GetEndPoint(i),row['transform']) for i in (0,1)]
    if abs(a.Z-b.Z)>EPS:
        raise ValueError('Sloped wall axis is not supported.')
    a,b = projected(a,elevation),projected(b,elevation)
    t = unit(a,b); n=perpendicular(t)
    ends,sides=H.wall_planar_refs(wall,view if row['link'] is None else None)
    # A mirrored XY link reverses the side projection; derive transformed plane
    # positions from the source offset points rather than assuming handedness.
    local_a,local_b=[curve.GetEndPoint(i) for i in (0,1)]
    local_t=unit(local_a,local_b); local_n=perpendicular(local_t)
    def converted(items,axis,host_axis):
        out=[]
        for distance,ref in items:
            source=add(local_a,axis,distance)
            host_pt=H.source_point(source,row['transform'])
            out.append((host_pt.DotProduct(host_axis),H.to_host_reference(host,ref,row['link'])))
        return sorted(out,key=lambda v:v[0])
    # conversion failure for one rule must not block independent usable faces
    notes=[]
    try:
        end_refs=converted(ends,local_t,t)
    except Exception as ex:
        end_refs=[]; notes.append('End references: {}'.format(ex))
    try:
        side_refs=converted(sides,local_n,n)
    except Exception as ex:
        side_refs=[]; notes.append('Side references: {}'.format(ex))
    return {'wall':wall,'row':row,'a':a,'b':b,'t':t,'n':n,'ends':end_refs,
            'sides':side_refs,'notes':notes,'owner':H.source_owner_label(row['link'],wall)}


def two_distinct(items):
    return len(items)>=2 and abs(items[-1][0]-items[0][0])>EPS


def wall_proposals(doc, rec, settings, visible_ids, elevation, notes):
    t,n,a,b=rec['t'],rec['n'],rec['a'],rec['b']
    ends,sides=rec['ends'],rec['sides']
    row,wall=rec['row'],rec['wall']
    rules,cats=set(settings['rules']),set(settings['categories'])
    base,space=settings['offset_ft'],settings['spacing_ft']
    side = -1 if settings.get('reverse') else 1
    owner=rec['owner']
    result=[]
    mid_u=(a.DotProduct(t)+b.DotProduct(t))/2.0
    center_d=a.DotProduct(n)
    def chain(refs, u1, u2, offset, label):
        return proposal(doc,refs,axis_point(t,u1,n,center_d+side*offset,elevation),
                        axis_point(t,u2,n,center_d+side*offset,elevation),label,owner,True,point(n.X*side,n.Y*side,0))
    if 'overall' in rules and 'Walls' in cats:
        if two_distinct(ends):
            result.append(chain([ends[0][1],ends[-1][1]],ends[0][0],ends[-1][0],
                                base+space if 'openings' in rules else base,RULE_LABEL['overall']))
        else: notes.append(owner+': no distinct end faces.')
    if 'thickness' in rules and 'Walls' in cats:
        if two_distinct(sides):
            result.append(proposal(doc,[sides[0][1],sides[-1][1]],
                axis_point(t,mid_u,n,sides[0][0]-base,elevation),
                axis_point(t,mid_u,n,sides[-1][0]+base,elevation),RULE_LABEL['thickness'],owner))
        else: notes.append(owner+': no distinct side faces.')
    if rules.intersection(('openings','opening_width')) and cats.intersection(('Doors','Windows')):
        inserts=[]
        try: insert_ids=wall.FindInserts(True,False,True,True)
        except Exception as ex:
            insert_ids=[];notes.append(owner+': hosted opening lookup failed: '+str(ex))
        for eid in insert_ids:
            if H.id_value(eid) not in visible_ids:
                continue
            opening=row['doc'].GetElement(eid)
            if category(opening) not in cats or category(opening) not in ('Doors','Windows'):
                continue
            try:
                # Only compatible family references. The family location is
                # for line placement, not a manufactured measurement witness.
                pair=H.named_opening_refs(opening)
                if pair is None:
                    raise ValueError('No unique complete Left/Right pair.')
                converted=[H.to_host_reference(doc,ref,row['link']) for ref in pair]
                u=H.source_point(opening.Location.Point,row['transform']).DotProduct(t)
                inserts.append((u,converted))
                if 'opening_width' in rules:
                    result.append(chain(converted,u-base,u+base,max(space,base-space),RULE_LABEL['opening_width']))
            except Exception as ex:
                notes.append('{} opening {}: {}'.format(owner,H.id_value(eid),ex))
        if 'openings' in rules:
            if two_distinct(ends) and inserts:
                refs=[ends[0][1]]
                for _,pair in sorted(inserts,key=lambda x:x[0]):
                    refs.extend(pair)
                refs.append(ends[-1][1])
                try:
                    result.append(chain(refs,ends[0][0],ends[-1][0],base,RULE_LABEL['openings']))
                except Exception as ex:
                    notes.append(owner+': '+str(ex))
            elif inserts:
                notes.append(owner+': wall-gap chain requires two usable wall end faces.')
    return result


def axes_groups(records):
    groups=[]
    for rec in records:
        t=canonical(rec['t'])
        matched=None
        for group in groups:
            if abs(t.DotProduct(group[0]))>=PARALLEL:
                matched=group
                break
        if matched is None:
            matched=(t,[]); groups.append(matched)
        matched[1].append(rec)
    return groups


def oriented_faces(rec, group_normal):
    sign=1 if rec['n'].DotProduct(group_normal)>0 else -1
    return sorted([(d*sign,ref) for d,ref in rec['sides']],key=lambda r:r[0])


def wall_extent(doc, records, settings, elevation):
    result=[]
    for t,group in axes_groups(records):
        n=perpendicular(t)
        group=[rec for rec in group if two_distinct(rec['sides'])]
        if len(group)<2: continue
        faces=[face for rec in group for face in oriented_faces(rec,n)]
        faces.sort(key=lambda f:f[0])
        if not two_distinct(faces): continue
        direction=-1 if settings.get('reverse') else 1
        coords=[p.DotProduct(t) for rec in group for p in (rec['a'],rec['b'])]
        u=(min(coords)-settings['offset_ft'] if direction<0 else max(coords)+settings['offset_ft'])
        result.append(proposal(doc,[faces[0][1],faces[-1][1]],
            axis_point(t,u,n,faces[0][0],elevation),axis_point(t,u,n,faces[-1][0],elevation),
            RULE_LABEL['extent'],'Selected parallel wall set',True,point(t.X*direction,t.Y*direction,0)))
    return result


def wall_clear(doc, records, settings, elevation):
    if len(records)!=2:
        raise ValueError('Clear face-to-face requires exactly two usable straight walls.')
    first,second=records
    t=canonical(first['t']); n=perpendicular(t)
    if abs(t.DotProduct(second['t']))<PARALLEL:
        raise ValueError('The two walls must be parallel.')
    faces=[oriented_faces(rec,n) for rec in records]
    if not all(two_distinct(f) for f in faces):
        raise ValueError('One or both walls have no distinct side references.')
    faces.sort(key=lambda f:f[0][0])
    near,far=faces[0][-1],faces[1][0]
    if far[0]-near[0]<=EPS:
        raise ValueError('Wall faces overlap or touch; no positive clear width.')
    intervals=[sorted([rec['a'].DotProduct(t),rec['b'].DotProduct(t)]) for rec in records]
    lo=max(iv[0] for iv in intervals); hi=min(iv[1] for iv in intervals)
    if hi-lo<=EPS:
        raise ValueError('Walls have no longitudinal overlap.')
    u=(lo+hi)/2.0
    return proposal(doc,[near[1],far[1]],axis_point(t,u,n,near[0],elevation),
        axis_point(t,u,n,far[0],elevation),RULE_LABEL['clear'],'{} + {}'.format(first['owner'],second['owner']))


def grid_records(doc, sources, elevation, notes):
    result=[]
    for row in sources:
        for el in row['elements']:
            if category(el)!='Grids': continue
            owner='{} / grid {}'.format(row['label'],H.id_value(el.Id))
            try:
                curve=el.Curve
                if curve.GetType().Name!='Line':
                    raise ValueError('Curved grid skipped.')
                a,b=[projected(H.source_point(curve.GetEndPoint(i),row['transform']),elevation) for i in (0,1)]
                ref=H.to_host_reference(doc,DB.Reference(el),row['link'])
                result.append({'t':unit(a,b),'a':a,'b':b,'ref':ref,'owner':owner})
            except Exception as ex:
                notes.append(owner+': '+str(ex))
    return result


def grid_proposals(doc, records, settings, elevation):
    result=[]
    for t,group in axes_groups(records):
        n=perpendicular(t)
        ordered=sorted([(rec['a'].DotProduct(n),rec['ref']) for rec in group],key=lambda p:(p[0],H.reference_token(doc,p[1])))
        # Coincident grids from different sources have no valid nonzero spacing.
        unique=[]
        for d,ref in ordered:
            if not unique or d-unique[-1][0]>EPS:
                unique.append((d,ref))
        if len(unique)<2: continue
        us=[p.DotProduct(t) for rec in group for p in (rec['a'],rec['b'])]
        u=min(us)-settings['offset_ft'] if settings.get('reverse') else max(us)+settings['offset_ft']
        result.append(proposal(doc,[ref for _,ref in unique],
            axis_point(t,u,n,unique[0][0],elevation),axis_point(t,u,n,unique[-1][0],elevation),
            RULE_LABEL['grid'],'Parallel grids - selected sources',True,point(t.X*(-1 if settings.get('reverse') else 1),t.Y*(-1 if settings.get('reverse') else 1),0)))
    return result


def column_proposals(doc,row,el,settings,elevation):
    # Only families exposing typed planes and vertical, orthogonal instance axes.
    transform=el.GetTransform()
    if abs(abs(transform.BasisZ.Z)-1)>EPS:
        raise ValueError('Slanted column is outside scope.')
    loc=projected(H.source_point(el.Location.Point,row['transform']),elevation)
    axes=[transform.BasisX,transform.BasisY]
    if row['transform'] is not None:
        axes=[row['transform'].OfVector(v) for v in axes]
    axes=[unit(point(0,0,0),v) for v in axes]
    if abs(axes[0].DotProduct(axes[1]))>EPS:
        raise ValueError('Nonorthogonal column axes.')
    pairs=[('Left','Right'),('Front','Back')]
    try:
        box=box_corners(el,row['transform'])
    except Exception:
        box=[]
    if not box: raise ValueError('No column bounds for dimension placement.')
    result=[]
    for i,(left,right) in enumerate(pairs):
        refs=[]
        for name in (left,right):
            matches=list(el.GetReferences(getattr(DB.FamilyInstanceReferenceType,name)) or [])
            if len(matches)!=1: break
            refs.append(H.to_host_reference(doc,matches[0],row['link']))
        if len(refs)!=2: continue
        t,n=axes[i],perpendicular(axes[i])
        ts=[p.DotProduct(t) for p in box]; ns=[p.DotProduct(n) for p in box]
        d=min(ns)-settings['offset_ft'] if settings.get('reverse') else max(ns)+settings['offset_ft']
        result.append(proposal(doc,refs,axis_point(t,min(ts),n,d,elevation),
            axis_point(t,max(ts),n,d,elevation),RULE_LABEL['column_size'],
            '{} / column {}'.format(row['label'],H.id_value(el.Id)),True,point(n.X*(-1 if settings.get('reverse') else 1),n.Y*(-1 if settings.get('reverse') else 1),0)))
    if not result: raise ValueError('No unique typed Left/Right or Front/Back reference pair.')
    return result


def arrange_parallel(items, spacing):
    """Avoid overlapping planned parallel line segments (not text or other annotations).
    Never move in-place clear gaps/thickness. Bounded shifts; any unresolved
    collision remains visible and is returned as a review note.
    """
    accepted=[]; unresolved=0
    def interval(line,axis):
        return sorted([line.GetEndPoint(i).DotProduct(axis) for i in (0,1)])
    for item in items:
        line=item['line']; a,b=[line.GetEndPoint(i) for i in (0,1)]
        t=canonical(unit(a,b)); n=perpendicular(t)
        # Respect the chosen placement side: direction can be attached by planner.
        shift=item.get('shift')
        if shift is None: shift=n
        for attempt in range(21):
            ia=interval(line,t); d=line.GetEndPoint(0).DotProduct(n)
            overlaps=False
            for other in accepted:
                if abs(unit(other.GetEndPoint(0),other.GetEndPoint(1)).DotProduct(t))<PARALLEL: continue
                ib=interval(other,t); od=other.GetEndPoint(0).DotProduct(n)
                if abs(d-od)<spacing-EPS and min(ia[1],ib[1])-max(ia[0],ib[0])>EPS:
                    overlaps=True;break
            if not overlaps: break
            if not item['movable'] or attempt==20:
                unresolved+=1;break
            line=Line.CreateBound(add(a,shift,spacing*(attempt+1)),add(b,shift,spacing*(attempt+1)))
        item['line']=line; accepted.append(line)
    return unresolved


def build_proposals(doc,view,sources,settings):
    notes=[]; items=[]; walls=[]; selected_wall_count=0
    level=view.GenLevel
    if level is None: raise ValueError('Active plan has no associated host level.')
    z=level.ProjectElevation
    cats,rules=set(settings['categories']),set(settings['rules'])
    for row in sources:
        ids=set(H.id_value(el.Id) for el in row['elements'])
        for el in row['elements']:
            cat=category(el)
            if cat=='Walls' and (('Walls' in cats and rules.intersection(('overall','thickness','extent','clear'))) or
                                  (cats.intersection(('Doors','Windows')) and rules.intersection(('openings','opening_width')))):
                selected_wall_count+=1
                owner=H.source_owner_label(row['link'],el)
                try:
                    rec=wall_record(doc,view,row,el,z)
                    walls.append(rec)
                    notes.extend('{}: {}'.format(owner,n) for n in rec['notes'])
                    items.extend(wall_proposals(doc,rec,settings,ids,z,notes))
                except Exception as ex: notes.append(owner+': '+str(ex))
            elif cat=='Structural Columns' and cat in cats and 'column_size' in rules:
                try: items.extend(column_proposals(doc,row,el,settings,z))
                except Exception as ex: notes.append('{} / column {}: {}'.format(row['label'],H.id_value(el.Id),ex))
            if len(items)>MAX_PROPOSALS: raise ValueError('Too many proposals. Select a smaller scope (limit 2,000).')
    if 'extent' in rules:
        try:
            ext=wall_extent(doc,walls,settings,z)
            if not ext: notes.append('Outer extents require at least two parallel walls with usable side faces.')
            items.extend(ext)
        except Exception as ex: notes.append('Outer extents: '+str(ex))
    if 'clear' in rules:
        try:
            if selected_wall_count!=2: raise ValueError('Select exactly two walls, including any skipped walls.')
            items.append(wall_clear(doc,walls,settings,z))
        except Exception as ex: notes.append('Clear width: '+str(ex))
    if 'grid' in rules:
        try:
            grids=grid_proposals(doc,grid_records(doc,sources,z,notes),settings,z)
            if not grids: notes.append('Grid chains require two distinct straight parallel grids.')
            items.extend(grids)
        except Exception as ex: notes.append('Grid chains: '+str(ex))
    if len(items)>MAX_PROPOSALS: raise ValueError('Too many proposals. Select a smaller scope (limit 2,000).')
    # De-duplicate before arrangement; duplicate candidates should not shift other lines.
    unique=[]; seen=set(); duplicates=0
    for item in items:
        if item['key'] in seen: duplicates+=1;continue
        seen.add(item['key'])
        item['reverse']=settings.get('reverse',False)
        unique.append(item)
    if settings.get('avoid',True):
        unresolved=arrange_parallel(unique,settings['spacing_ft'])
        if unresolved: notes.append('{} planned line overlaps remain; review manually.'.format(unresolved))
    if duplicates: notes.append('{} equivalent proposals removed.'.format(duplicates))
    return unique,notes


def audit_dimensions(doc,view):
    """Read-only active-view audit. Does not delete, repair or change dimensions."""
    entries=[]; seen={}; duplicate=0; unresolved=0; checked=0
    for el in H.get_view_elements(doc,view):
        if not H.is_dimension(el): continue
        try:
            typ=doc.GetElement(el.GetTypeId())
            if typ is None or 'linear' not in str(typ.StyleType).lower(): continue
            checked+=1
            if hasattr(el,'AreReferencesAvailable') and not el.AreReferencesAvailable:
                raise ValueError('References not available.')
            key=H.reference_key(doc,list(el.References))
            if not key: raise ValueError('No reliable reference signature.')
            k=(H.id_value(el.GetTypeId()),key)
            if k in seen:
                duplicate+=1
                entries.append('Dimension {} duplicates {}'.format(H.id_value(el.Id),seen[k]))
            else: seen[k]=H.id_value(el.Id)
        except Exception as ex:
            unresolved+=1; entries.append('Dimension {}: {}'.format(H.id_value(el.Id),ex))
    return 'Linear dimensions checked: {}\nDuplicate signatures (same type): {}\nUnresolved: {}\n\n{}'.format(
        checked,duplicate,unresolved,'\n'.join(entries[:100]))


def commit_proposals(doc,view,items,dim_type):
    if not items: return 0,0,[]
    created,failed,errors=0,0,[]
    tx=DB.Transaction(doc,'Lora Auto Dim Studio')
    try:
        if tx.Start()!=DB.TransactionStatus.Started: raise RuntimeError('Could not start transaction.')
        for item in items:
            attempts=[item['refs']]
            alternate=H.alternate_link_refs(doc,item['refs'])
            if alternate is not None: attempts.append(alternate)
            success=False; reason=''
            for attempt,refs in enumerate(attempts):
                sub=DB.SubTransaction(doc); rejected=False
                try:
                    if sub.Start()!=DB.TransactionStatus.Started: raise RuntimeError('Could not start proposal.')
                    dim=H.make_dimension(doc,view,refs,item['line'],dim_type)
                    if dim is None:
                        rejected=True
                        raise RuntimeError(getattr(H.make_dimension,'last_error',None) or 'Revit returned no dimension.')
                    if sub.Commit()!=DB.TransactionStatus.Committed: raise RuntimeError('Proposal not committed.')
                    success=True;created+=1
                    break
                except Exception as ex:
                    reason=reason+('; alternate: ' if reason else '')+str(ex)
                    rolled=False
                    if sub.GetStatus()==DB.TransactionStatus.Started:
                        rolled=sub.RollBack()==DB.TransactionStatus.RolledBack
                    # No retry after a failed commit or when rollback cannot be confirmed.
                    if not rejected or not rolled: break
            if not success:
                failed+=1
                if len(errors)<30: errors.append('{} | {}: {}'.format(item['owner'],item['rule'],reason))
        if tx.Commit()!=DB.TransactionStatus.Committed: raise RuntimeError('Revit did not commit the transaction.')
    except Exception:
        if tx.GetStatus()==DB.TransactionStatus.Started: tx.RollBack()
        raise
    return created,failed,errors
