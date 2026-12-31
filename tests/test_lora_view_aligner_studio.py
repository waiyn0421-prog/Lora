"""Offline geometry, preview, and source/UI wiring checks -- not Revit/WPF tests."""
import importlib.util
import os
import sys
import types
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch
from test_lora_viewport_alignment import DB, VP, Doc, Point, Status

ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, os.path.join(ROOT, "lib"))
import LoraViewportAlignment as a


def load_studio():
    pyrevit = types.ModuleType("pyrevit")
    pyrevit.DB, pyrevit.revit, pyrevit.script = DB, object(), object()
    names = ["LoraDialogTheme","System","System.Windows","System.Windows.Markup","System.Windows.Controls"]
    stubs = dict((n,types.ModuleType(n)) for n in names)
    stubs["pyrevit"] = pyrevit
    stubs["LoraDialogTheme"].lora_alert = lambda *args, **kwargs: None
    stubs["System.Windows.Markup"].XamlReader = object
    stubs["System.Windows.Controls"].Canvas = object
    with patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location("studio_test",os.path.join(ROOT,"lib","LoraViewAlignerStudio.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


S = load_studio()


class BoxVP(VP):
    def __init__(self, id, x, y, w, h, sid, pinned=False):
        super().__init__(id,x,y,pinned)
        self.w,self.h,self.SheetId = w,h,sid
        self.UniqueId = "uid-{}".format(id)
        self.unknown_box = False
    def GetBoxOutline(self):
        if self.unknown_box:
            raise ValueError("outline unavailable")
        return types.SimpleNamespace(
            MinimumPoint=Point(self.center.X-self.w/2,self.center.Y-self.h/2),
            MaximumPoint=Point(self.center.X+self.w/2,self.center.Y+self.h/2))


def sheet(lo=(0,0),hi=(12,12)):
    return types.SimpleNamespace(Outline=types.SimpleNamespace(
        Min=types.SimpleNamespace(U=lo[0],V=lo[1]),Max=types.SimpleNamespace(U=hi[0],V=hi[1])))


def row(vp, sheet_obj=None, readable=True):
    name = "L{} Floor Plan".format(vp.Id)
    return dict(id=vp.Id,uid=vp.UniqueId,sid=vp.SheetId,sheet=sheet_obj if sheet_obj is not None else sheet(),
                vp=vp,sheet_no="A-{}".format(vp.SheetId),sheet_name="Architectural",
                view_name=name,view_type="FloorPlan",scale="1:100",pinned=vp.Pinned,
                label=name,searchable=("A-{} architectural {} 1:100".format(vp.SheetId,name)).lower(),
                readable=readable)


class EdgeAndLayoutTests(unittest.TestCase):
    def test_all_nine_anchor_combinations(self):
        for x, vx in (("left",1),("center",3),("right",5)):
            for y, vy in (("bottom",2),("center",5),("top",8)):
                self.assertEqual(a.edge_anchor((1,2,5,8),(x,y)),(vx,vy))
    def test_invalid_rectangles_and_anchors(self):
        for rect in ((1,2,0,3),(0,1,0,2),(0,0,float("nan"),2),(0,0,1)):
            with self.assertRaises(ValueError):
                a.rectangle(rect)
        with self.assertRaises(ValueError):
            a.edge_anchor((0,0,1,1),("other","top"))
    def test_edge_align_different_box_size_and_pin(self):
        r = BoxVP(1,5,6,4,4,1)
        t = BoxVP(2,2,3,2,2,2,True)
        d = Doc([r,t])
        anchors = ("left","top")
        delta = a.get_delta(a.get_mapping(d,r,"edge",DB,anchors),
                            a.get_mapping(d,t,"edge",DB,anchors),"edge","XY")
        self.assertEqual(delta,(2,4))
        a.apply_batch(d,r,[(t,delta)],"edge","XY",True,DB,anchors)
        self.assertEqual(a.edge_anchor(a.viewport_rectangle(t),anchors),(3,8))
        self.assertTrue(t.Pinned)
        self.assertEqual((r.center.X,r.center.Y),(5,6))
    def test_edge_x_only_preserves_y(self):
        r = BoxVP(1,5,6,4,4,1)
        t = BoxVP(2,2,3,2,2,2)
        d = Doc([r,t])
        a.apply_batch(d,r,[(t,(4,0))],"edge","X",False,DB,("right","bottom"))
        self.assertEqual(a.xy(t.center),(6,3))
    def test_edge_y_only_preserves_x(self):
        r = BoxVP(1,5,6,4,4,1)
        t = BoxVP(2,2,3,2,2,2)
        d = Doc([r,t])
        a.apply_batch(d,r,[(t,(0,2))],"edge","Y",False,DB,("left","bottom"))
        self.assertEqual(a.xy(t.center),(2,5))
    def test_edge_failure_atomic(self):
        r = BoxVP(1,5,6,4,4,1)
        t = BoxVP(2,2,3,2,2,2,True)
        u = BoxVP(3,1,2,2,2,3)
        u.ignore = True
        d = Doc([r,t,u])
        with self.assertRaises(RuntimeError):
            a.apply_batch(d,r,[(t,(3,3)),(u,(4,4))],"edge","XY",True,DB,("center","center"))
        self.assertEqual(a.xy(t.center),(2,3))
        self.assertTrue(t.Pinned)
        self.assertEqual(d.transaction.status,Status.RolledBack)
    def test_duplicate_and_same_sheet_refused(self):
        r = BoxVP(1,5,6,4,4,1)
        t = BoxVP(2,2,3,2,2,1)
        d = Doc([r,t])
        with self.assertRaises(ValueError):
            a.apply_batch(d,r,[(t,(3,3)),(t,(3,3))],"center","XY",False,DB)
        with self.assertRaises(ValueError):
            a.apply_batch(d,r,[(t,(3,3))],"center","XY",False,DB)
        self.assertEqual(a.xy(t.center),(2,3))
    def test_overlap_same_sheet_and_outside(self):
        items = {1:(2,(0,0,2,2)),2:(2,(3,3,5,5)),3:(3,(3,3,5,5))}
        w = a.layout_warnings(items,{1:(3,3)},{2:(0,0,4,4)})
        self.assertEqual(len(w[1]),2)
        self.assertIn("outside",w[1][0])
        self.assertIn("ID 2",w[1][1])
    def test_simultaneous_positions_not_old_positions(self):
        items = {1:(2,(0,0,2,2)),2:(2,(3,3,5,5))}
        w = a.layout_warnings(items,{1:(3,3),2:(3,3)},{2:(0,0,10,10)})
        self.assertEqual(w,{1:[],2:[]})
        w = a.layout_warnings(items,{1:(3,3),2:(0,0)},{2:(0,0,10,10)})
        self.assertIn("ID 2",w[1][0])
        self.assertIn("ID 1",w[2][0])
    def test_touching_not_overlap_unknowns_warn(self):
        self.assertFalse(a.overlaps((0,0,2,2),(2,0,4,2)))
        w = a.layout_warnings({1:(2,(0,0,2,2)),2:(2,None)},{1:(1,1)},{})
        self.assertEqual(len(w[1]),2)
        self.assertIn("unavailable",w[1][0])
        self.assertIn("ID 2",w[1][1])
        self.assertIn("unavailable",a.layout_warnings({1:(2,None)},{1:(1,1)},{})[1][0])


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.r = BoxVP(1,5,5,4,4,10)
        self.t = BoxVP(2,2,2,2,2,20)
        self.p = BoxVP(3,2,2,2,2,30,True)
        self.aligned = BoxVP(4,5,5,2,2,40)
        self.stationary = BoxVP(5,5,5,2,2,20)
        self.doc = Doc([self.r,self.t,self.p,self.aligned,self.stationary])
    def rows(self):
        return {v.Id:row(v) for v in self.doc.viewports}
    def plan(self, chosen=(2,3,4), allow=False, mode="center", axis="XY"):
        return S.make_preview(self.doc,self.rows(),1,set(chosen),mode,axis,("center","center"),allow)
    def test_preview_is_read_only_and_outcomes(self):
        p = self.plan()
        self.assertEqual((p["ready"],p["aligned"],p["skipped"],p["warning_count"]),(1,1,1,1))
        self.assertEqual(a.xy(self.t.center),(2,2))
        self.assertTrue(self.p.Pinned)
        self.assertFalse(hasattr(self.doc,"transaction"))
        self.assertIn("ID 5",p["results"][0]["warnings"][0])
    def test_pinned_policy(self):
        p = self.plan(allow=True)
        self.assertEqual(p["ready"],2)
        self.assertTrue(self.p.Pinned)
    def test_signature_changes_on_target_and_reference_movement(self):
        old = self.plan()["signature"]
        self.t.center = Point(2.5,2)
        self.assertNotEqual(old,self.plan()["signature"])
        self.t.center = Point(2,2)
        self.r.center = Point(5.5,5)
        self.assertNotEqual(old,self.plan()["signature"])
    def test_signature_changes_on_stationary_box_or_identity(self):
        old = self.plan()["signature"]
        self.stationary.center = Point(7,7)
        self.assertNotEqual(old,self.plan()["signature"])
        self.stationary.center = Point(5,5)
        self.stationary.UniqueId = "replacement"
        self.assertNotEqual(old,self.plan()["signature"])
    def test_unknown_outline_warns_but_edge_skips(self):
        self.t.unknown_box = True
        p = self.plan((2,))
        self.assertEqual(p["ready"],1)
        self.assertEqual(p["warning_count"],1)
        p = self.plan((2,),mode="edge")
        self.assertEqual(p["skipped"],1)
    def test_same_reference_sheet_and_missing_selected(self):
        p = self.plan((1,))
        self.assertEqual(p["skipped"],1)
        with self.assertRaises(ValueError):
            self.plan((999,))
    def test_filters_combine_and_selection_is_external(self):
        rows = list(self.rows().values())
        chosen = {2,3}
        f = S.filtered_rows(rows,"a-20 floor",20,"FloorPlan","1:100")
        self.assertEqual([r["id"] for r in f],[2,5])
        self.assertEqual(chosen,{2,3})
        self.assertEqual(S.filtered_rows(rows,"not found"),[])
        self.assertEqual(len(S.filtered_rows(rows,"",None,"Elevation",None)),0)
    def test_xaml_well_formed_named_controls(self):
        path = os.path.join(ROOT,"Lora.tab","Documentation.panel","Align Viewports.pushbutton","ViewAlignerStudio.xaml")
        tree = ET.parse(path)
        names = [n.attrib["{http://schemas.microsoft.com/winfx/2006/xaml}Name"]
                 for n in tree.iter() if "{http://schemas.microsoft.com/winfx/2006/xaml}Name" in n.attrib]
        for name in ("Reference","Method","Axis","Horizontal","Vertical","AllowPinned","Search","SheetFilter",
                     "TypeFilter","ScaleFilter","Targets","SelectionCount","AllFiltered","Clear","Previous",
                     "Next","PreviewRows","Summary","Diagram","DiagramCaption","Acknowledge","Status",
                     "Preview","Apply","Cancel","ReferenceInfo"):
            self.assertEqual(names.count(name),1)


if __name__ == "__main__":
    unittest.main()
