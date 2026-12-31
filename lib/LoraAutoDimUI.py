# -*- coding: utf-8 -*-
"""Native modal WPF controls; no model changes, no CLR subclass or delayed API callbacks."""
import io
import os
import clr
# Same WPF assembly initialization as the other Lora dialogs.
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
from System.Windows.Markup import XamlReader
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Controls import CheckBox, Canvas, TextBlock
from System.Windows.Shapes import Line as WpfLine

import LoraAutoDim as H
import LoraAutoDimStudio as E


def window(path, uidoc):
    with io.open(path,'r',encoding='utf-8') as f:
        w=XamlReader.Parse(f.read())
    try: WindowInteropHelper(w).Owner=uidoc.Application.MainWindowHandle
    except Exception: pass
    return w


def selected(box):
    return str(box.SelectedItem) if box.SelectedItem is not None else ''


def checked(box):
    return bool(box.IsChecked)


def set_items(box, values):
    for value in values: box.Items.Add(value)
    if box.Items.Count: box.SelectedIndex=0


def check(panel,label,value=False,width=None):
    box=CheckBox()
    # Style resources are inherited when the control enters the visual tree.
    box.Content=label;box.IsChecked=value
    if width: box.Width=width
    panel.Children.Add(box)
    return box


def setup(directory,uidoc,view,rows,presets,last=None):
    w=window(os.path.join(directory,'StudioSetup.xaml'),uidoc)
    c=lambda name:w.FindName(name)
    result=[None]
    busy=[True]
    c('ViewText').Text='{}  |  1:{}  |  Setup - no model writes'.format(view.Name,view.Scale)
    source_boxes={};cat_boxes={};rule_boxes={}
    available={}
    for row in rows:
        counts=H.category_counts(row['elements'])
        label=row['label']
        if row['state']=='auto':
            label+='  ({} supported elements)'.format(sum(counts.get(k,0) for k in E.SUPPORTED))
        else:
            label+='  - '+row['note']
        box=check(c('SourcePanel'),label,row['key']=='host' or row['state']=='auto')
        box.IsEnabled=row['state']!='blocked'
        if not box.IsEnabled: box.IsChecked=False
        source_boxes[row['key']]=box
    # Start in architectural profile; a linked-only host can simply uncheck Host.
    default=last or {}
    set_items(c('ScopeBox'),['Active view','Pick elements','Pick enclosing area'])
    c('ScopeBox').SelectedIndex={'view':0,'picked':1,'area':2}.get(default.get('scope'),0)
    profiles=dict((name,{'rules':list(rules),'categories':list(cats)}) for name,rules,cats in E.PROFILE_RULES)
    for name,config in sorted(presets.items()):
        profiles['Saved: '+name]=config
    names=[p[0] for p in E.PROFILE_RULES]+sorted(k for k in profiles if k.startswith('Saved: '))
    if last:
        profiles['Last used']=last;names.insert(0,'Last used')
    set_items(c('ProfileBox'),names)
    for cat in E.CATEGORIES:
        cat_boxes[cat]=check(c('CategoryPanel'),cat,False,190)
    for key,label,required in E.RULES:
        rule_boxes[key]=check(c('RulePanel'),label,False)
    c('OffsetText').Text=str(default.get('offset',600))
    c('SpacingText').Text=str(default.get('spacing',250))
    c('PaperCheck').IsChecked=bool(default.get('paper',False))
    c('ReverseCheck').IsChecked=bool(default.get('reverse',False))
    c('AvoidCheck').IsChecked=bool(default.get('avoid',True))
    c('PresetName').Text=''

    def refresh_rules(*_):
        if busy[0]: return
        active=set(k for k,b in cat_boxes.items() if b.IsEnabled and checked(b))
        for key,label,required in E.RULES:
            b=rule_boxes[key]; b.IsEnabled=bool(active.intersection(required))
            if not b.IsEnabled:b.IsChecked=False

    def refresh_sources(*_):
        if busy[0]: return
        busy[0]=True
        selected_rows=[r for r in rows if checked(source_boxes[r['key']]) and source_boxes[r['key']].IsEnabled]
        unknown=any(r['state']=='manual' or (c('ScopeBox').SelectedIndex==1 and r['link'] is not None) for r in selected_rows)
        counts=H.category_counts([el for r in selected_rows for el in r['elements']])
        for cat,b in cat_boxes.items():
            known=counts.get(cat,0)
            b.Content='{} ({}){}'.format(cat,known,' + picks' if unknown and cat in E.SUPPORTED else '')
            b.IsEnabled=cat in E.SUPPORTED and (known>0 or unknown)
            if not b.IsEnabled: b.IsChecked=False
        c('ScanOnly').Text='Scan only: '+', '.join('{} ({})'.format(k,counts[k]) for k in E.CATEGORIES if k not in E.SUPPORTED and counts.get(k,0)) if any(counts.get(k,0) for k in E.CATEGORIES if k not in E.SUPPORTED) else 'Only supported, visible categories are enabled.'
        busy[0]=False; refresh_rules()

    def apply_profile(*_):
        if busy[0]: return
        name=selected(c('ProfileBox')); profile=profiles.get(name,{})
        busy[0]=True
        for k,b in cat_boxes.items(): b.IsChecked=b.IsEnabled and k in profile.get('categories',[])
        busy[0]=False;refresh_rules();busy[0]=True
        for k,b in rule_boxes.items(): b.IsChecked=b.IsEnabled and k in profile.get('rules',[])
        if 'offset' in profile:
            c('OffsetText').Text=str(profile['offset']);c('SpacingText').Text=str(profile['spacing'])
            c('PaperCheck').IsChecked=bool(profile.get('paper',False))
            c('ReverseCheck').IsChecked=bool(profile.get('reverse',False))
            c('AvoidCheck').IsChecked=bool(profile.get('avoid',True))
        if 'clear' in profile.get('rules',[]): c('ScopeBox').SelectedIndex=1
        busy[0]=False

    def select_all(value):
        busy[0]=True
        for b in cat_boxes.values(): b.IsChecked=value and b.IsEnabled
        busy[0]=False;refresh_rules()

    def paper_changed(*_):
        if busy[0]:return
        # Switch default units only when values are still the corresponding defaults.
        a,b=c('OffsetText'),c('SpacingText')
        if checked(c('PaperCheck')) and a.Text in ('600','600.0') and b.Text in ('250','250.0'):
            a.Text='6';b.Text='2.5'
        elif not checked(c('PaperCheck')) and a.Text in ('6','6.0') and b.Text=='2.5':
            a.Text='600';b.Text='250'

    def accept(*_):
        try:
            data={'sources':[k for k,b in source_boxes.items() if b.IsEnabled and checked(b)],
                  'categories':[k for k,b in cat_boxes.items() if b.IsEnabled and checked(b)],
                  'rules':[k for k,b in rule_boxes.items() if b.IsEnabled and checked(b)],
                  'scope':['view','picked','area'][c('ScopeBox').SelectedIndex],
                  'offset':str(c('OffsetText').Text),'spacing':str(c('SpacingText').Text),
                  'paper':checked(c('PaperCheck')),'reverse':checked(c('ReverseCheck')),
                  'avoid':checked(c('AvoidCheck')),'preset_name':str(c('PresetName').Text).strip(),
                  'profile':selected(c('ProfileBox'))}
            data=E.validate_settings(data,view.Scale)
            if len(data['preset_name'])>60:raise ValueError('Preset name must be 60 characters or fewer.')
            result[0]=data;w.Close()
        except Exception as ex: c('Status').Text=str(ex)

    def audit(*_):
        result[0]={'action':'audit'};w.Close()
    def cancel(*_):w.Close()
    for b in source_boxes.values(): b.Checked+=refresh_sources;b.Unchecked+=refresh_sources
    for b in cat_boxes.values(): b.Checked+=refresh_rules;b.Unchecked+=refresh_rules
    c('ProfileBox').SelectionChanged+=apply_profile
    c('ScopeBox').SelectionChanged+=refresh_sources
    c('AllCats').Click+=lambda *_:select_all(True)
    c('ClearCats').Click+=lambda *_:select_all(False)
    c('PaperCheck').Checked+=paper_changed;c('PaperCheck').Unchecked+=paper_changed
    c('NextButton').Click+=accept;c('AuditButton').Click+=audit;c('CancelButton').Click+=cancel
    busy[0]=False;refresh_sources();apply_profile()
    # Back-to-setup keeps the source selection for this command only.
    if last and 'sources' in last:
        busy[0]=True
        for key,b in source_boxes.items():b.IsChecked=b.IsEnabled and key in last['sources']
        busy[0]=False;refresh_sources();apply_profile()
    w.ShowDialog()
    return result[0]


def review(directory,uidoc,doc,view,items,types,notes):
    w=window(os.path.join(directory,'StudioReview.xaml'),uidoc)
    c=lambda name:w.FindName(name)
    result=[None];busy=[False]; boxes=[]; duplicate=[set()]; scan_notes=[[]]; scan_blocked=[False]
    c('ViewText').Text='{}  |  {} planned dimension lines; choose type and approved proposals'.format(view.Name,len(items))
    labels=sorted(types,key=lambda x:x.lower());set_items(c('TypeBox'),labels)
    for label in labels:
        if 'architect' in label.lower() or 'linear' in label.lower():
            c('TypeBox').SelectedItem=label;break
    for item in items:
        b=check(c('ProposalPanel'),'{} | {}'.format(item['rule'],item['owner']),True)
        boxes.append(b)

    def chosen_items():
        return [item for item,b in zip(items,boxes) if b.IsEnabled and checked(b)]

    def render(*_):
        if busy[0]:return
        # Update state even before the canvas is measured.
        c('Status').Text='{} selected | {} duplicate proposals blocked'.format(len(chosen_items()),len(duplicate[0]))
        c('CreateButton').IsEnabled=bool(chosen_items()) and not scan_blocked[0]
        canvas=c('Drawing');canvas.Children.Clear()
        width,height=float(canvas.ActualWidth),float(canvas.ActualHeight)
        if width<40 or height<40:return
        try:
            right,up=view.RightDirection,view.UpDirection
            lines=[[(p.DotProduct(right),p.DotProduct(up)) for p in (item['line'].GetEndPoint(0),item['line'].GetEndPoint(1))] for item in items]
        except Exception:return
        pts=[p for line in lines for p in line]
        if not pts:return
        minx,maxx=min(p[0] for p in pts),max(p[0] for p in pts)
        miny,maxy=min(p[1] for p in pts),max(p[1] for p in pts)
        zoom=min((width-30)/max(maxx-minx,0.01),(height-30)/max(maxy-miny,0.01))
        def draw(a,b,brush,thickness):
            line=WpfLine();line.X1=15+(a[0]-minx)*zoom;line.X2=15+(b[0]-minx)*zoom
            line.Y1=height-15-(a[1]-miny)*zoom;line.Y2=height-15-(b[1]-miny)*zoom
            line.Stroke=brush;line.StrokeThickness=thickness;canvas.Children.Add(line)
        for coords,box in zip(lines,boxes):
            draw(coords[0],coords[1],w.FindResource('SelectedDimensionBrush') if box.IsEnabled and checked(box) else w.FindResource('ExcludedDimensionBrush'),2 if box.IsEnabled and checked(box) else 1)

    def type_changed(*_):
        if busy[0]:return
        lbl=selected(c('TypeBox'))
        if lbl not in types:return
        busy[0]=True
        typ=types[lbl]
        keys,scan=H.existing_dimension_keys(doc,view,typ)
        duplicate[0]=set(i for i,item in enumerate(items) if item['key'] in keys)
        scan_blocked[0]=any(n.startswith('Could not scan existing dimensions') for n in scan)
        for i,b in enumerate(boxes):
            was_enabled=b.IsEnabled
            b.IsEnabled=i not in duplicate[0]
            if not b.IsEnabled:b.IsChecked=False
            elif not was_enabled:b.IsChecked=True
        # Type sample is intentionally schematic, with actual host parameter when exposed.
        info='Selected host linear type: '+lbl
        text_mm=2.5
        try:
            import Autodesk.Revit.DB as DB
            p=typ.get_Parameter(DB.BuiltInParameter.TEXT_SIZE)
            if p is not None:
                text_mm=p.AsDouble()*H.MM_PER_FOOT
                info+='  |  Text height {:.2f} mm'.format(text_mm)
        except Exception:pass
        c('TypeInfo').Text=info+'  |  Sample uses generic ticks; not an exact Revit rendering.'
        sample=c('SampleLabel');sample.FontSize=max(9,min(24,text_mm*4.5))
        c('Notes').Text='\n'.join(list(notes[:100])+scan)
        scan_notes[0]=scan
        busy[0]=False;render()
    def choose_all(value):
        busy[0]=True
        for b in boxes:b.IsChecked=value and b.IsEnabled
        busy[0]=False;render()
    def create(*_):
        picked=chosen_items()
        if picked and not scan_blocked[0] and selected(c('TypeBox')) in types:
            result[0]={'items':picked,'type':types[selected(c('TypeBox'))],'label':selected(c('TypeBox')),'notes':scan_notes[0]}
            w.Close()
    def back(*_):result[0]={'action':'back'};w.Close()
    def cancel(*_):w.Close()
    for b in boxes:b.Checked+=render;b.Unchecked+=render
    c('TypeBox').SelectionChanged+=type_changed
    c('Drawing').SizeChanged+=render
    c('AllButton').Click+=lambda *_:choose_all(True);c('NoneButton').Click+=lambda *_:choose_all(False)
    c('CreateButton').Click+=create;c('BackButton').Click+=back;c('CancelButton').Click+=cancel
    type_changed();w.ShowDialog()
    return result[0]
