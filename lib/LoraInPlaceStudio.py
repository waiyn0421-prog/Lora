# -*- coding: utf-8 -*-
"""Read-only studio, per-family preflight, and guarded batch conversion."""
from __future__ import print_function
import codecs
import datetime
import json
import os
from pyrevit import DB, revit, forms, script
from Autodesk.Revit.UI.Selection import ObjectType
from System.Windows import Visibility
from System.Windows.Markup import XamlReader
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog
from LoraCore import element_id_value, safe_text
from LoraDialogTheme import lora_alert, lora_confirm
import LoraInPlaceNaming as naming
import LoraInPlaceConversion as engine

TITLE='Lora | In-Place Family Studio 2.0'
DEFAULT_FIELDS=[['Discipline','Text','ARC'],['Component','Original Family',''],['Number','Sequence','']]
MODES=['Automatic - ISO 19650 based','Manual - custom fields']
SEPARATORS=['Underscore (_)','Hyphen (-)','Space','None']
SEP_VALUES=['_','-',' ','']
GEOMETRIES=['Preserve Geometry','Combine Geometry','Cutting Family']
ORIGINS=['Minimum corner','Bottom center','Geometry center','Original location','Custom point']
OUTPUTS=['Export Family Only','Create and Place','Replace Original']
CONTROLS='Selected Pick Active Project Search Filter Elements Count SelectAll Clear Preview Summary OverrideName Override ResetName Details NamingMode IsoPanel ManualPanel ProjectCode Originator Volume Level TypeCode Role Fields FieldName FieldSource FieldValue AddField EditField RemoveField MoveUp MoveDown Separator Uppercase Start Digits SavePreset ImportPreset DefaultPreset Category Template BrowseTemplate Geometry Origin PickPoint PointStatus Material Subcategory Parameters OutputMode OutputFolder BrowseOutput Report Cancel Analyze Apply Status'.split()
TEXT_KEYS={'ProjectCode':'Project','Originator':'Originator','Volume':'Volume','Level':'Level','TypeCode':'Type','Role':'Role','Start':'start','Digits':'digits','Template':'template','Subcategory':'subcategory','Parameters':'parameters','OutputFolder':'output_dir'}

def alert(message,warning=False):
    lora_alert(safe_text(message),title=TITLE,warn_icon=warning)

def combo(c, labels, value=None):
    c.Items.Clear()
    for label in labels:
        c.Items.Add(safe_text(label))
    c.SelectedIndex=labels.index(value) if value in labels else 0

def choice(c):
    return safe_text(c.SelectedItem)

def defaults():
    return {'mode':MODES[0],'Project':'AUTO','Originator':'','Volume':'XX','Level':'XX','Type':'RF','Role':'AUTO',
            'start':'1','digits':'4','fields':[list(f) for f in DEFAULT_FIELDS],
            'separator':SEPARATORS[0],'uppercase':False,'category':'Auto-detect','template':'',
            'geometry':GEOMETRIES[0],'origin':ORIGINS[1],'material':'Preserve source','subcategory':'',
            'parameters':'','output_mode':OUTPUTS[0],'output_dir':os.path.join(os.path.expanduser('~'),'Documents','Lora Families'),
            'report':True}

NAMING_KEYS=['mode','Project','Originator','Volume','Level','Type','Role','start','digits','fields','separator','uppercase']
def read_preset(path):
    with codecs.open(path,'r','utf-8-sig') as f:
        data=json.load(f)
    if data.get('schema')!=1 or not isinstance(data.get('naming'),dict):
        raise ValueError('Not a supported Studio naming preset.')
    n=data['naming']
    result=defaults()
    for key in NAMING_KEYS:
        if key in n:
            result[key]=n[key]
    if result['mode'] not in MODES or result['separator'] not in SEPARATORS:
        raise ValueError('Unknown naming mode or separator.')
    fields=result['fields']
    if not isinstance(fields,list) or not fields or len(fields)>100:
        raise ValueError('Invalid naming field list.')
    for f in fields:
        if not isinstance(f,list) or len(f)!=3 or f[1] not in naming.SOURCES or not safe_text(f[0]).strip():
            raise ValueError('Invalid naming field definition.')
    if not 1<=int(result['digits'])<=9 or int(result['start'])<1:
        raise ValueError('Invalid sequence settings.')
    return {key:result[key] for key in NAMING_KEYS}

def preset_save(path,cfg):
    with codecs.open(path,'w','utf-8') as f:
        f.write(safe_text(json.dumps({'schema':1,'naming':{key:cfg[key] for key in NAMING_KEYS}},ensure_ascii=False,indent=2)))

def remembered_path():
    return os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'),'Lora','InPlaceFamilyStudio','naming.json')

def templates(app):
    root=app.FamilyTemplatePath
    if not root or not os.path.isdir(root):
        return []
    found=[]
    for path,dirs,files in os.walk(root):
        for f in files:
            low=f.lower()
            if low.endswith('.rft'):
                found.append(os.path.join(path,f))
    return sorted(found)

def recommend_template(files,category):
    key={'Generic Models':'generic model','Furniture':'furniture','Specialty Equipment':'specialty equipment',
         'Casework':'casework','Structural Columns':'structural column','Structural Framing':'structural framing',
         'Mechanical Equipment':'mechanical equipment','Electrical Equipment':'electrical equipment',
         'Plumbing Fixtures':'plumbing fixture','Lighting Fixtures':'lighting fixture'}.get(category,'generic model')
    excluded=('wall based','wall-based','face based','face-based','ceiling based','floor based','roof based','line based','line-based','adaptive','pattern based','two level','two-level','profile','tag','annotation')
    def candidates(term):
        return [p for p in files if term in os.path.basename(p).lower() and not any(x in os.path.basename(p).lower() for x in excluded)]
    opts=candidates(key) or candidates('generic model')
    if not opts:
        raise ValueError('No recommended template found; browse to a compatible .rft.')
    return sorted(opts,key=lambda p:(0 if 'metric' in os.path.basename(p).lower() else 1,len(os.path.basename(p)),p.lower()))[0]

def collect(doc,uidoc,source,picked):
    if source=='Selected':
        items=[doc.GetElement(eid) for eid in uidoc.Selection.GetElementIds()]
    elif source=='Pick':
        items=[doc.GetElement(eid) for eid in picked]
    elif source=='Active':
        items=DB.FilteredElementCollector(doc,uidoc.ActiveView.Id).OfClass(DB.FamilyInstance).WhereElementIsNotElementType()
    else:
        items=DB.FilteredElementCollector(doc).OfClass(DB.FamilyInstance).WhereElementIsNotElementType()
    rows={}
    for e in items:
        if engine.is_inplace(e):
            eid=element_id_value(e.Id)
            cat=e.Category.Name if e.Category else ''
            lv=engine.get_level(doc,e)
            label=u'%s | %s | %s | ID %s' % (e.Symbol.Family.Name,cat,lv.Name if lv else 'No level',eid)
            rows[eid]={'element':e,'uid':safe_text(e.UniqueId),'label':label,'cat':cat}
    return rows

def naming_value(cfg,info,index):
    seq=int(cfg['start'])+index
    digits=int(cfg['digits'])
    ctx=info['context']
    if cfg['mode']==MODES[0]:
        return naming.iso_name(cfg,ctx,seq,digits)
    def resolver(source,value):
        e=info['element']
        return engine.param_value(engine.unique_parameter(e if source=='Element Parameter' else e.Symbol,value))
    return naming.custom_name(cfg['fields'],SEP_VALUES[SEPARATORS.index(cfg['separator'])],ctx,seq,digits,cfg['uppercase'],resolver)

def existing_names(doc,folder):
    names=[f.Name for f in DB.FilteredElementCollector(doc).OfClass(DB.Family)]
    if os.path.isdir(folder):
        names.extend(os.path.splitext(f)[0] for f in os.listdir(folder) if f.lower().endswith('.rfa'))
    return names

def preflight(doc,app,rows,keys,cfg,overrides,point,files):
    if not keys:
        raise ValueError('Select at least one in-place element.')
    folder=cfg['output_dir'].strip()
    if not folder or not os.path.isabs(folder) or (os.path.exists(folder) and not os.path.isdir(folder)):
        raise ValueError('Choose a valid absolute output folder.')
    if cfg['template'] and (not os.path.isfile(cfg['template']) or not cfg['template'].lower().endswith('.rft')):
        raise ValueError('Browse to a valid .rft family template.')
    if cfg['geometry']=='Cutting Family' and cfg['output_mode']!=OUTPUTS[0]:
        raise ValueError('Cutting families are export-only in V2.0.')
    if cfg['output_mode']==OUTPUTS[2] and doc.IsWorkshared:
        raise ValueError('Replacement is blocked in workshared models.')
    if int(cfg['start'])<1 or not 1<=int(cfg['digits'])<=9:
        raise ValueError('Sequence must be positive, digit width between 1 and 9.')
    if cfg['origin']=='Custom point' and point is None:
        raise ValueError('Pick the custom origin point first.')
    plan=[]
    for i,key in enumerate(sorted(keys)):
        row=rows[key]; item={'key':key,'uid':row['uid'],'label':row['label'],'name':'','status':'Blocked','reason':'','warnings':[]}
        try:
            e=doc.GetElement(row['uid'])
            if not engine.is_inplace(e) or element_id_value(e.Id)!=key:
                raise ValueError('Element changed or unavailable.')
            info=engine.analyze(doc,e)
            item['info']=info; item['warnings']=list(info['warnings'])
            item['name']=naming.validate_name(overrides[key]) if key in overrides else naming_value(cfg,info,i)
            if len(os.path.join(folder,item['name']+'.rfa'))>240:
                raise ValueError('Output path exceeds 240 characters; shorten folder or name.')
            item['template']=cfg['template'] or recommend_template(files,row['cat'] if cfg['category']=='Auto-detect' else cfg['category'])
            item['origin']=engine.origin_for(info,cfg['origin'],point)
            if cfg['material']=='Preserve source' and cfg['geometry']!='Cutting Family':
                for i_s,s in enumerate(info['solids']):
                    mats,unknown=engine.material_names(doc,s)
                    if len(mats)!=1 or unknown:
                        item['warnings'].append('Solid %d: mixed or unavailable source material.' % (i_s+1))
            if cfg['output_mode']==OUTPUTS[2] and item['warnings']:
                raise ValueError('Replacement blocked by source warnings.')
            item['status']='Review' if item['warnings'] else 'Ready'
        except Exception as exc:
            item['reason']=safe_text(exc)
        plan.append(item)
    for item,conflict in zip(plan,naming.conflicts([r['name'] for r in plan],existing_names(doc,folder))):
        if conflict:
            item['status']='Blocked'; item['reason']='Duplicate family name in batch, project or output folder.'
    return plan

def write_report(folder,results):
    base='Lora_InPlace_Conversion_%s' % datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    path=os.path.join(folder,base+'.csv')
    # Protect spreadsheet readers from formula injection in arbitrary project text.
    def cell(v):
        s=safe_text(v)
        if s.lstrip().startswith(('=','+','-','@')):
            s="'"+s
        return u'"'+s.replace('"','""')+'"'
    with codecs.open(path,'w','utf-8-sig') as f:
        for row in [['Element ID','Source','Proposed name','Result','RFA path','New instance ID','Details']]+results:
            f.write(','.join(cell(x) for x in row)+'\r\n')
    return path

class Studio(object):
    def __init__(self,doc,uidoc,app,xaml,cfg,source,picked,point,old_chosen=None,overrides=None):
        self.doc,self.uidoc,self.app=doc,uidoc,app
        self.cfg=cfg; self.source=source; self.picked=picked; self.point=point
        self.action='cancel'; self.plan=[]; self.overrides=overrides if overrides is not None else {}
        self.rows=collect(doc,uidoc,source,picked); self.files=templates(app)
        self.chosen=set(self.rows) if old_chosen is None else set(old_chosen).intersection(self.rows)
        self.filtered=[]; self.loading=True; self.in_refresh=False
        with codecs.open(xaml,'r','utf-8') as f:
            self.window=XamlReader.Parse(f.read())
        self.c={n:self.window.FindName(n) for n in CONTROLS}
        if any(c is None for c in self.c.values()):
            raise ValueError('Studio XAML control missing.')
        cats=set()
        for cat in doc.Settings.Categories:
            try:
                if cat.CategoryType==DB.CategoryType.Model and cat.CanAddSubcategory:
                    cats.add(cat.Name)
            except Exception:
                pass
        self.categories=['Auto-detect']+sorted(cats)
        self.materials=['Preserve source','None']+sorted(set(m.Name for m in DB.FilteredElementCollector(doc).OfClass(DB.Material)))
        self.fields=[list(f) for f in cfg['fields']]
        combo(self.c['Filter'],['All categories']+sorted(set(r['cat'] for r in self.rows.values())))
        combo(self.c['FieldSource'],list(naming.SOURCES))
        self.set_controls()
        self.bind()
        self.loading=False
        self.refresh_elements()
        self.invalidate()
    def set_controls(self):
        c=self.c
        for n,k in TEXT_KEYS.items():
            c[n].Text=safe_text(self.cfg[k])
        for n,vals,k in [('NamingMode',MODES,'mode'),('Separator',SEPARATORS,'separator'),('Category',self.categories,'category'),
                         ('Geometry',GEOMETRIES,'geometry'),('Origin',ORIGINS,'origin'),('Material',self.materials,'material'),('OutputMode',OUTPUTS,'output_mode')]:
            combo(c[n],vals,self.cfg[k])
        c['Uppercase'].IsChecked=bool(self.cfg['uppercase']); c['Report'].IsChecked=bool(self.cfg['report'])
        c['PointStatus'].Text='Custom point selected' if self.point is not None else 'No custom point selected'
        self.refresh_fields()
        self.mode_changed()
    def capture(self):
        c=self.c
        for n,k in TEXT_KEYS.items():
            self.cfg[k]=safe_text(c[n].Text).strip()
        for n,k in [('NamingMode','mode'),('Separator','separator'),('Category','category'),('Geometry','geometry'),
                    ('Origin','origin'),('Material','material'),('OutputMode','output_mode')]:
            self.cfg[k]=choice(c[n])
        self.cfg['fields']=[list(f) for f in self.fields]
        self.cfg['uppercase']=bool(c['Uppercase'].IsChecked)
        self.cfg['report']=bool(c['Report'].IsChecked)
        return self.cfg
    def bind(self):
        c=self.c
        for n in ('Selected','Active','Project'):
            c[n].Click += self.source_handler(n)
        c['Pick'].Click += self.pick_handler
        c['PickPoint'].Click += self.point_handler
        c['Search'].TextChanged += self.refresh_elements
        c['Filter'].SelectionChanged += self.refresh_elements
        c['Elements'].SelectionChanged += self.selection_changed
        c['SelectAll'].Click += self.select_all
        c['Clear'].Click += self.clear_all
        for n in TEXT_KEYS:
            c[n].TextChanged += self.invalidate
        for n in ('Separator','Category','Geometry','Origin','Material','OutputMode'):
            c[n].SelectionChanged += self.invalidate
        for n in ('Uppercase','Report'):
            c[n].Checked += self.invalidate; c[n].Unchecked += self.invalidate
        c['NamingMode'].SelectionChanged += self.mode_changed
        c['Fields'].SelectionChanged += self.field_selected
        for n,fn in [('AddField',self.add_field),('EditField',self.edit_field),('RemoveField',self.remove_field),('MoveUp',self.move_handler(-1)),('MoveDown',self.move_handler(1)),('SavePreset',self.save_preset),('ImportPreset',self.import_preset),('DefaultPreset',self.reset_preset),('BrowseTemplate',self.browse_template),('BrowseOutput',self.browse_output),('Analyze',self.analyze),('Apply',self.apply),('Cancel',self.cancel),('Override',self.override),('ResetName',self.reset_name)]:
            c[n].Click += fn
        c['Preview'].SelectionChanged += self.preview_selected
    def invalidate(self,*args):
        if self.loading:
            return
        self.plan=[]
        self.c['Preview'].Items.Clear()
        self.c['Summary'].Text='Analyze to see readiness and proposed names.'
        self.c['Status'].Text='No model changes made. Analyze after changing settings.'
        self.c['Apply'].IsEnabled=False
        self.c['Details'].Text=''
    def mode_changed(self,*args):
        auto=choice(self.c['NamingMode'])==MODES[0]
        self.c['IsoPanel'].Visibility=Visibility.Visible if auto else Visibility.Collapsed
        self.c['ManualPanel'].Visibility=Visibility.Collapsed if auto else Visibility.Visible
        self.invalidate()
    def source_handler(self,source):
        def handler(*args):
            try:
                self.rows=collect(self.doc,self.uidoc,source,self.picked)
                self.source=source; self.chosen=set(self.rows); self.overrides={}
                self.in_refresh=True
                combo(self.c['Filter'],['All categories']+sorted(set(r['cat'] for r in self.rows.values())))
                self.c['Search'].Text=''
                self.in_refresh=False
                self.refresh_elements(); self.invalidate()
            except Exception as exc:
                self.in_refresh=False; alert(exc,True)
        return handler
    def pick_handler(self,*args):
        self.capture(); self.action='pick'; self.window.Close()
    def point_handler(self,*args):
        self.capture(); self.action='point'; self.window.Close()
    def refresh_elements(self,*args):
        if self.loading or self.in_refresh:
            return
        self.in_refresh=True
        try:
            tokens=safe_text(self.c['Search'].Text).lower().split()
            category=choice(self.c['Filter'])
            self.filtered=sorted(k for k,r in self.rows.items() if (category=='All categories' or r['cat']==category) and all(t in r['label'].lower() for t in tokens))
            box=self.c['Elements']; box.Items.Clear()
            for k in self.filtered:
                idx=box.Items.Add(self.rows[k]['label'])
                if k in self.chosen:
                    box.SelectedItems.Add(box.Items[idx])
            self.count()
        finally:
            self.in_refresh=False
    def count(self):
        self.c['Count'].Text='%d selected / %d found' % (len(self.chosen),len(self.rows))
    def selection_changed(self,*args):
        if self.in_refresh or self.loading:
            return
        box=self.c['Elements']
        self.chosen.difference_update(self.filtered)
        for item in box.SelectedItems:
            idx=box.Items.IndexOf(item)
            if 0<=idx<len(self.filtered):
                self.chosen.add(self.filtered[idx])
        self.count(); self.invalidate()
    def select_all(self,*args):
        self.chosen.update(self.filtered); self.refresh_elements(); self.invalidate()
    def clear_all(self,*args):
        self.chosen.clear(); self.refresh_elements(); self.invalidate()
    def refresh_fields(self,index=-1):
        box=self.c['Fields']; box.Items.Clear()
        for f in self.fields:
            box.Items.Add(u'%s | %s | %s' % tuple(f))
        if 0<=index<len(self.fields):
            box.SelectedIndex=index
    def field_selected(self,*args):
        i=self.c['Fields'].SelectedIndex
        if 0<=i<len(self.fields):
            f=self.fields[i]
            self.c['FieldName'].Text=f[0]; self.c['FieldSource'].SelectedIndex=list(naming.SOURCES).index(f[1]); self.c['FieldValue'].Text=f[2]
    def field_input(self):
        label=safe_text(self.c['FieldName'].Text).strip()
        source=choice(self.c['FieldSource']); val=safe_text(self.c['FieldValue'].Text).strip()
        if not label or source not in naming.SOURCES:
            raise ValueError('Enter a field name and data source.')
        if source in ('Text','Element Parameter','Type Parameter') and not val:
            raise ValueError('Enter the field text or exact parameter name.')
        return [label,source,val]
    def add_field(self,*args):
        try:
            self.fields.append(self.field_input()); self.refresh_fields(len(self.fields)-1); self.invalidate()
        except Exception as exc: alert(exc,True)
    def edit_field(self,*args):
        i=self.c['Fields'].SelectedIndex
        if i<0: return
        try:
            self.fields[i]=self.field_input(); self.refresh_fields(i); self.invalidate()
        except Exception as exc: alert(exc,True)
    def remove_field(self,*args):
        i=self.c['Fields'].SelectedIndex
        if i>=0 and len(self.fields)>1:
            del self.fields[i]; self.refresh_fields(min(i,len(self.fields)-1)); self.invalidate()
    def move_handler(self,delta):
        def handler(*args):
            i=self.c['Fields'].SelectedIndex; j=i+delta
            if i>=0 and 0<=j<len(self.fields):
                self.fields[i],self.fields[j]=self.fields[j],self.fields[i]
                self.refresh_fields(j); self.invalidate()
        return handler
    def save_preset(self,*args):
        try:
            f=SaveFileDialog(); f.Filter='Lora naming preset (*.json)|*.json'; f.FileName='Lora_Naming_Preset.json'; f.OverwritePrompt=True
            if f.ShowDialog(self.window):
                preset_save(f.FileName,self.capture()); alert('Naming preset saved.')
        except Exception as exc: alert(exc,True)
    def import_preset(self,*args):
        try:
            f=OpenFileDialog(); f.Filter='Lora naming preset (*.json)|*.json'
            if f.ShowDialog(self.window):
                self.capture(); self.cfg.update(read_preset(f.FileName)); self.fields=[list(x) for x in self.cfg['fields']]
                self.loading=True; self.set_controls(); self.loading=False; self.invalidate()
        except Exception as exc:
            self.loading=False; alert(exc,True)
    def reset_preset(self,*args):
        self.capture(); default=defaults()
        self.cfg.update({k:default[k] for k in NAMING_KEYS}); self.fields=[list(x) for x in self.cfg['fields']]
        self.loading=True; self.set_controls(); self.loading=False; self.invalidate()
    def browse_template(self,*args):
        f=OpenFileDialog(); f.Filter='Revit Family Template (*.rft)|*.rft'
        if self.app.FamilyTemplatePath: f.InitialDirectory=self.app.FamilyTemplatePath
        if f.ShowDialog(self.window): self.c['Template'].Text=f.FileName
    def browse_output(self,*args):
        try:
            import clr
            clr.AddReference('System.Windows.Forms')
            from System.Windows.Forms import FolderBrowserDialog, DialogResult
            f=FolderBrowserDialog()
            if os.path.isdir(self.c['OutputFolder'].Text): f.SelectedPath=self.c['OutputFolder'].Text
            if f.ShowDialog()==DialogResult.OK: self.c['OutputFolder'].Text=f.SelectedPath
            f.Dispose()
        except Exception as exc: alert(exc,True)
    def analyze(self,*args):
        try:
            self.capture()
            self.plan=preflight(self.doc,self.app,self.rows,self.chosen,self.cfg,self.overrides,self.point,self.files)
            self.render_preview()
        except Exception as exc:
            self.invalidate(); alert(exc,True)
    def render_preview(self):
        p=self.c['Preview']; p.Items.Clear()
        for r in self.plan:
            p.Items.Add(u'%s | %s | %s' % (r['status'],r['name'] or '(unnamed)',r['label']))
        ready=sum(r['status']=='Ready' for r in self.plan); review=sum(r['status']=='Review' for r in self.plan)
        blocked=len(self.plan)-ready-review
        self.c['Summary'].Text='%d ready | %d review | %d blocked' % (ready,review,blocked)
        self.c['Status'].Text='Read-only analysis complete. Review rows before creation.'
        self.c['Apply'].IsEnabled=(ready+review>0 and blocked==0)
    def preview_selected(self,*args):
        i=self.c['Preview'].SelectedIndex
        if i<0 or i>=len(self.plan): return
        r=self.plan[i]
        self.c['OverrideName'].Text=r['name']
        details=[r['reason']]+r['warnings']
        if 'template' in r: details.append('Template: '+os.path.basename(r['template']))
        if 'info' in r:
            lo,hi,vol=r['info']['bounds']; details.append(u'Solids: %d | %.2f m³ | %.0f × %.0f × %.0f mm' % tuple([len(r['info']['solids']),vol*0.0283168466]+[(b-a)*304.8 for a,b in zip(lo,hi)]))
        self.c['Details'].Text='; '.join(x for x in details if x)
        self.c['Details'].ToolTip=self.c['Details'].Text
    def override(self,*args):
        i=self.c['Preview'].SelectedIndex
        if i<0 or i>=len(self.plan): return
        try:
            self.overrides[self.plan[i]['key']]=naming.validate_name(self.c['OverrideName'].Text); self.analyze()
        except Exception as exc: alert(exc,True)
    def reset_name(self,*args):
        i=self.c['Preview'].SelectedIndex
        if 0<=i<len(self.plan):
            self.overrides.pop(self.plan[i]['key'],None); self.analyze()
    def apply(self,*args):
        if not self.plan or not self.c['Apply'].IsEnabled: return
        self.capture(); self.action='apply'; self.window.Close()
    def cancel(self,*args):
        self.action='cancel'; self.window.Close()

def signature(plan):
    return [(r['key'],r['uid'],r['name'],r['status'],r['reason'],tuple(r['warnings']),r.get('template',''),
             tuple(tuple(v) if isinstance(v,list) else v for v in r['info']['bounds']) if 'info' in r else None)
            for r in plan]

def run(xaml):
    uidoc=revit.uidoc; doc=revit.doc
    if doc is None or uidoc is None or doc.IsFamilyDocument or doc.IsReadOnly or doc.IsModifiable:
        alert('Open an editable project outside any active transaction.',True); return
    app=doc.Application
    if safe_text(app.VersionNumber) not in ('2023','2024','2025','2026'):
        alert('Revit 2023–2026 are targeted. Unsupported version.',True); return
    cfg=defaults()
    try:
        if os.path.isfile(remembered_path()): cfg.update(read_preset(remembered_path()))
    except Exception: pass
    source='Selected' if collect(doc,uidoc,'Selected',[]) else 'Active'
    picked=[]; point=None; chosen=None; overrides={}
    while True:
        studio=Studio(doc,uidoc,app,xaml,cfg,source,picked,point,chosen,overrides)
        studio.window.ShowDialog()
        if studio.action=='pick':
            try:
                refs=uidoc.Selection.PickObjects(ObjectType.Element,'Select in-place family instances; Finish to confirm')
                picked=[r.ElementId for r in refs]; source='Pick'; chosen=None; overrides={}
            except Exception:
                source=studio.source; chosen=studio.chosen; overrides=studio.overrides
            continue
        if studio.action=='point':
            source=studio.source; chosen=studio.chosen; overrides=studio.overrides
            try: point=uidoc.Selection.PickPoint('Pick family insertion point')
            except Exception: pass
            continue
        if studio.action!='apply': return
        break
    cfg=studio.cfg
    # Recompute all inputs and reject changed/invalid previews before creating anything.
    fresh=preflight(doc,app,studio.rows,studio.chosen,cfg,studio.overrides,point,studio.files)
    if signature(fresh)!=signature(studio.plan) or any(r['status']=='Blocked' for r in fresh):
        alert('Preflight changed. Reopen Studio and analyze again.',True); return
    if cfg['output_mode']==OUTPUTS[2]:
        if not lora_confirm('Replace %d originals? Existing dimensions, tags and semantic relationships may not survive. Only independent non-workshared elements that pass checks can be replaced. RFA files persist even if Revit changes roll back.' % len(fresh),title=TITLE):
            return
    elif any(r['warnings'] for r in fresh):
        if not lora_confirm('Some rows have conversion warnings. Continue while retaining original elements?',title=TITLE): return
    out=cfg['output_dir']
    if not os.path.isdir(out): os.makedirs(out)
    try:
        p=remembered_path()
        if not os.path.isdir(os.path.dirname(p)): os.makedirs(os.path.dirname(p))
        preset_save(p,cfg)
    except Exception: pass
    settings=dict(cfg); settings['parameters']=[x.strip() for x in cfg['parameters'].replace('\n',',').split(',') if x.strip()]
    results=[]; ok=0; failed=0; cancelled=0; unsafe=False
    with forms.ProgressBar(title='Lora | Converting families ({value}/{max_value})',cancellable=True,step=1) as pb:
        for i,r in enumerate(fresh):
            if pb.cancelled or unsafe:
                cancelled+=1; results.append([r['key'],r['label'],r['name'],'Cancelled','','','Not processed; batch stopped']); continue
            try:
                # Never use a retained Solid after intervening project writes.
                e=doc.GetElement(r['uid'])
                if not engine.is_inplace(e): raise ValueError('Original no longer exists.')
                info=engine.analyze(doc,e)
                if info['bounds']!=r['info']['bounds'] or info['warnings']!=r['info']['warnings']:
                    raise ValueError('Source changed after preflight; reanalyze before converting.')
                origin=engine.origin_for(info,settings['origin'],point)
                status,path,newid,warnings=engine.convert(app,doc,info,settings,r['name'],r['template'],origin)
                results.append([r['key'],r['label'],r['name'],status,path,newid,'; '.join(warnings)]); ok+=1
            except Exception as exc:
                failed+=1; results.append([r['key'],r['label'],r['name'],'Failed','','',safe_text(exc)])
                script.get_logger().warning('In-Place conversion failed: %s',exc)
                if isinstance(exc,engine.ProjectStateUncertain): unsafe=True
            pb.update_progress(i+1,len(fresh))
    report=''
    if cfg['report']:
        try: report=write_report(out,results)
        except Exception as exc: report='Report failed: '+safe_text(exc)
    output=script.get_output()
    for row in results:
        output.print_md(u'**%s** | %s | %s' % (row[3],row[2],row[6]))
    alert('Completed: %d\nFailed: %d\nCancelled: %d\n\nReport: %s\nSee pyRevit output for each result. Exported files are not removed by Revit Undo.' % (ok,failed,cancelled,report or 'Disabled'),failed>0)
