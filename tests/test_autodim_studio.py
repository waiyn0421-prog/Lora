"""Offline mock execution of the actual Auto Dim command, not a Revit runtime test."""
import math
import runpy
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMAND = ROOT / 'Lora.tab/Documentation.panel/Auto Dim.pushbutton/script.py'

class Id:
    def __init__(self, v): self.Value = v
    @property
    def IntegerValue(self): return self.Value

class XYZ:
    def __init__(self,x,y,z): self.X,self.Y,self.Z=x,y,z
    def __sub__(self,o): return XYZ(self.X-o.X,self.Y-o.Y,self.Z-o.Z)
    def DotProduct(self,o): return self.X*o.X+self.Y*o.Y+self.Z*o.Z
    def GetLength(self): return math.sqrt(self.DotProduct(self))
    def Normalize(self):
        l=self.GetLength(); return XYZ(self.X/l,self.Y/l,self.Z/l)

class Transform:
    BasisZ=XYZ(0,0,1)
    def __init__(self,dx=0,dy=0,dz=0,rotate=False): self.dx,self.dy,self.dz,self.rotate=dx,dy,dz,rotate
    BasisX=XYZ(1,0,0);BasisY=XYZ(0,1,0)
    def OfPoint(self,p):
        x,y=(-p.Y,p.X) if self.rotate else (p.X,p.Y)
        return XYZ(x+self.dx,y+self.dy,p.Z+self.dz)
    def OfVector(self,p):
        x,y=(-p.Y,p.X) if self.rotate else (p.X,p.Y)
        return XYZ(x,y,p.Z)

class Line:
    def __init__(self,a,b): self.a,self.b=a,b
    @staticmethod
    def CreateBound(a,b): return Line(a,b)
    def GetEndPoint(self,i): return [self.a,self.b][i]
    def GetType(self): return types.SimpleNamespace(Name='Line')

class Ref:
    parse_wrong=False
    def __init__(self,element,stable=None,linked=-1):
        if stable is None: element=element.Id.Value;stable='{}:DATUM'.format(element)
        self.ElementId=Id(element); self.LinkedElementId=Id(linked); self.stable=stable
    def ConvertToStableRepresentation(self,doc): return self.stable
    def CreateLinkReference(self,link):
        return Ref(link.Id.Value, 'link{}:RVTLINK/type:{}'.format(link.Id.Value,self.stable),self.ElementId.Value)
    @staticmethod
    def ParseFromStableRepresentation(doc,stable):
        parts=stable.split(':')
        return Ref(int(parts[0][4:]),stable,int(parts[3])+int(Ref.parse_wrong))

class Face:
    def __init__(self,orig,normal,ref): self.Origin,self.FaceNormal,self.Reference=orig,normal,ref

class Wall:
    def __init__(self,doc,eid=10,insert=11):
        self.Id=Id(eid); self.Document=doc; self.Category=types.SimpleNamespace(Id=Id(1))
        self.Location=types.SimpleNamespace(Curve=Line(XYZ(0,0,0),XYZ(10,0,0)))
        self.insert=Id(insert)
    def FindInserts(self,*args): return [self.insert]
    def get_Geometry(self,opts):
        if hasattr(opts,'View'): assert opts.View.Document is self.Document
        assert opts.ComputeReferences
        a,b=self.Location.Curve.a,self.Location.Curve.b
        items=[(a,XYZ(-1,0,0)),(b,XYZ(1,0,0)),
               (XYZ(a.X,a.Y-.5,a.Z),XYZ(0,-1,0)),(XYZ(a.X,a.Y+.5,a.Z),XYZ(0,1,0))]
        faces=[Face(o,n,Ref(self.Id.Value,'{}:{}:SURFACE'.format(self.Id.Value,i))) for i,(o,n) in enumerate(items)]
        return [types.SimpleNamespace(Faces=faces,Volume=10)]
    def get_BoundingBox(self,view): return None

class Opening:
    def __init__(self,doc,eid=11):
        self.Id=Id(eid); self.Document=doc; self.Category=types.SimpleNamespace(Id=Id(2))
        self.Location=types.SimpleNamespace(Point=XYZ(5,0,0)); self.complete=True
    def GetReferenceByName(self,name):
        if name=='Right' and not self.complete: return None
        return Ref(self.Id.Value,'{}:{}:SURFACE'.format(self.Id.Value,name))
    def GetReferences(self,kind): return []
    def get_BoundingBox(self,view): return None

class LinkType:
    def __init__(self,eid,name='Architectural.rvt',nested=False):
        self.Id=Id(eid);self.Name=name;self.IsNestedLink=nested
    def GetParentId(self):return Id(301 if self.IsNestedLink else -1)

class Link:
    def __init__(self,host,linked,eid,transform):
        self.Document=host; self.linked=linked; self.Id=Id(eid); self.Name='Architectural.rvt : instance {}'.format(eid); self.transform=transform
        self.Category=None;self.type_id=301;self.hidden=False
    def GetTypeId(self):return Id(self.type_id)
    def IsHidden(self,view):return self.hidden
    def GetLinkDocument(self): return self.linked
    def GetTotalTransform(self): return self.transform

class DimensionType:
    StyleType='Linear'; Name='Linear 2.5mm'; Id=Id(200)
    def GetType(self): return types.SimpleNamespace(Name='DimensionType')

class Dimension:
    def __init__(self,refs): self.References=refs; self.Category=None;self.Id=Id(1000+id(self)%1000000)
    def GetType(self): return types.SimpleNamespace(Name='Dimension')
    def GetTypeId(self): return Id(200)

class ExistingDimension(Dimension):
    def __init__(self,eid,y,length=10,pinned=False,locked=False,segments=1):
        Dimension.__init__(self,[Ref(eid+5000,'{}:1:SURFACE'.format(eid+5000)),Ref(eid+5000,'{}:2:SURFACE'.format(eid+5000))])
        self.Id=Id(eid);self.OwnerViewId=Id(77);self.Pinned=pinned;self.GroupId=Id(-1)
        self.IsLocked=locked;self.AreSegmentsEqual=False;self.AreReferencesAvailable=True
        self.Origin=XYZ(length/2,y,7);self.Value=length;self.NumberOfSegments=segments
        self.Curve=types.SimpleNamespace(Direction=XYZ(1,0,0),GetType=lambda:types.SimpleNamespace(Name='Line'))
        self.Segments=[] if segments==1 else [types.SimpleNamespace(Origin=XYZ(length*(i+.5)/segments,y,7),Value=length/segments,IsLocked=locked) for i in range(segments)]
    def translated(self,delta):
        item=ExistingDimension(self.Id.Value,self.Origin.Y+delta.Y,self.Value,self.Pinned,self.IsLocked,self.NumberOfSegments)
        item.References=self.References
        return item

class Grid:
    def __init__(self,doc,eid,y):
        self.Document=doc;self.Id=Id(eid);self.Category=types.SimpleNamespace(Id=Id(6))
        self.Curve=Line(XYZ(0,y,0),XYZ(10,y,0))
    def get_BoundingBox(self,view):return None

class Column:
    def __init__(self,doc,eid):
        self.Document=doc;self.Id=Id(eid);self.Category=types.SimpleNamespace(Id=Id(4))
        self.Location=types.SimpleNamespace(Point=XYZ(2,4,0))
    def GetTransform(self):return Transform()
    def get_BoundingBox(self,view):return types.SimpleNamespace(Min=XYZ(1,3,0),Max=XYZ(3,5,10),Transform=Transform())
    def GetReferences(self,kind):return [Ref(self.Id.Value,'{}:{}:SURFACE'.format(self.Id.Value,kind))]

class ReferenceArray(list):
    @property
    def Size(self): return len(self)
    def Append(self,ref): self.append(ref)

class Doc:
    def __init__(self,version=2024):
        self.Application=types.SimpleNamespace(VersionNumber=str(version))
        self.elements=[]; self.link_views={}; self.calls=[]; self.fail=False; self.commit_fail=False
        self.IsFamilyDocument=False;self.IsReadOnly=False;self.IsModifiable=False;self.raw_only=False;self.raw_attempts=0
        self.ActiveView=types.SimpleNamespace(Id=Id(77),Document=self,ViewType='FloorPlan',Name='Level 1',
                                              CropBoxActive=False,GenLevel=types.SimpleNamespace(ProjectElevation=7),IsTemplate=False,Scale=100,RightDirection=XYZ(1,0,0),UpDirection=XYZ(0,1,0))
        self.Create=types.SimpleNamespace(NewDimension=self.create)
    def Equals(self,o): return self is o
    def GetElement(self,eid):
        return next((e for e in self.elements if hasattr(e,'Id') and e.Id.Value==eid.Value),None)
    def create(self,view,line,refs,dim_type):
        if self.fail: raise ValueError('Native creation rejected')
        assert dim_type is not None and view is self.ActiveView
        for ref in refs:
            if ref.LinkedElementId.Value>=0:
                assert ref.stable.startswith('link')
                if self.raw_only:
                    if ':0:RVTLINK:' in ref.stable:raise ValueError('Simulated native normalized reference rejection')
                    assert 'RVTLINK/' in ref.stable;self.raw_attempts+=1
                else:assert ':0:RVTLINK:' in ref.stable
                assert self.GetElement(ref.ElementId).GetLinkDocument().GetElement(ref.LinkedElementId)
        self.calls.append((line,list(refs)))
        result=Dimension(list(refs)); self.elements.append(result); return result

class Collector:
    def __init__(self,doc,*args):
        self.doc=doc; self.args=args; self.items=list(doc.elements)
        if len(args)==2:
            assert int(doc.Application.VersionNumber)>=2024
            self.items=list(doc.link_views[args[1].Value])
    def WhereElementIsNotElementType(self): self.items=[e for e in self.items if not isinstance(e,(DimensionType,LinkType))]; return self
    def WhereElementIsElementType(self): self.items=[e for e in self.items if isinstance(e,(DimensionType,LinkType))]; return self
    def OfClass(self,cls): self.items=[e for e in self.items if isinstance(e,cls)]; return self
    def ToElements(self): return self.items

class Tx:
    def __init__(self,doc,*args): self.doc=doc; self.state='New'; self.outer=bool(args)
    def Start(self):
        self.state='Started'; self.old=list(self.doc.elements); self.oldcalls=list(self.doc.calls); return self.state
    def Commit(self):
        if self.outer and self.doc.commit_fail:
            self.RollBack(); return self.state
        self.state='Committed'; return self.state
    def GetStatus(self): return self.state
    def RollBack(self):
        self.doc.elements[:]=self.old; self.doc.calls[:]=self.oldcalls; self.state='RolledBack'; return self.state

class Exit(Exception): pass
class Canceled(Exception): pass

class Harness:
    def __init__(self,version=2024,host=False,links=1,profile='Architectural - Interior / working'):
        self.doc=Doc(version); self.doc.elements.append(DimensionType())
        if links:self.doc.elements.append(LinkType(301))
        self.linked=Doc(version); self.linked.elements.extend([Wall(self.linked),Opening(self.linked)])
        self.links=[]; self.dialogs=[]; self.alerts=[]; self.profile=profile; self.host=host; self.manual=True
        self.review=True; self.style=True; self.picks=[]; self.pick_calls=0
        if host: self.doc.elements.extend([Wall(self.doc),Opening(self.doc)])
        for i in range(links):
            link=Link(self.doc,self.linked,100+i,Transform(100+50*i,200,30,True))
            self.links.append(link);self.doc.elements.append(link)
            self.doc.link_views[link.Id.Value]=self.linked.elements[:]
            self.picks.extend([Ref(link.Id.Value,'pick',10),Ref(link.Id.Value,'pick',11)])
    def select(self,options,**kw):
        title=kw['title']; self.dialogs.append(title)
        if 'Sources' in title:
            return [o for o in options if (o=='Host model' and self.host) or (o!='Host model' and not o.startswith('Host model ('))]
        if 'Profile' in title: return self.profile
        if 'Final dimension type' in title: return options[0] if self.style else None
        if 'Review - check' in title: return options
        raise AssertionError(title)
    def alert(self,message,**kw):
        self.dialogs.append(kw['title']); self.alerts.append(message)
        if 'Create selected?' in message:return self.review
        return True
    def pick(self,*args):
        self.pick_calls+=1
        if not self.manual:raise Canceled()
        return self.picks
    def run(self):
        module=types.ModuleType('Autodesk.Revit.DB')
        categories=['Walls','Doors','Windows','StructuralColumns','StructuralFraming','Grids','Stairs','Floors']
        attrs=dict(FilteredElementCollector=Collector,BuiltInCategory=types.SimpleNamespace(**{'OST_'+k:i+1 for i,k in enumerate(categories)}),
                   BuiltInParameter=types.SimpleNamespace(ALL_MODEL_TYPE_NAME=0),DimensionType=DimensionType,Dimension=Dimension,
                   Wall=Wall,Options=type('Options',(),{}),PlanarFace=Face,XYZ=XYZ,Line=Line,ReferenceArray=ReferenceArray,
                   ViewType=types.SimpleNamespace(FloorPlan='FloorPlan',CeilingPlan='CeilingPlan',EngineeringPlan='EngineeringPlan'),
                   RevitLinkInstance=Link,RevitLinkType=LinkType,Reference=Ref,FamilyInstanceReferenceType=types.SimpleNamespace(Left='Left',Right='Right',Front='Front',Back='Back'),
                   ViewDetailLevel=types.SimpleNamespace(Fine='Fine'),Transaction=Tx,SubTransaction=Tx,
                   TransactionStatus=types.SimpleNamespace(Started='Started',Committed='Committed',RolledBack='RolledBack'))
        for k,v in attrs.items(): setattr(module,k,v)
        auto=types.ModuleType('Autodesk'); rev=types.ModuleType('Autodesk.Revit'); auto.Revit=rev;rev.DB=module
        ui=types.ModuleType('Autodesk.Revit.UI'); selection=types.ModuleType('Autodesk.Revit.UI.Selection')
        selection.ObjectType=types.SimpleNamespace(LinkedElement='LinkedElement',Element='Element')
        selection.PickBoxStyle=types.SimpleNamespace(Enclosing='Enclosing')
        exc=types.ModuleType('Autodesk.Revit.Exceptions');exc.OperationCanceledException=Canceled
        rev.UI=ui;ui.Selection=selection;rev.Exceptions=exc
        py=types.ModuleType('pyrevit')
        py.revit=types.SimpleNamespace(doc=self.doc,uidoc=types.SimpleNamespace(Selection=types.SimpleNamespace(PickObjects=self.pick,GetElementIds=lambda:[])))
        py.forms=types.SimpleNamespace(SelectFromList=types.SimpleNamespace(show=self.select),alert=self.alert)
        py.script=types.SimpleNamespace(exit=lambda:(_ for _ in ()).throw(Exit()),get_logger=lambda:types.SimpleNamespace(exception=lambda *a:None))
        for name,obj in [('Autodesk',auto),('Autodesk.Revit',rev),('Autodesk.Revit.DB',module),('Autodesk.Revit.UI',ui),
                         ('Autodesk.Revit.UI.Selection',selection),('Autodesk.Revit.Exceptions',exc),('pyrevit',py)]:
            sys.modules[name]=obj
        try: runpy.run_path(str(COMMAND))
        except Exit: pass
        return self
    @property
    def helper(self): return sys.modules['LoraAutoDim']

class Tests(unittest.TestCase):
    def test_host_only(self):
        h=Harness(host=True,links=0).run()
        self.assertEqual(len(h.doc.calls),3)
        self.assertNotIn('Lora Auto Dim | Model sources',h.dialogs)
        self.assertTrue(all(r.LinkedElementId.Value==-1 for _,refs in h.doc.calls for r in refs))
    def test_link_only_rotated_shifted_and_openings(self):
        h=Harness().run()
        self.assertEqual(len(h.doc.calls),3)
        line,refs=h.doc.calls[0]
        self.assertAlmostEqual(line.a.Y,200); self.assertAlmostEqual(line.b.Y,210)
        self.assertAlmostEqual(line.a.X,100-850/304.8)
        self.assertEqual(line.a.Z,7)
        self.assertEqual([r.LinkedElementId.Value for r in h.doc.calls[2][1]],[10,11,11,10])
        self.assertTrue(all(r.ElementId.Value==100 for _,refs in h.doc.calls for r in refs))
        self.assertEqual(len(h.linked.elements),2)
    def test_host_and_two_instances_no_id_collision(self):
        h=Harness(host=True,links=2).run()
        self.assertEqual(len(h.doc.calls),9)
        self.assertEqual(set(r.ElementId.Value for _,refs in h.doc.calls for r in refs),{10,11,100,101})
    def test_2023_explicit_pick(self):
        h=Harness(version=2023).run()
        self.assertEqual(len(h.doc.calls),3)
        self.assertEqual(h.pick_calls,1)
    def test_2023_declined(self):
        h=Harness(version=2023);h.manual=False;h.run()
        self.assertFalse(h.doc.calls)
        self.assertEqual(h.pick_calls,1)
    def test_opening_hidden(self):
        h=Harness();h.doc.link_views[100]=h.linked.elements[:1];h.run()
        self.assertEqual(len(h.doc.calls),2)
    def test_missing_opening_pair(self):
        h=Harness();h.linked.elements[1].complete=False;h.run()
        self.assertEqual(len(h.doc.calls),2)
        self.assertIn('complete Left/Right',h.alerts[-1])
    def test_unloaded(self):
        h=Harness();h.links[0].linked=None;h.run()
        self.assertFalse(h.doc.calls)
    def test_duplicate_rerun(self):
        h=Harness().run();h.run()
        self.assertEqual(len(h.doc.calls),3);self.assertIn('No new proposals',h.alerts[-1])
    def test_type_is_last_setup(self):
        h=Harness().run()
        self.assertLess(h.dialogs.index('Lora | Auto Dim Studio | Profile'),h.dialogs.index('Lora | Auto Dim Studio | Final dimension type'))
        self.assertLess(h.dialogs.index('Lora | Auto Dim Studio | Final dimension type'),h.dialogs.index('Lora | Auto Dim Studio | Review - check desired proposals'))
    def test_review_cancel_no_write(self):
        h=Harness();h.review=False;h.run();self.assertFalse(h.doc.calls)
    def test_reference_conversion_parse_identity_guard(self):
        h=Harness().run(); Ref.parse_wrong=True
        try:
            ref=h.helper.to_host_reference(h.doc,Ref(10,'10:1:SURFACE'),h.links[0])
            self.assertIn('RVTLINK/',ref.stable)
            self.assertEqual(ref.LinkedElementId.Value,10)
        finally: Ref.parse_wrong=False
    def test_failure_not_counted(self):
        h=Harness();h.doc.fail=True;h.run()
        self.assertIn('Committed dimensions: 0',h.alerts[-1]);self.assertIn('Creation failures: 3',h.alerts[-1])
    def test_outer_rollback_not_success(self):
        h=Harness();h.doc.commit_fail=True;h.run()
        self.assertFalse(h.doc.calls);self.assertIn('did not commit',h.alerts[-1])
    def test_manual_wrong_link_not_accepted(self):
        h=Harness(version=2023);h.picks=[Ref(999,'pick',10)];h.run()
        self.assertFalse(h.doc.calls)
    def test_thickness_only(self):
        h=Harness(profile='Wall thickness').run();self.assertEqual(len(h.doc.calls),1)
    def test_2025_and_2026_mock_paths(self):
        for version in (2025,2026):
            with self.subTest(version=version):
                h=Harness(version=version).run()
                self.assertEqual(len(h.doc.calls),3)
                self.assertEqual(h.pick_calls,0)
    def test_collector_failure_falls_back_to_picks(self):
        h=Harness();del h.doc.link_views[100];h.run()
        self.assertEqual(len(h.doc.calls),3)
        self.assertIn('Automatic scan unavailable',h.alerts[-1])
    def test_cancel_dimension_type_no_write(self):
        h=Harness();h.style=False;h.run()
        self.assertFalse(h.doc.calls)
    def test_canonical_and_raw_link_key_same(self):
        h=Harness().run()
        raw=[Ref(100,'link100:RVTLINK/type:10:0:SURFACE',10),
             Ref(100,'link100:0:RVTLINK/type:10:1:SURFACE',10)]
        canonical=[Ref(100,'link100:0:RVTLINK:10:0:SURFACE',10),
                   Ref(100,'link100:0:RVTLINK:10:1:SURFACE',10)]
        self.assertEqual(h.helper.reference_key(h.doc,raw),h.helper.reference_key(h.doc,canonical))
        self.assertEqual(h.helper.normalize_link_stable('10:1:SURFACE'),'10:1:SURFACE')
    def test_no_linear_type_no_write(self):
        h=Harness();h.doc.elements.remove(h.doc.elements[0]);h.run()
        self.assertFalse(h.doc.calls);self.assertIn('No host linear',h.alerts[-1])
    def test_crop_rejects_outside(self):
        h=Harness().run()
        class Box:
            Transform=Transform()
            Min=XYZ(-1,-1,-1);Max=XYZ(1,1,1)
        crop=Box();crop.Transform=types.SimpleNamespace(Inverse=Transform())
        view=types.SimpleNamespace(CropBoxActive=True,CropBox=crop)
        el=types.SimpleNamespace(get_BoundingBox=lambda _:Box())
        self.assertFalse(h.helper.intersects_view_crop(el,view,Transform(100,100)))
        self.assertTrue(h.helper.intersects_view_crop(el,view,Transform()))

    def test_browser_group_combines_repeated_root_placements(self):
        h=Harness(links=2).run()
        engine=sys.modules['LoraAutoDimStudio']
        groups=engine.source_groups(engine.scan_sources(h.doc,h.doc.ActiveView))
        self.assertEqual(len(groups),2)
        self.assertEqual(groups[1]['label'],'Architectural.rvt (2 placements)')
        self.assertEqual(groups[1]['keys'],['100','101'])
        self.assertEqual(len(h.doc.calls),6)

    def test_nested_type_never_listed_or_dimensioned(self):
        h=Harness(links=2)
        h.doc.elements.append(LinkType(302,'Nested Structure.rvt',True))
        h.links[1].type_id=302
        h.run()
        engine=sys.modules['LoraAutoDimStudio']
        groups=engine.source_groups(engine.scan_sources(h.doc,h.doc.ActiveView))
        self.assertEqual([g['name'] for g in groups],['Host model','Architectural.rvt'])
        self.assertEqual(groups[1]['keys'],['100'])
        self.assertEqual(len(h.doc.calls),3)
        self.assertTrue(all(r.ElementId.Value==100 for _,refs in h.doc.calls for r in refs))

    def test_same_filename_separate_root_type_remains_selectable(self):
        h=Harness(links=2)
        h.doc.elements.append(LinkType(302,'Architectural.rvt',False))
        h.links[1].type_id=302
        h.run()
        engine=sys.modules['LoraAutoDimStudio']
        groups=engine.source_groups(engine.scan_sources(h.doc,h.doc.ActiveView))
        self.assertNotEqual(groups[1]['label'],groups[2]['label'])
        self.assertEqual([g['keys'] for g in groups[1:]],[['100'],['101']])

    def test_hidden_and_unplaced_root_groups_disabled(self):
        h=Harness(links=2)
        h.doc.elements.extend([LinkType(302,'Hidden.rvt'),LinkType(303,'Unplaced.rvt')])
        h.links[1].type_id=302
        h.links[1].hidden=True
        h.run()
        engine=sys.modules['LoraAutoDimStudio']
        groups={g['name']:g for g in engine.source_groups(engine.scan_sources(h.doc,h.doc.ActiveView))}
        self.assertFalse(groups['Hidden.rvt']['enabled'])
        self.assertFalse(groups['Unplaced.rvt']['enabled'])
        self.assertEqual(groups['Hidden.rvt']['keys'],[])
        self.assertEqual(len(h.doc.calls),3)

    def test_root_group_skips_only_unavailable_placement(self):
        h=Harness(links=2)
        h.links[1].hidden=True
        h.run()
        engine=sys.modules['LoraAutoDimStudio']
        group=engine.source_groups(engine.scan_sources(h.doc,h.doc.ActiveView))[1]
        self.assertEqual(group['keys'],['100'])
        self.assertIn('unavailable placements skipped',group['label'])
        self.assertEqual(len(h.doc.calls),3)

    def test_group_manual_picks_still_separate_by_instance(self):
        h=Harness(version=2023,links=2).run()
        self.assertEqual(h.pick_calls,1)
        self.assertEqual(len(h.doc.calls),6)
        engine=sys.modules['LoraAutoDimStudio']
        group=engine.source_groups(engine.scan_sources(h.doc,h.doc.ActiveView))[1]
        self.assertIn('explicit element picks needed',group['label'])
        self.assertEqual(group['keys'],['100','101'])

    def test_selection_of_one_main_file_not_other_root(self):
        h=Harness(links=2)
        h.doc.elements.append(LinkType(302,'Structure.rvt'))
        h.links[1].type_id=302
        original_select=h.select
        def select(options,**kw):
            if 'Sources' in kw['title']:
                return [o for o in options if o.startswith('Structure.rvt')]
            return original_select(options,**kw)
        h.select=select
        h.run()
        self.assertEqual(len(h.doc.calls),3)
        self.assertTrue(all(r.ElementId.Value==101 for _,refs in h.doc.calls for r in refs))

    def test_unresolved_ancestry_is_not_a_selectable_source(self):
        h=Harness(links=1)
        h.links[0].type_id=999
        h.run()
        engine=sys.modules['LoraAutoDimStudio']
        groups=engine.source_groups(engine.scan_sources(h.doc,h.doc.ActiveView))
        self.assertFalse(any('100' in g['keys'] for g in groups))
        self.assertFalse(h.doc.calls)

class Advanced(unittest.TestCase):
    def setUp(self):
        self.h=Harness(host=True,links=1).run()
        self.E=sys.modules['LoraAutoDimStudio']
        self.H=self.h.helper
        self.doc=self.h.doc;self.view=self.doc.ActiveView
    def settings(self,rules,cats,sources=('host','100'),scope='picked',**extra):
        d=dict(sources=list(sources),scope=scope,rules=list(rules),categories=list(cats),
               offset=600,spacing=250,paper=False,reverse=False,avoid=False)
        d.update(extra)
        return self.E.validate_settings(d,100)
    def row(self,key,doc,els,link=None,transform=None):
        return dict(key=key,label=key,doc=doc,elements=els,link=link,transform=transform,state='auto',note='')
    def test_two_walls_cross_source_clear_width(self):
        a=Wall(self.doc,21);b=Wall(self.h.linked,22)
        self.doc.elements.append(a);self.h.linked.elements.append(b)
        link=self.h.links[0];link.transform=Transform(0,8,0)
        rows=[self.row('host',self.doc,[a]),self.row('100',self.h.linked,[b],link,link.transform)]
        items,notes=self.E.build_proposals(self.doc,self.view,rows,self.settings(['clear'],['Walls']))
        self.assertEqual(len(items),1,notes)
        self.assertAlmostEqual(items[0]['line'].a.Y,.5)
        self.assertAlmostEqual(items[0]['line'].b.Y,7.5)
        self.assertEqual([r.ElementId.Value for r in items[0]['refs']],[21,100])
    def test_parallel_wall_extent(self):
        a=Wall(self.doc,21);b=Wall(self.doc,22)
        b.Location.Curve=Line(XYZ(0,8,0),XYZ(10,8,0))
        items,notes=self.E.build_proposals(self.doc,self.view,[self.row('host',self.doc,[a,b])],self.settings(['extent'],['Walls']))
        self.assertEqual(len(items),1,notes)
        self.assertAlmostEqual(items[0]['line'].a.Y,-.5);self.assertAlmostEqual(items[0]['line'].b.Y,8.5)
    def test_reject_three_clear_walls(self):
        walls=[Wall(self.doc,i) for i in (21,22,23)]
        items,notes=self.E.build_proposals(self.doc,self.view,[self.row('host',self.doc,walls)],self.settings(['clear'],['Walls']))
        self.assertFalse(items);self.assertIn('exactly two',' '.join(notes))
    def test_touching_clear_walls_rejected(self):
        walls=[Wall(self.doc,i) for i in (21,22)]
        walls[1].Location.Curve=Line(XYZ(0,1,0),XYZ(10,1,0))
        items,notes=self.E.build_proposals(self.doc,self.view,[self.row('host',self.doc,walls)],self.settings(['clear'],['Walls']))
        self.assertFalse(items);self.assertIn('overlap or touch',' '.join(notes))
    def test_grid_chain_same_source(self):
        grids=[Grid(self.doc,i,y) for i,y in [(31,0),(32,8),(33,8),(34,15)]]
        items,notes=self.E.build_proposals(self.doc,self.view,[self.row('host',self.doc,grids)],self.settings(['grid'],['Grids']))
        self.assertEqual(len(items),1,notes);self.assertEqual(len(items[0]['refs']),3)
        self.assertAlmostEqual(items[0]['line'].b.Y-items[0]['line'].a.Y,15)
    def test_grid_chain_link_source(self):
        grids=[Grid(self.h.linked,i,y) for i,y in [(31,0),(32,8)]]
        self.h.linked.elements.extend(grids)
        link=self.h.links[0]
        items,notes=self.E.build_proposals(self.doc,self.view,[self.row('100',self.h.linked,grids,link,link.transform)],
                                          self.settings(['grid'],['Grids']))
        self.assertEqual(len(items),1,notes)
        self.assertEqual(set(r.ElementId.Value for r in items[0]['refs']),{100})
    def test_column_reference_planes(self):
        col=Column(self.doc,31)
        items,notes=self.E.build_proposals(self.doc,self.view,[self.row('host',self.doc,[col])],self.settings(['column_size'],['Structural Columns']))
        self.assertEqual(len(items),2,notes)
        self.assertTrue(all(len(i['refs'])==2 for i in items))
    def test_opening_width_independent(self):
        wall,opening=self.h.linked.elements[:2];link=self.h.links[0]
        items,notes=self.E.build_proposals(self.doc,self.view,[self.row('100',self.h.linked,[wall,opening],link,link.transform)],self.settings(['opening_width'],['Doors']))
        self.assertEqual(len(items),1,notes)
        self.assertEqual([r.LinkedElementId.Value for r in items[0]['refs']],[11,11])
    def test_window_category_not_selected(self):
        wall,opening=self.h.linked.elements[:2];opening.Category.Id=Id(3);link=self.h.links[0]
        items,notes=self.E.build_proposals(self.doc,self.view,[self.row('100',self.h.linked,[wall,opening],link,link.transform)],self.settings(['opening_width'],['Doors']))
        self.assertFalse(items)
    def test_scale_aware_spacing_and_nonfinite_invalid(self):
        s=self.settings(['overall'],['Walls'],offset=6,spacing=2.5,paper=True)
        self.assertAlmostEqual(s['offset_ft'],600/304.8)
        self.assertAlmostEqual(s['spacing_ft'],250/304.8)
        for invalid in (0,-1,float('nan'),float('inf')):
            with self.assertRaises(ValueError):self.settings(['overall'],['Walls'],offset=invalid)
    def test_scope_filters_wrong_host_ids_and_auto_link_picks(self):
        rows=self.E.scan_sources(self.doc,self.view)
        link=self.h.links[0]
        picked={100:[Wall(self.h.linked,999),self.h.linked.elements[0]]}
        scoped=self.E.scope_sources(rows,['host','100'],'picked',{10},picked,view=self.view)
        self.assertEqual([[e.Id.Value for e in r['elements']] for r in scoped],[[10],[10]])
    def test_enclosing_area(self):
        col=Column(self.doc,31)
        self.assertTrue(self.E.in_picked_area(col,None,self.view,(XYZ(0,0,0),XYZ(6,6,0))))
        self.assertFalse(self.E.in_picked_area(col,None,self.view,(XYZ(2,2,0),XYZ(6,6,0))))
    def test_collision_moves_parallel_lines_only(self):
        a,b=XYZ(0,0,0),XYZ(10,0,0)
        r=[Ref(1,'1:0:SURFACE'),Ref(2,'2:0:SURFACE')]
        x=self.E.proposal(self.doc,r,a,b,'A','A',True,XYZ(0,1,0))
        y=self.E.proposal(self.doc,r,a,b,'B','B',True,XYZ(0,-1,0))
        self.assertEqual(self.E.arrange_parallel([x,y],1),0)
        self.assertAlmostEqual(y['line'].a.Y,-1)
    def test_derived_linear_dimension_duplicate(self):
        class Derived(Dimension):
            def GetType(self):return types.SimpleNamespace(Name='LinearDimension')
        refs=self.doc.calls[0][1]
        self.doc.elements.append(Derived(refs))
        keys,notes=self.H.existing_dimension_keys(self.doc,self.view,self.doc.elements[0])
        self.assertIn(self.H.reference_key(self.doc,refs),keys)
    def test_read_only_audit(self):
        # Audit must never create, delete or modify annotations.
        before=list(self.doc.calls)
        ref=self.doc.calls[0][1]
        duplicate=Dimension(ref);duplicate.Id=Id(456);self.doc.elements.append(duplicate)
        result=self.E.audit_dimensions(self.doc,self.view)
        self.assertIn('Duplicate signatures (same type): 1',result)
        self.assertEqual(before,self.doc.calls)
    def test_raw_wrapper_retry_uses_new_subtransaction(self):
        h=Harness();h.doc.raw_only=True;h.run()
        self.assertEqual(len(h.doc.calls),3)
        self.assertGreater(h.doc.raw_attempts,0)
        self.assertIn('Committed dimensions: 3',h.alerts[-1])
    def test_empty_auto_scan_uses_explicit_link_picks(self):
        h=Harness();h.doc.link_views[100]=[];h.run()
        self.assertEqual(h.pick_calls,1)
        self.assertEqual(len(h.doc.calls),3)
    def test_explicit_visible_link_pick_not_limited_by_incomplete_auto_collector(self):
        link=self.h.links[0]
        self.doc.link_views[100]=self.h.linked.elements[:1]
        rows=self.E.scan_sources(self.doc,self.view)
        scoped=self.E.scope_sources(rows,['100'],'picked',None,{100:self.h.linked.elements},view=self.view)
        self.assertEqual([el.Id.Value for el in scoped[0]['elements']],[10,11])
    def test_xaml_is_well_formed_and_names_unique(self):
        import xml.etree.ElementTree as ET
        ns='{http://schemas.microsoft.com/winfx/2006/xaml}Name'
        for filename in ('StudioSetup.xaml','StudioReview.xaml','StudioTidy.xaml'):
            root=ET.parse(COMMAND.parent/filename).getroot()
            names=[el.attrib[ns] for el in root.iter() if ns in el.attrib]
            self.assertEqual(len(names),len(set(names)))
            self.assertTrue('CancelButton' in names and 'ViewText' in names)

    def test_studio_theme_matches_lora_palette_and_action_roles(self):
        import xml.etree.ElementTree as ET
        x='{http://schemas.microsoft.com/winfx/2006/xaml}'
        w='{http://schemas.microsoft.com/winfx/2006/xaml/presentation}'
        resources=[]
        for filename,action in (('StudioSetup.xaml','NextButton'),('StudioReview.xaml','CreateButton')):
            content=(COMMAND.parent/filename).read_text(encoding='utf-8')
            root=ET.fromstring(content)
            self.assertEqual(root.attrib['Background'],'#151C2D')
            self.assertEqual(root.attrib['Foreground'],'#F3F5FF')
            self.assertEqual(root.attrib['FontFamily'],'Segoe UI')
            self.assertIn('LORA  /  DOCUMENTATION TOOLS',content)
            self.assertIn('#8057E8',content)
            self.assertIn('#B18CFF',content)
            self.assertNotIn('#D9B566',content)
            self.assertIn('PART_Popup',content)
            nodes={n.attrib[x+'Name']:n for n in root.iter() if x+'Name' in n.attrib}
            self.assertEqual(nodes[action].attrib['Style'],'{StaticResource Action}')
            self.assertNotIn('Style',nodes['CancelButton'].attrib)
            resources.append(ET.tostring(root.find(w+'Window.Resources')))
        self.assertEqual(resources[0],resources[1])
    def test_shared_lora_fallback_dialog_routing(self):
        h=Harness(); seen=[]
        native=sys.modules.get('LoraDialogTheme')
        def select(items,**kw):
            seen.append(('single',kw['title']))
            return h.select(items,**kw)
        def check(items,**kw):
            seen.append(('checklist',kw['title']))
            return h.select(items,**kw)
        def confirm(msg,**kw):
            seen.append(('confirm',kw['title']))
            return h.alert(msg,**kw)
        def alert(msg,**kw):
            seen.append(('alert',kw['title']))
            return h.alert(msg,**kw)
        sys.modules['LoraDialogTheme']=types.SimpleNamespace(lora_select_from_list=select,
            lora_checklist_from_list=check,lora_confirm=confirm,lora_alert=alert)
        try:
            h.run()
            self.assertEqual(len(h.doc.calls),3)
            self.assertTrue(any(kind=='checklist' and 'Sources' in title for kind,title in seen))
            self.assertTrue(any(kind=='single' and 'Final dimension type' in title for kind,title in seen))
            self.assertTrue(any(kind=='confirm' for kind,title in seen))
            self.assertTrue(any(kind=='alert' and 'Result' in title for kind,title in seen))
        finally:
            if native is None:sys.modules.pop('LoraDialogTheme',None)
            else:sys.modules['LoraDialogTheme']=native
    def test_shared_theme_exception_preserves_native_fallback(self):
        native=sys.modules.get('LoraDialogTheme')
        def fail(*args,**kwargs):raise RuntimeError('WPF unavailable')
        sys.modules['LoraDialogTheme']=types.SimpleNamespace(lora_select_from_list=fail,
            lora_checklist_from_list=fail,lora_confirm=fail,lora_alert=fail)
        try:
            h=Harness().run()
            self.assertEqual(len(h.doc.calls),3)
            self.assertIn('Committed dimensions: 3',h.alerts[-1])
        finally:
            if native is None:sys.modules.pop('LoraDialogTheme',None)
            else:sys.modules['LoraDialogTheme']=native

class TidyTests(unittest.TestCase):
    def setUp(self):
        import importlib
        self.h=Harness(links=0).run()
        self.doc=self.h.doc;self.view=self.doc.ActiveView
        sys.modules.pop('LoraAutoDimTidy',None)
        self.T=importlib.import_module('LoraAutoDimTidy')
        self.doc.elements.extend([ExistingDimension(701,0,5),ExistingDimension(702,.1,10),ExistingDimension(703,2,7,pinned=True)])
        self.doc.Regenerate=lambda:None
        def move(doc,eid,delta):
            prior=doc.GetElement(eid);doc.elements[doc.elements.index(prior)]=prior.translated(delta)
        self.T.DB.ElementTransformUtils=types.SimpleNamespace(MoveElement=move)
    def test_tidy_only_moves_colliding_longer_dimension(self):
        records,notes=self.T.scan(self.doc,self.view)
        moves,unresolved=self.T.plan(records,self.view,6)
        self.assertEqual([m['record']['id'] for m in moves],[702])
        self.assertEqual(unresolved,[])
        self.assertEqual(self.doc.GetElement(Id(702)).Origin.Y,.1)
        self.assertIn('pinned',' '.join(notes))
        self.assertEqual(self.T.apply(self.doc,self.view,records,moves),1)
        self.assertGreater(self.doc.GetElement(Id(702)).Origin.Y,2)
        self.assertEqual(self.doc.GetElement(Id(703)).Origin.Y,2)
    def test_selected_only_keeps_other_dimensions_fixed(self):
        records,_=self.T.scan(self.doc,self.view)
        moves,_=self.T.plan(records,self.view,6,{701},reverse=True)
        self.assertEqual([m['record']['id'] for m in moves],[701])
        self.assertLess(moves[0]['delta'].Y,0)
    def test_nonoverlapping_spacing_no_move(self):
        records,_=self.T.scan(self.doc,self.view)
        moves,_=self.T.plan(records,self.view,1,{703})
        self.assertEqual(moves,[])
    def test_invalid_spacing_rejected(self):
        records,_=self.T.scan(self.doc,self.view)
        for value in (0,31,'nan','inf'):
            with self.assertRaises(ValueError):self.T.plan(records,self.view,value)
    def test_multisegment_and_locked_dimensions(self):
        self.doc.elements.append(ExistingDimension(704,4,12,locked=True,segments=3))
        records,_=self.T.scan(self.doc,self.view)
        r=next(r for r in records if r['id']==704)
        self.assertTrue(r['fixed']);self.assertEqual(r['values'],(4,4,4))
    def test_commit_failure_rolls_back_entire_move(self):
        records,_=self.T.scan(self.doc,self.view);moves,_=self.T.plan(records,self.view,6)
        self.doc.commit_fail=True
        with self.assertRaises(RuntimeError):self.T.apply(self.doc,self.view,records,moves)
        self.assertEqual(self.doc.GetElement(Id(702)).Origin.Y,.1)
    def test_unexpected_move_rolls_back(self):
        records,_=self.T.scan(self.doc,self.view);moves,_=self.T.plan(records,self.view,6)
        self.T.DB.ElementTransformUtils.MoveElement=lambda doc,eid,delta:None
        with self.assertRaises(RuntimeError):self.T.apply(self.doc,self.view,records,moves)
        self.assertEqual(self.doc.GetElement(Id(702)).Origin.Y,.1)
    def test_stale_preview_rejected(self):
        records,_=self.T.scan(self.doc,self.view);moves,_=self.T.plan(records,self.view,6)
        self.doc.GetElement(Id(702)).Pinned=True
        with self.assertRaises(ValueError):self.T.apply(self.doc,self.view,records,moves)
    def test_custom_text_is_protected(self):
        self.doc.GetElement(Id(702)).ValueOverride='CUSTOM'
        records,_=self.T.scan(self.doc,self.view)
        self.assertTrue(next(r for r in records if r['id']==702)['fixed'])

class Event:
    def __init__(self):self.handlers=[]
    def __iadd__(self,handler):self.handlers.append(handler);return self
    def emit(self):
        for h in list(self.handlers):h(None,None)
class Children(list):
    def Add(self,x):self.append(x)
    def Clear(self):self[:]=[]
    @property
    def Count(self):return len(self)
class Control:
    def __init__(self):
        self.Text='';self.Content='';self.IsEnabled=True;self._checked=False
        self._index=-1;self.Children=Children();self.Items=Children()
        self.Checked=Event();self.Unchecked=Event();self.Click=Event();self.SelectionChanged=Event();self.SizeChanged=Event();self.TextChanged=Event()
        self.ActualWidth=400;self.ActualHeight=300
    @staticmethod
    def SetLeft(el,value):el.left=value
    @staticmethod
    def SetTop(el,value):el.top=value
    @property
    def IsChecked(self):return self._checked
    @IsChecked.setter
    def IsChecked(self,v):
        old=self._checked;self._checked=bool(v)
        if old!=self._checked:(self.Checked if self._checked else self.Unchecked).emit()
    @property
    def SelectedIndex(self):return self._index
    @SelectedIndex.setter
    def SelectedIndex(self,v):self._index=v;self.SelectionChanged.emit()
    @property
    def SelectedItem(self):return self.Items[self._index] if 0<=self._index<len(self.Items) else None
    @SelectedItem.setter
    def SelectedItem(self,v):self.SelectedIndex=self.Items.index(v)
class FakeWindow:
    def __init__(self,path,action):
        import xml.etree.ElementTree as ET
        name='{http://schemas.microsoft.com/winfx/2006/xaml}Name'
        self.controls={el.attrib[name]:Control() for el in ET.parse(path).getroot().iter() if name in el.attrib}
        self.action=action;self.closed=False
    def FindName(self,n):return self.controls[n]
    def FindResource(self,n):return {'SelectedDimensionBrush':'violet','ExcludedDimensionBrush':'muted','ContextBrush':'context'}[n]
    def Close(self):self.closed=True
    def ShowDialog(self):self.action(self)

class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.h=Harness(host=True,links=1).run()
        self.E=sys.modules['LoraAutoDimStudio'];self.doc=self.h.doc;self.view=self.doc.ActiveView
        win=types.ModuleType('System.Windows')
        mods={'clr':types.SimpleNamespace(AddReference=lambda name:None),'System':types.ModuleType('System'),'System.Windows':win,
              'System.Windows.Markup':types.SimpleNamespace(XamlReader=object),
              'System.Windows.Interop':types.SimpleNamespace(WindowInteropHelper=object),
              'System.Windows.Controls':types.SimpleNamespace(CheckBox=Control,Canvas=Control,TextBlock=Control),
              'System.Windows.Shapes':types.SimpleNamespace(Line=Control),
              'System.Windows.Media':types.SimpleNamespace(Brushes=types.SimpleNamespace(Goldenrod='gold',DimGray='grey'))}
        self.old={name:sys.modules.get(name) for name in mods}
        sys.modules.update(mods)
        import importlib
        sys.modules.pop('LoraAutoDimUI',None)
        self.UI=importlib.import_module('LoraAutoDimUI')
    def tearDown(self):
        sys.modules.pop('LoraAutoDimUI',None)
        for name,obj in self.old.items():
            if obj is None:sys.modules.pop(name,None)
            else:sys.modules[name]=obj
    def test_setup_profile_and_scale_controls(self):
        def action(w):
            w.FindName('ProfileBox').SelectedItem='Wall thickness'
            w.FindName('PaperCheck').IsChecked=True
            w.FindName('PresetName').Text='Office wall'
            w.FindName('NextButton').Click.emit()
        self.UI.window=lambda path,uidoc:FakeWindow(path,action)
        config=self.UI.setup(str(COMMAND.parent),None,self.view,self.E.scan_sources(self.doc,self.view),{})
        self.assertEqual(config['rules'],['thickness'])
        self.assertEqual(config['preset_name'],'Office wall')
        self.assertEqual(config['offset'],6)
    def test_visual_single_checkbox_expands_all_root_placements(self):
        second=Link(self.doc,self.h.linked,101,Transform(150,200,30,True))
        self.doc.elements.append(second)
        self.doc.link_views[101]=self.h.linked.elements[:]
        def action(w):
            sources=w.FindName('SourcePanel').Children
            self.assertEqual(len(sources),2)
            self.assertEqual(sources[1].Content,'Architectural.rvt (2 placements)')
            sources[0].IsChecked=False
            w.FindName('NextButton').Click.emit()
        self.UI.window=lambda path,uidoc:FakeWindow(path,action)
        config=self.UI.setup(str(COMMAND.parent),None,self.view,self.E.scan_sources(self.doc,self.view),{})
        self.assertEqual(config['sources'],['100','101'])

    def test_setup_cancel_returns_no_configuration(self):
        self.UI.window=lambda path,uidoc:FakeWindow(path,lambda w:w.FindName('CancelButton').Click.emit())
        self.assertIsNone(self.UI.setup(str(COMMAND.parent),None,self.view,self.E.scan_sources(self.doc,self.view),{}))
    def test_review_disables_existing_and_selects_remaining(self):
        refs=self.doc.calls[0][1]
        old=self.E.proposal(self.doc,refs,XYZ(0,0,0),XYZ(2,0,0),'Existing','old')
        fresh=self.E.proposal(self.doc,[Ref(99,'99:1:SURFACE'),Ref(99,'99:2:SURFACE')],XYZ(0,5,0),XYZ(5,5,0),'New','new')
        def action(w):
            boxes=w.FindName('ProposalPanel').Children
            self.assertFalse(boxes[0].IsEnabled)
            self.assertTrue(boxes[1].IsEnabled)
            self.assertEqual([line.Stroke for line in w.FindName('Drawing').Children if getattr(line,'Tag',None)=='dimension'],['muted','violet'])
            w.FindName('Drawing').ActualWidth=0
            w.FindName('ClearCats').Click.emit() if 'ClearCats' in w.controls else None
            w.FindName('NoneButton').Click.emit()
            self.assertFalse(w.FindName('CreateButton').IsEnabled)
            w.FindName('AllButton').Click.emit();w.FindName('CreateButton').Click.emit()
        self.UI.window=lambda path,uidoc:FakeWindow(path,action)
        result=self.UI.review(str(COMMAND.parent),None,self.doc,self.view,[old,fresh],self.h.helper.get_dimension_types(self.doc),[])
        self.assertEqual(result['items'],[fresh])
        self.assertEqual(len(self.doc.calls),6)
    def test_preview_context_uses_link_transform(self):
        context=self.UI.preview_context(self.view,self.E.scan_sources(self.doc,self.view))
        self.assertTrue(any(abs(p[0]-100)<1e-6 and abs(p[1]-200)<1e-6 for line in context for p in line))

    def test_tidy_entry_from_setup(self):
        self.UI.window=lambda path,uidoc:FakeWindow(path,lambda w:w.FindName('TidyButton').Click.emit())
        result=self.UI.setup(str(COMMAND.parent),None,self.view,self.E.scan_sources(self.doc,self.view),{})
        self.assertEqual(result,{'action':'tidy'})

    def test_tidy_preview_cancel_and_apply(self):
        import importlib
        sys.modules.pop('LoraAutoDimTidy',None)
        T=importlib.import_module('LoraAutoDimTidy')
        self.doc.elements.extend([ExistingDimension(701,0,5),ExistingDimension(702,.1,10)])
        records,notes=T.scan(self.doc,self.view)
        def action(w):
            self.assertTrue(w.FindName('ApplyButton').IsEnabled)
            w.FindName('ZoomIn').Click.emit()
            w.FindName('CancelButton').Click.emit()
        self.UI.window=lambda path,uidoc:FakeWindow(path,action)
        self.assertIsNone(self.UI.tidy_setup(str(COMMAND.parent),None,self.doc,self.view,records,notes,set()))
        def apply_preview(w):
            w.FindName('SpacingText').Text='8'
            w.FindName('SpacingText').TextChanged.emit()
            self.assertFalse(w.FindName('ApplyButton').IsEnabled)
            w.FindName('PreviewButton').Click.emit()
            w.FindName('ApplyButton').Click.emit()
        self.UI.window=lambda path,uidoc:FakeWindow(path,apply_preview)
        moves=self.UI.tidy_setup(str(COMMAND.parent),None,self.doc,self.view,records,notes,set())
        self.assertEqual([m['record']['id'] for m in moves],[702])
        self.assertEqual(self.doc.GetElement(Id(702)).Origin.Y,.1)

    def test_review_back_returns_without_write(self):
        fresh=self.E.proposal(self.doc,[Ref(99,'99:1:SURFACE'),Ref(99,'99:2:SURFACE')],XYZ(0,5,0),XYZ(5,5,0),'New','new')
        before=list(self.doc.calls)
        self.UI.window=lambda path,uidoc:FakeWindow(path,lambda w:w.FindName('BackButton').Click.emit())
        self.assertEqual(self.UI.review(str(COMMAND.parent),None,self.doc,self.view,[fresh],self.h.helper.get_dimension_types(self.doc),[]),{'action':'back'})
        self.assertEqual(before,self.doc.calls)

if __name__=='__main__': unittest.main(verbosity=2)
