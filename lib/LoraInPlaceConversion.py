# -*- coding: utf-8 -*-
"""Revit-side conversion. Never overwrite an existing family or delete on warnings."""
from __future__ import print_function
import os
from pyrevit import DB
from Autodesk.Revit.DB.Structure import StructuralType
from LoraCore import element_id_value, safe_text

EPS = 1e-8
DIST_TOL = 1.0 / 304.8  # 1 mm in internal feet
REL_VOL_TOL = 0.001  # 0.1%

def is_inplace(e):
    try:
        return isinstance(e, DB.FamilyInstance) and e.Symbol.Family.IsInPlace
    except Exception:
        return False

def param_value(p):
    if p is None or not p.HasValue:
        return ''
    try:
        if p.StorageType == DB.StorageType.String:
            return p.AsString() or ''
        return p.AsValueString() or safe_text(p.AsInteger() if p.StorageType == DB.StorageType.Integer else '')
    except Exception:
        return ''

def unique_parameter(e, name):
    try:
        matches = list(e.GetParameters(name))
        return matches[0] if len(matches) == 1 else None
    except Exception:
        return None

def get_level(doc, e):
    try:
        level = doc.GetElement(e.LevelId)
        if isinstance(level, DB.Level):
            return level
    except Exception:
        pass
    return None

def get_geometry(e):
    opts = DB.Options()
    opts.DetailLevel = DB.ViewDetailLevel.Fine
    opts.IncludeNonVisibleObjects = False
    opts.ComputeReferences = False
    solids, warnings = [], []
    def walk(geo):
        if geo is None:
            return
        for obj in geo:
            if isinstance(obj, DB.GeometryInstance):
                try:
                    # Instance geometry is already in the enclosing document coordinates.
                    walk(obj.GetInstanceGeometry())
                except Exception as exc:
                    warnings.append('Nested instance geometry unavailable: %s' % exc)
            elif isinstance(obj, DB.Solid):
                try:
                    if obj.Faces.Size and obj.Volume > EPS:
                        solids.append(obj)
                except Exception as exc:
                    warnings.append('Unreadable solid: %s' % exc)
            elif isinstance(obj, DB.Mesh):
                warnings.append('Mesh geometry cannot be converted as native solids.')
            elif isinstance(obj, DB.Curve) or isinstance(obj, DB.PolyLine):
                warnings.append('Curve/line geometry was not transferred.')
    walk(e.get_Geometry(opts))
    return solids, warnings

def bounds(solids):
    points = []
    for solid in solids:
        for edge in solid.Edges:
            points.extend(list(edge.Tessellate()))
    if not points:
        raise ValueError('No solid edge points for bounds.')
    lo = [min(getattr(p, c) for p in points) for c in ('X','Y','Z')]
    hi = [max(getattr(p, c) for p in points) for c in ('X','Y','Z')]
    return lo, hi, sum(s.Volume for s in solids)

def compare(source, result):
    if not source or not result:
        return False, 'Missing solid geometry for comparison.'
    a, b = bounds(source), bounds(result)
    delta = max(abs(x-y) for x,y in zip(a[0]+a[1], b[0]+b[1]))
    relative = abs(a[2]-b[2]) / max(abs(a[2]), EPS)
    ok = delta <= DIST_TOL and relative <= REL_VOL_TOL
    return ok, 'Bounds delta %.3f mm; volume delta %.4f%%' % (delta*304.8, relative*100)

def verify_shape_for_replacement(source, result):
    # Require one-to-one solid intersection volume matching. If the kernel
    # cannot establish overlap, never delete. Bounds alone are insufficient.
    if len(source)!=len(result):
        raise ValueError('Replacement requires the same number of solids.')
    remaining=list(result)
    for original in source:
        matches=[]
        for i,new in enumerate(remaining):
            try:
                if abs(original.Volume-new.Volume)>max(EPS,original.Volume*1e-6):
                    continue
                overlap=DB.BooleanOperationsUtils.ExecuteBooleanOperation(original,new,DB.BooleanOperationsType.Intersect)
                if (abs(original.Volume-overlap.Volume)<=max(EPS,original.Volume*1e-6)
                        and abs(new.Volume-overlap.Volume)<=max(EPS,new.Volume*1e-6)):
                    matches.append(i)
            except Exception:
                continue
        if not matches:
            raise ValueError('Solid overlap could not be verified; original retained.')
        remaining.pop(matches[0])

def material_names(doc, solid):
    names = set()
    unknown = False
    for face in solid.Faces:
        try:
            m = doc.GetElement(face.MaterialElementId)
            if isinstance(m, DB.Material):
                names.add(m.Name)
            else:
                unknown = True
        except Exception:
            unknown = True
    return names, unknown

def element_materials(doc, solids):
    names = set()
    for s in solids:
        names.update(material_names(doc, s)[0])
    return sorted(names)

def role_for(e):
    n = safe_text(e.Category.Name if e.Category else '').lower()
    if 'structural' in n or n in ('rebar', 'foundations'):
        return 'S'
    if any(x in n for x in ('electrical','lighting','cable tray','conduit')):
        return 'E'
    if any(x in n for x in ('mechanical','duct','pipe','plumbing')):
        return 'M'
    return 'A'

def context(doc, e, solids):
    pi = doc.ProjectInformation
    lv = get_level(doc,e)
    mat = element_materials(doc,solids)
    return {'Project': pi.Number or '', 'Project Number': pi.Number or '',
            'Project Name': pi.Name or '', 'Level': lv.Name if lv else '',
            'Role': role_for(e), 'Category': e.Category.Name if e.Category else '',
            'Original Family': e.Symbol.Family.Name,
            'Element ID': safe_text(element_id_value(e.Id)),
            'Material': mat[0] if len(mat)==1 else '',
            'Mark': param_value(e.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)),
            'Type Mark': param_value(e.Symbol.get_Parameter(DB.BuiltInParameter.ALL_MODEL_TYPE_MARK))}

def dependencies(e):
    return list(e.GetDependentElements(None))

def analyze(doc, e):
    solids, warnings = get_geometry(e)
    if not solids:
        raise ValueError('No supported positive-volume solid found.')
    b = bounds(solids)
    ctx = context(doc,e,solids)
    dep = dependencies(e)
    for name, test in [('pinned', lambda: e.Pinned),
                       ('hosted', lambda: e.Host is not None),
                       ('grouped', lambda: element_id_value(e.GroupId) != -1),
                       ('design option', lambda: e.DesignOption is not None),
                       ('assembly member', lambda: element_id_value(e.AssemblyInstanceId) != -1)]:
        try:
            if test():
                warnings.append('Original is %s; replacement blocked.' % name)
        except Exception:
            warnings.append('Could not check %s status; replacement blocked.' % name)
    if dep:
        warnings.append('%d logical dependencies; replacement blocked.' % len(dep))
    return {'element':e,'solids':solids,'warnings':warnings,'context':ctx,'bounds':b,'deps':dep}

def origin_for(info, method, custom=None):
    e = info['element']; lo,hi,_ = info['bounds']
    if method == 'Minimum corner':
        return DB.XYZ(*lo)
    if method == 'Geometry center':
        return DB.XYZ(*[(a+b)/2.0 for a,b in zip(lo,hi)])
    if method == 'Bottom center':
        return DB.XYZ((lo[0]+hi[0])/2.0,(lo[1]+hi[1])/2.0,lo[2])
    if method == 'Original location':
        loc=e.Location
        if isinstance(loc,DB.LocationPoint):
            return loc.Point
        raise ValueError('Original does not have a point location.')
    if method == 'Custom point':
        if custom is None:
            raise ValueError('Pick a custom insertion point first.')
        return custom
    raise ValueError('Unsupported origin method.')

def set_material(doc, fd, form, name):
    source = next((m for m in DB.FilteredElementCollector(doc).OfClass(DB.Material) if m.Name==name), None)
    if source is None:
        raise ValueError('Source material not found: %s' % name)
    target = next((m for m in DB.FilteredElementCollector(fd).OfClass(DB.Material) if m.Name==name), None)
    if target is None:
        target = fd.GetElement(DB.Material.Create(fd,name))
        target.Color = source.Color
        target.Transparency = source.Transparency
        target.Shininess = source.Shininess
        target.Smoothness = source.Smoothness
    p = form.get_Parameter(DB.BuiltInParameter.MATERIAL_ID_PARAM)
    if p is None or p.IsReadOnly or (p.AsElementId()!=target.Id and not p.Set(target.Id)):
        raise ValueError('Material could not be assigned: %s' % name)

def shared_definition(app, guid):
    try:
        sf = app.OpenSharedParameterFile()
        if sf:
            for group in sf.Groups:
                for definition in group.Definitions:
                    if definition.GUID == guid:
                        return definition
    except Exception:
        pass
    return None

def parameter_guid(p):
    try:
        return p.GUID if p.IsShared else None
    except Exception:
        return None

def matching_parameter(source, fm):
    guid = parameter_guid(source)
    candidates = []
    for fp in fm.Parameters:
        try:
            if guid is not None:
                if fp.IsShared and fp.GUID == guid:
                    candidates.append(fp)
            elif not fp.IsShared:
                sid = element_id_value(source.Id)
                if sid is not None and sid < 0:
                    if element_id_value(fp.Id) == sid:
                        candidates.append(fp)
                elif fp.Definition.Name == source.Definition.Name:
                    candidates.append(fp)
        except Exception:
            pass
    return candidates[0] if len(candidates)==1 else None

def assign_parameters(app, fm, e, names, warnings):
    if not names:
        return
    if fm.CurrentType is None:
        fm.NewType('Default')
    for name in names:
        try:
            p = unique_parameter(e,name)
            is_instance = p is not None
            if p is None:
                p = unique_parameter(e.Symbol,name)
            if p is None or not p.HasValue:
                raise ValueError('missing, ambiguous or empty in source')
            fp = matching_parameter(p,fm)
            if fp is None and parameter_guid(p) is not None:
                definition=shared_definition(app,p.GUID)
                if definition is None:
                    raise ValueError('shared GUID not in configured shared parameter file')
                fp = fm.AddParameter(definition, DB.GroupTypeId.Data, is_instance)
            if fp is None or fp.IsReadOnly or fp.IsInstance != is_instance:
                raise ValueError('missing/read-only or instance/type mismatch')
            if fp.StorageType != p.StorageType or fp.Definition.GetDataType() != p.Definition.GetDataType():
                raise ValueError('incompatible parameter storage/data type')
            if p.StorageType == DB.StorageType.String:
                fm.Set(fp,p.AsString() or '')
            elif p.StorageType == DB.StorageType.Double:
                fm.Set(fp,p.AsDouble())
            elif p.StorageType == DB.StorageType.Integer:
                fm.Set(fp,p.AsInteger())
            else:
                raise ValueError('document-specific ElementId values are not transferable')
        except Exception as exc:
            warnings.append('Parameter %s: %s' % (name,exc))

class ProjectStateUncertain(RuntimeError):
    pass

def _rollback(tx):
    try:
        status=tx.GetStatus()
        if status==DB.TransactionStatus.Started:
            return tx.RollBack()==DB.TransactionStatus.RolledBack
        return status in (DB.TransactionStatus.Uninitialized,DB.TransactionStatus.RolledBack)
    except Exception:
        return False

def _commit(tx):
    if tx.Commit() != DB.TransactionStatus.Committed:
        raise RuntimeError('Revit transaction did not commit.')

def _check_replacement(doc, e, warnings):
    if warnings or dependencies(e):
        raise ValueError('Replacement blocked by analysis/conversion warnings or dependencies.')
    if doc.IsWorkshared:
        raise ValueError('Replacement blocked in workshared models; use Create and Place.')
    # A committed delete is deliberately not attempted until a reversible probe
    # reports that exactly the original instance would be removed.
    probe=DB.Transaction(doc,'Lora - Inspect deletion (rollback)')
    probe.Start()
    try:
        removed=list(doc.Delete(e.Id))
        if len(removed)!=1 or element_id_value(removed[0])!=element_id_value(e.Id):
            raise ValueError('Deletion would affect additional elements.')
    finally:
        if probe.RollBack()!=DB.TransactionStatus.RolledBack:
            raise RuntimeError('Deletion probe did not roll back.')

def convert(app, doc, info, cfg, family_name, template, origin):
    e=info['element']
    source=[DB.SolidUtils.CreateTransformed(s,DB.Transform.Identity) for s in info['solids']]
    warnings=list(info['warnings'])
    # The project may have changed since analysis; call conversion only with
    # freshly inspected source geometry.
    name_path=os.path.join(cfg['output_dir'],family_name+'.rfa')
    if os.path.exists(name_path):
        raise ValueError('RFA already exists; no overwrite: %s' % name_path)
    if safe_text(family_name).lower() in set(safe_text(f.Name).lower() for f in DB.FilteredElementCollector(doc).OfClass(DB.Family)):
        raise ValueError('Family name is already loaded: %s' % family_name)
    void=cfg['geometry']=='Cutting Family'
    if void and cfg['output_mode']!='Export Family Only':
        raise ValueError('Cutting families support export only. Cutting relationships cannot be verified.')
    if cfg['output_mode']=='Replace Original' and warnings:
        raise ValueError('Replacement blocked: '+'; '.join(warnings))
    local=[DB.SolidUtils.CreateTransformed(s,DB.Transform.CreateTranslation(origin.Negate())) for s in source]
    mat_sources=[material_names(doc,s) for s in info['solids']]
    if cfg['geometry']=='Combine Geometry' and len(local)>1:
        if cfg['material']=='Preserve source' and (any(m!=mat_sources[0] for m in mat_sources) or any(len(m[0])>1 for m in mat_sources)):
            warnings.append('Combined solid has differing materials; preserving separate solids.')
        else:
            try:
                merged=local[0]
                for s in local[1:]:
                    merged=DB.BooleanOperationsUtils.ExecuteBooleanOperation(merged,s,DB.BooleanOperationsType.Union)
                local=[merged]
                mat_sources=[mat_sources[0]]
            except Exception as exc:
                warnings.append('Union unsuccessful; separate solids retained: %s' % exc)
    fd=None; saved=False; instance_id=''; status='Exported'; group=None
    try:
        fd=app.NewFamilyDocument(template)
        tx=DB.Transaction(fd,'Lora - Build family')
        tx.Start()
        try:
            if cfg['category']=='Auto-detect':
                if e.Category is None:
                    raise ValueError('Source category missing.')
                cat=fd.Settings.Categories.get_Item(e.Category.Name)
            else:
                cat=fd.Settings.Categories.get_Item(cfg['category'])
            if fd.OwnerFamily.FamilyCategory.Id != cat.Id:
                fd.OwnerFamily.FamilyCategory=cat
            if fd.OwnerFamily.FamilyCategory.Id != cat.Id:
                raise ValueError('Family template did not accept requested category.')
            form_list=[]
            for i,s in enumerate(local):
                # All-or-nothing geometry creation; never export incomplete solids.
                form=DB.FreeFormElement.Create(fd,s); form_list.append(form)
                if void:
                    p=form.get_Parameter(DB.BuiltInParameter.ELEMENT_IS_CUTTING)
                    if p is None or p.IsReadOnly or (p.AsInteger()!=1 and not p.Set(1)):
                        raise ValueError('Template cannot create cutting forms.')
                else:
                    try:
                        if cfg['material']=='Preserve source':
                            names,unknown=mat_sources[i]
                            if len(names)==1 and not unknown:
                                set_material(doc,fd,form,list(names)[0])
                            elif names:
                                warnings.append('Solid %d has mixed/partially unknown materials; not transferred.' % (i+1))
                            else:
                                warnings.append('Solid %d source material is unavailable.' % (i+1))
                        elif cfg['material'] and cfg['material']!='None':
                            set_material(doc,fd,form,cfg['material'])
                    except Exception as exc:
                        warnings.append('Solid %d material: %s' % (i+1,exc))
                    sub=cfg.get('subcategory','').strip()
                    if sub:
                        try:
                            sc=cat.SubCategories.get_Item(sub) if cat.SubCategories.Contains(sub) else fd.Settings.Categories.NewSubcategory(cat,sub)
                            form.Subcategory=sc
                        except Exception as exc:
                            warnings.append('Subcategory: %s' % exc)
            if void:
                p=fd.OwnerFamily.get_Parameter(DB.BuiltInParameter.FAMILY_ALLOW_CUT_WITH_VOIDS)
                if p is None or p.IsReadOnly or (p.AsInteger()!=1 and not p.Set(1)):
                    raise ValueError('Template cannot enable void cuts.')
                warnings.append('Void cut behaviour requires manual verification in project.')
            fm=fd.FamilyManager
            if fm.CurrentType is None:
                fm.NewType('Default')
            assign_parameters(app,fm,e,cfg['parameters'],warnings)
            fd.Regenerate()
            if not void:
                created=[]
                for form in form_list:
                    extracted, extra=get_geometry(form); created.extend(extracted); warnings.extend(extra)
                equal, measurement=compare(local,created)
                if not equal:
                    raise ValueError('Family geometry rejected: '+measurement)
            _commit(tx)
        except Exception:
            _rollback(tx); raise
        if cfg['output_mode']!='Export Family Only' and fd.OwnerFamily.FamilyPlacementType != DB.FamilyPlacementType.OneLevelBased:
            raise ValueError('Only non-hosted, one-level-based templates support automatic placement. Use Export Family Only.')
        if cfg['output_mode']=='Replace Original':
            if warnings:
                raise ValueError('Replacement blocked: '+'; '.join(warnings))
            _check_replacement(doc,e,warnings)
        opt=DB.SaveAsOptions(); opt.OverwriteExistingFile=False
        fd.SaveAs(name_path,opt); saved=True
        if cfg['output_mode']=='Export Family Only':
            return status,name_path,instance_id,warnings
        group=DB.TransactionGroup(doc,'Lora - Convert '+family_name)
        group.Start()
        family=fd.LoadFamily(doc)
        if family is None or safe_text(family.Name).lower()!=safe_text(family_name).lower():
            raise ValueError('Revit did not load the expected new family.')
        symbols=list(family.GetFamilySymbolIds())
        if len(symbols)!=1:
            raise ValueError('Expected one family type, found %d.' % len(symbols))
        symbol=doc.GetElement(symbols[0])
        tx=DB.Transaction(doc,'Lora - Place and verify family')
        tx.Start()
        try:
            if not symbol.IsActive:
                symbol.Activate(); doc.Regenerate()
            lv=get_level(doc,e)
            if lv is None:
                inst=doc.Create.NewFamilyInstance(origin,symbol,StructuralType.NonStructural)
            else:
                inst=doc.Create.NewFamilyInstance(origin,symbol,lv,StructuralType.NonStructural)
            doc.Regenerate()
            actual,extra=get_geometry(inst)
            equal,measurement=compare(source,actual)
            if not equal or extra:
                raise ValueError('Placed geometry rejected: '+measurement+'; '+'; '.join(extra))
            warnings.append(measurement)
            instance_id=safe_text(element_id_value(inst.Id))
            if cfg['output_mode']=='Replace Original':
                verify_shape_for_replacement(source,actual)
                eid=element_id_value(e.Id)
                removed=list(doc.Delete(e.Id))
                if len(removed)!=1 or element_id_value(removed[0])!=eid:
                    raise ValueError('Deletion would affect additional elements.')
                status='Replaced'
            else:
                status='Placed; original retained'
            _commit(tx)
        except Exception:
            _rollback(tx); raise
        if group.Assimilate()!=DB.TransactionStatus.Committed:
            raise RuntimeError('Project transaction group did not commit.')
        return status,name_path,instance_id,warnings
    except Exception as exc:
        if group is not None and not _rollback(group):
            raise ProjectStateUncertain('Project rollback could not be verified. Stop the batch and inspect Revit Undo state. RFA may remain at %s. Original error: %s' % (name_path,exc))
        if saved:
            raise RuntimeError('%s | Exported RFA retained at %s; check project/Undo state.' % (exc,name_path))
        raise
    finally:
        if fd is not None:
            try:
                fd.Close(False)
            except Exception:
                pass
