# -*- coding: utf-8 -*-
"""Lora Auto Dim Studio V2.0 | plan dimensioning, Lora navy/violet UI."""
import os
import sys
import json
import Autodesk.Revit.DB as DB
from Autodesk.Revit.UI.Selection import ObjectType, PickBoxStyle
from Autodesk.Revit.Exceptions import OperationCanceledException
from pyrevit import revit, forms, script

TITLE='Lora | Auto Dim Studio'
ROOT=os.path.dirname(__file__)
LIB=os.path.abspath(os.path.join(ROOT,'..','..','..','lib'))
if LIB in sys.path:sys.path.remove(LIB)
sys.path.insert(0,LIB)
try:
    import LoraDialogTheme as THEME
except Exception:
    THEME=None

def select_dialog(options,title=TITLE,multiselect=False,button_name='Continue'):
    if THEME is not None:
        try:
            picker=THEME.lora_checklist_from_list if multiselect else THEME.lora_select_from_list
            return picker(options,title=title,button_name=button_name)
        except Exception:
            pass
    return forms.SelectFromList.show(options,title=title,multiselect=multiselect,button_name=button_name)

def alert_dialog(message,title=TITLE,yes=False,no=False):
    if THEME is not None:
        try:
            if yes and no:
                return THEME.lora_confirm(message,title=title,yes_text='Continue',no_text='Cancel')
            return THEME.lora_alert(message,title=title)
        except Exception:
            pass
    if yes and no:return forms.alert(message,title=title,yes=True,no=True)
    return forms.alert(message,title=title)

try:
    # Always load the matching published helpers, not a stale session module.
    for name in ('LoraAutoDimUI','LoraAutoDimTidy','LoraAutoDimStudio','LoraAutoDim'):
        sys.modules.pop(name,None)
    import LoraAutoDim as H
    import LoraAutoDimStudio as E
except Exception as ex:
    alert_dialog('Cannot load matching Auto Dim Studio helpers. Update the entire Lora extension and reload pyRevit.\n\n{}'.format(ex),title=TITLE)
    script.exit()

def read_config():
    try:
        config=script.get_config()
        value=json.loads(getattr(config,'studio_settings_v2','{}'))
        if not isinstance(value,dict):return {},{}
        presets=value.get('presets',{})
        last=value.get('last',{})
        if not isinstance(presets,dict):presets={}
        if not isinstance(last,dict):last={}
        presets=dict((k,v) for k,v in presets.items() if isinstance(v,dict))
        return presets,last
    except Exception:return {},{}

def save_config(settings,presets):
    data=dict((k,settings[k]) for k in ('categories','rules','offset','spacing','paper','reverse','avoid','scope') if k in settings)
    name=settings.get('preset_name','')
    if name:presets[name]=data
    try:
        config=script.get_config()
        config.studio_settings_v2=json.dumps({'last':data,'presets':presets})
        script.save_config()
        return None
    except Exception as ex:return 'Local preset could not be saved: '+str(ex)

def fallback_setup(rows,view,last):
    labels=dict((g['label'],g['keys']) for g in E.source_groups(rows) if g['enabled'])
    chosen=select_dialog(sorted(labels),title=TITLE+' | Sources',multiselect=True,button_name='Continue')
    if not chosen:return None
    profiles=dict((a,(b,c)) for a,b,c in E.PROFILE_RULES)
    profile=select_dialog([p[0] for p in E.PROFILE_RULES],title=TITLE+' | Profile')
    if not profile:return None
    rules,cats=profiles[profile]
    if profile=='Custom':
        cats=select_dialog(list(E.SUPPORTED),title=TITLE+' | Categories',multiselect=True)
        if not cats:return None
        mapping=dict((label,key) for key,label,required in E.RULES if set(cats).intersection(required))
        options=select_dialog(sorted(mapping),title=TITLE+' | Rules',multiselect=True)
        if not options:return None
        rules=[mapping[label] for label in options]
    scope='picked' if 'clear' in rules else 'view'
    return E.validate_settings({'sources':[key for x in chosen for key in labels[x]],'categories':list(cats),'rules':list(rules),
        'scope':scope,'offset':600,'spacing':250,'paper':False,'reverse':False,'avoid':True,'profile':profile},view.Scale)

def fallback_review(doc,view,items,types,notes):
    label=select_dialog(sorted(types),title=TITLE+' | Final dimension type')
    if not label:return None
    keys,scan=H.existing_dimension_keys(doc,view,types[label])
    if any(n.startswith('Could not scan existing dimensions') for n in scan):
        alert_dialog('\n'.join(scan),title=TITLE);return None
    filtered=[i for i in items if i['key'] not in keys]
    if not filtered:
        alert_dialog('No new proposals of this dimension type remain.',title=TITLE);return None
    labels=dict(('{:04d} | {} | {}'.format(n+1,i['rule'],i['owner']),i) for n,i in enumerate(filtered))
    picks=select_dialog(sorted(labels),title=TITLE+' | Review - check desired proposals',multiselect=True)
    if not picks:return None
    if not alert_dialog('{} proposed dimensions.\n\n{}\n\nCreate selected?'.format(len(picks),'\n'.join((notes+scan)[:15])),yes=True,no=True,title=TITLE):return None
    return {'items':[labels[k] for k in picks],'type':types[label],'label':label,'notes':scan}

def run():
    doc,uidoc=revit.doc,revit.uidoc
    view=doc.ActiveView if doc is not None else None
    if view is None or view.ViewType not in (DB.ViewType.FloorPlan,DB.ViewType.CeilingPlan,DB.ViewType.EngineeringPlan) or view.IsTemplate:
        alert_dialog('Open a model floor plan, reflected ceiling plan or structural plan.',title=TITLE);return
    if doc.IsFamilyDocument or doc.IsReadOnly or doc.IsModifiable:
        alert_dialog('Open an editable host project outside another transaction.',title=TITLE);return
    rows=E.scan_sources(doc,view)
    presets,last=read_config()
    try:
        import LoraAutoDimUI as UI
    except Exception as ex:
        if not alert_dialog('The Studio window could not load under this engine. Use the simpler native list workflow instead?\n\n{}'.format(ex),title=TITLE,yes=True,no=True):return
        UI=None
    while True:
        if UI:
            try:settings=UI.setup(ROOT,uidoc,view,rows,presets,last)
            except Exception as ex:
                if not alert_dialog('Studio setup could not open. Continue with the native list workflow?\n\n{}'.format(ex),title=TITLE,yes=True,no=True):return
                UI=None;settings=fallback_setup(rows,view,last)
        else:settings=fallback_setup(rows,view,last)
        if settings is None:return
        if settings.get('action')=='tidy':
            # The graphical before/after preview is mandatory for writes.
            import LoraAutoDimTidy as T
            records,tidy_notes=T.scan(doc,view)
            if not records:
                alert_dialog('No eligible linear dimension lines found.\n'+'\n'.join(tidy_notes[:20]),title=TITLE+' | Tidy');return
            selected_ids=set(H.id_value(i) for i in uidoc.Selection.GetElementIds())
            selected_ids=selected_ids.intersection(r['id'] for r in records)
            moves=UI.tidy_setup(ROOT,uidoc,doc,view,records,tidy_notes,selected_ids)
            if not moves:return
            if not alert_dialog('Apply {} previewed dimension-line moves? Existing dimensions will not be deleted or recreated.'.format(len(moves)),title=TITLE+' | Confirm tidy',yes=True,no=True):return
            try:
                moved=T.apply(doc,view,records,moves)
                alert_dialog('Moved {} existing dimensions. Review the active view and use Revit Undo if needed.'.format(moved),title=TITLE+' | Tidy result')
            except Exception as ex:
                alert_dialog('Tidy could not complete. No successful commit is reported.\n\n'+str(ex),title=TITLE+' | Tidy stopped')
            return
        if settings.get('action')=='audit':
            alert_dialog(E.audit_dimensions(doc,view),title=TITLE+' | Read-only dimension audit');return
        settings=E.validate_settings(settings,view.Scale)
        last=settings
        selected=[r for r in rows if r['key'] in settings['sources'] and r['state']!='blocked']
        if not selected:
            alert_dialog('No available model source was selected.',title=TITLE);return
        notes=[r['label']+': '+r['note'] for r in selected if r['note']]
        host_ids=set();linked_refs=[];area=None
        need_links=[r['link'] for r in selected if r['link'] is not None and (r['state']=='manual' or settings['scope']=='picked')]
        try:
            if settings['scope']=='picked' and any(r['link'] is None for r in selected):
                # Use preselected host elements if present; otherwise prompt.
                host_ids=set(H.id_value(i) for i in uidoc.Selection.GetElementIds())
                visible_host=set(H.id_value(e.Id) for r in selected if r['link'] is None for e in r['elements'])
                host_ids=host_ids.intersection(visible_host)
                if not host_ids:
                    host_ids=set(H.id_value(ref.ElementId) for ref in uidoc.Selection.PickObjects(ObjectType.Element,'Pick host walls and openings / grids / columns; click Finish'))
            if need_links:
                linked_refs=uidoc.Selection.PickObjects(ObjectType.LinkedElement,'Pick visible linked walls AND wanted openings / grids / columns; click Finish')
            if settings['scope']=='area':
                box=uidoc.Selection.PickBox(PickBoxStyle.Enclosing,'Pick an enclosing rectangular dimensioning area')
                area=(box.Min,box.Max)
        except OperationCanceledException:return
        linked=H.linked_pick_elements(doc,linked_refs,need_links)
        sources=E.scope_sources(rows,settings['sources'],settings['scope'],host_ids,linked,area,view)
        notes.extend('{}: {} scoped elements'.format(r['label'],len(r['elements'])) for r in sources)
        items,geometry_notes=E.build_proposals(doc,view,sources,settings)
        notes.extend(geometry_notes)
        if not items:
            if alert_dialog('No valid dimensions in this scope.\n\n{}\n\nReturn to setup?'.format('\n'.join(notes[:25])),title=TITLE,yes=True,no=True):
                if UI is None:return
                continue
            return
        types=H.get_dimension_types(doc,view)
        if not types:
            alert_dialog('No host linear dimension type was found. Load or create a linear type in the host project.\n\n{}'.format(H.get_dimension_types.last_diagnostics),title=TITLE);return
        if UI:
            try:review=UI.review(ROOT,uidoc,doc,view,items,types,notes,sources)
            except Exception as ex:
                if not alert_dialog('Graphical review could not open. Continue using the native proposal list?\n\n{}'.format(ex),title=TITLE,yes=True,no=True):return
                review=fallback_review(doc,view,items,types,notes)
        else:review=fallback_review(doc,view,items,types,notes)
        if not review:return
        if review.get('action')=='back':continue
        if H.id_value(doc.ActiveView.Id)!=H.id_value(view.Id):
            alert_dialog('The host view changed. Run Auto Dim again.',title=TITLE);return
        # Repeat the duplicate check at the final commit boundary.
        keys,scan=H.existing_dimension_keys(doc,view,review['type'])
        if any(n.startswith('Could not scan existing dimensions') for n in scan):
            alert_dialog('Duplicate check unavailable; no dimensions created.\n'+'\n'.join(scan),title=TITLE);return
        selected_items=[item for item in review['items'] if item['key'] not in keys]
        if not selected_items:
            alert_dialog('No new dimensions remain after final duplicate check.',title=TITLE);return
        created,failed,errors=E.commit_proposals(doc,view,selected_items,review['type'])
        config_note=save_config(settings,presets)
        message='Committed dimensions: {}\nCreation failures: {}\nHost dimension type: {}\n\n{}'.format(created,failed,review['label'],'\n'.join(errors))
        if config_note:message+='\n\n'+config_note
        if notes or scan:message+='\n\nPreflight notes:\n'+'\n'.join((notes+scan)[:25])
        message+='\n\nOnly the host view was modified; linked documents were not edited.'
        alert_dialog(message,title=TITLE+' | Result')
        return

try:run()
except OperationCanceledException:pass
except Exception as ex:
    try:script.get_logger().exception('Auto Dim Studio failed')
    except Exception:pass
    alert_dialog('Auto Dim Studio stopped. No successful commit is reported for an unsuccessful transaction.\n\n{}'.format(ex),title=TITLE+' | Error')
