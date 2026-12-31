# -*- coding: utf-8 -*-
"""Conservative, read-only plan and atomic move of existing plan-view dimensions."""
import math
import Autodesk.Revit.DB as DB
import LoraAutoDim as H
import LoraAutoDimStudio as E

TOL = 1e-5
MAX_DIMENSIONS = 1500
MAX_LANES = 12


def point_copy(p):
    return DB.XYZ(p.X,p.Y,p.Z)


def snapshot(doc,view,dim):
    """Get actual measured segment spans, not the unbounded Dimension.Curve."""
    if not H.is_dimension(dim) or H.id_value(dim.OwnerViewId)!=H.id_value(view.Id):
        raise ValueError('Not an active-view dimension.')
    typ=doc.GetElement(dim.GetTypeId())
    if typ is None or str(typ.StyleType).lower() not in ('linear','linearfixed'):
        raise ValueError('Not a linear dimension.')
    curve=dim.Curve
    if curve is None or curve.GetType().Name!='Line':
        raise ValueError('No straight dimension axis.')
    direction=curve.Direction
    if abs(direction.Z)>TOL:raise ValueError('Non-planar dimension.')
    t=E.canonical(E.unit(DB.XYZ(0,0,0),direction))
    segments=list(dim.Segments) if dim.NumberOfSegments>1 else [dim]
    if not segments:raise ValueError('No measurable segments.')
    values=[];origins=[];ends=[]
    for seg in segments:
        value=float(seg.Value)
        if math.isnan(value) or math.isinf(value) or value<=TOL:
            raise ValueError('Invalid or zero segment value.')
        origin=point_copy(seg.Origin)
        values.append(value);origins.append(origin)
        ends.extend([E.add(origin,t,-value/2.0),E.add(origin,t,value/2.0)])
    # Require all segments to sit on one line.
    n=E.perpendicular(t)
    if max(p.DotProduct(n) for p in origins)-min(p.DotProduct(n) for p in origins)>TOL:
        raise ValueError('Non-collinear segments.')
    ends.sort(key=lambda p:p.DotProduct(t))
    reasons=[]
    try:
        if dim.Pinned:reasons.append('pinned')
        if H.id_value(dim.GroupId)!=-1:reasons.append('grouped')
        if any(seg.IsLocked for seg in segments):reasons.append('locked')
        if dim.NumberOfSegments>1 and dim.AreSegmentsEqual:reasons.append('equal constraint')
        if hasattr(dim,'AreReferencesAvailable') and not dim.AreReferencesAvailable:reasons.append('unavailable references')
        # Never move a segment whose text has explicit annotation overrides.
        if any(any(getattr(seg,prop,None) for prop in ('ValueOverride','Above','Below','Prefix','Suffix')) for seg in segments):
            reasons.append('custom text')
    except Exception:
        reasons.append('constraint state unavailable')
    try:
        refs=tuple(H.reference_token(doc,r) for r in dim.References)
        if len(refs)<2 or len(set(refs))!=len(refs):raise ValueError('Invalid refs')
    except Exception:
        refs=()
        reasons.append('unresolved references')
    return {'id':H.id_value(dim.Id),'eid':dim.Id,'type':H.id_value(dim.GetTypeId()),
            'a':ends[0],'b':ends[-1],'t':t,'origins':origins,'values':tuple(values),
            'refs':refs,'fixed':bool(reasons),'reason':', '.join(reasons)}


def scan(doc,view):
    records=[];notes=[]
    for el in H.get_view_elements(doc,view):
        if not H.is_dimension(el):continue
        try:
            rec=snapshot(doc,view,el);records.append(rec)
            if rec['fixed']:notes.append('Dimension {} kept: {}'.format(rec['id'],rec['reason']))
        except Exception as ex:
            notes.append('Dimension {} skipped: {}'.format(H.id_value(el.Id),ex))
    if len(records)>MAX_DIMENSIONS:raise ValueError('Too many dimensions for tidy-up (limit 1,500).')
    return records,notes


def overlaps(a,b,c,d,spacing):
    t=E.unit(a,b); n=E.perpendicular(t)
    if abs(E.unit(c,d).DotProduct(t))<E.PARALLEL:return False
    if abs((c-a).DotProduct(n))>=spacing-TOL:return False
    first=sorted([a.DotProduct(t),b.DotProduct(t)])
    second=sorted([c.DotProduct(t),d.DotProduct(t)])
    return min(first[1],second[1])-max(first[0],second[0])>TOL


def plan(records,view,spacing_mm,selected_ids=None,reverse=False):
    """Separate overlapping parallel spans, keeping non-selected/fixed obstacles.
    A proposed target also avoids all other original spans, so it is conservative.
    """
    raw=float(spacing_mm)
    if math.isnan(raw) or math.isinf(raw) or raw<1 or raw>30:
        raise ValueError('Enter paper spacing between 1 and 30 mm.')
    spacing=H.mm_to_ft(raw*float(view.Scale))
    if spacing<=TOL:raise ValueError('Invalid view scale.')
    chosen=[r for r in records if not r['fixed'] and (selected_ids is None or r['id'] in selected_ids)]
    chosen_ids=set(r['id'] for r in chosen)
    occupied=[(r['a'],r['b']) for r in records if r['id'] not in chosen_ids]
    moves=[];unresolved=[]
    # Shorter dimensions remain closest to the original lane.
    for r in sorted(chosen,key=lambda item:((item['b']-item['a']).GetLength(),item['id'])):
        a,b=r['a'],r['b']
        if not any(overlaps(a,b,c,d,spacing) for c,d in occupied):
            occupied.append((a,b));continue
        n=E.perpendicular(r['t'])
        up,right=n.DotProduct(view.UpDirection),n.DotProduct(view.RightDirection)
        component=up if abs(up)>=abs(right) else right
        if (component<0) != bool(reverse):n=E.point(-n.X,-n.Y,0)
        obstacles=occupied+[(o['a'],o['b']) for o in records if o['id']!=r['id']]
        found=False
        for i in range(1,MAX_LANES+1):
            delta=E.point(n.X*spacing*i,n.Y*spacing*i,0)
            aa,bb=E.add(a,delta,1),E.add(b,delta,1)
            if any(overlaps(aa,bb,c,d,spacing) for c,d in obstacles):continue
            moves.append({'record':r,'delta':delta,'a':aa,'b':bb})
            occupied.append((aa,bb));found=True;break
        if not found:
            occupied.append((a,b));unresolved.append(r['id'])
    return moves,unresolved


def same_snapshot(before,after,delta):
    if before['id']!=after['id'] or before['type']!=after['type'] or before['refs']!=after['refs']:
        return False
    if len(before['values'])!=len(after['values']) or len(before['origins'])!=len(after['origins']):return False
    if any(abs(a-b)>TOL for a,b in zip(before['values'],after['values'])):return False
    return all((E.add(p,delta,1)-q).GetLength()<=TOL for p,q in zip(before['origins'],after['origins']))


def apply(doc,view,records,moves):
    """One atomic transaction: no deletion/recreation; reject drift or changed refs."""
    if not moves:return 0
    if H.id_value(doc.ActiveView.Id)!=H.id_value(view.Id):raise ValueError('Active view changed.')
    zero=DB.XYZ(0,0,0)
    byid=dict((m['record']['id'],m) for m in moves)
    if len(byid)!=len(moves):raise ValueError('Duplicate tidy move.')
    current,notes=scan(doc,view)
    if set(r['id'] for r in current)!=set(r['id'] for r in records):
        raise ValueError('View dimensions changed after preview. Run tidy again.')
    for before in records:
        updated=snapshot(doc,view,doc.GetElement(before['eid']))
        if not same_snapshot(before,updated,zero) or before['fixed']!=updated['fixed']:
            raise ValueError('Dimension changed after preview: {}'.format(before['id']))
    tx=DB.Transaction(doc,'Lora Tidy Dimensions')
    try:
        if tx.Start()!=DB.TransactionStatus.Started:raise RuntimeError('Cannot start tidy transaction.')
        for m in moves:
            r=m['record']
            if r['fixed']:raise RuntimeError('Protected dimension.')
            DB.ElementTransformUtils.MoveElement(doc,r['eid'],m['delta'])
        doc.Regenerate()
        for r in records:
            updated=snapshot(doc,view,doc.GetElement(r['eid']))
            delta=byid[r['id']]['delta'] if r['id'] in byid else zero
            if not same_snapshot(r,updated,delta):
                raise RuntimeError('Revit moved or altered a dimension unexpectedly: {}'.format(r['id']))
        if tx.Commit()!=DB.TransactionStatus.Committed:raise RuntimeError('Tidy transaction did not commit.')
        return len(moves)
    except Exception:
        if tx.GetStatus()==DB.TransactionStatus.Started:tx.RollBack()
        raise
