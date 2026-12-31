"""V3 pure geometry and mocked adapter/preview checks. Not live Autodesk tests."""
import types
import unittest
from test_lora_view_aligner_studio import S, a, BoxVP, row
from test_lora_viewport_alignment import DB, Doc, Point, Status, Transaction
import LoraViewportArrangement as m


class Distribution(unittest.TestCase):
    def test_auto_horizontal_unequal_width(self):
        boxes = {1:(0,0,1,1),2:(2,2,4,3),3:(9,2,10,3)}
        self.assertEqual(m.distribution(boxes,"X"),{1:(0,0),2:(2,0),3:(0,0)})
    def test_auto_vertical(self):
        boxes = {1:(0,9,1,10),2:(2,6,3,8),3:(2,0,3,1)}
        self.assertEqual(m.distribution(boxes,"Y"),{1:(0,0),2:(0,-2),3:(0,0)})
    def test_custom_horizontal(self):
        self.assertEqual(m.distribution({1:(1,2,2,3),2:(5,6,7,7)},"X",1),{1:(0,0),2:(-2,0)})
    def test_custom_vertical(self):
        self.assertEqual(m.distribution({1:(1,8,2,10),2:(5,2,7,3)},"Y",1),{1:(0,0),2:(0,4)})
    def test_fail_invalid_or_ambiguous(self):
        for boxes,axis,gap in [
            ({1:(0,0,1,1),2:(0,2,1,3)},"X",1),
            ({1:(0,0,1,1),2:(2,0,3,1)},"X",None),
            ({1:(0,0,3,1),2:(1,0,4,1),3:(2,0,5,1)},"X",None),
            ({1:(0,0,1,1),2:(2,0,3,1)},"X",-1),
            ({1:(0,0,1,1),2:(2,0,3,1)},"X",float("nan"))]:
            with self.assertRaises(ValueError): m.distribution(boxes,axis,gap)


class Pairing(unittest.TestCase):
    def setUp(self):
        self.refs = [row(BoxVP(1,3,3,2,2,10)),row(BoxVP(2,8,8,2,2,10))]
        self.targets = [row(BoxVP(3,2,2,2,2,20)),row(BoxVP(4,7,7,2,2,20)),row(BoxVP(5,2,2,2,2,30))]
        for r,d in zip(self.refs+self.targets,["1","2","1","2","1"]):
            r["detail"]=d
    def test_detail_pairing_across_sheets(self):
        self.assertEqual(m.suggest_matches(self.refs,self.targets,{},{}),{3:1,4:2,5:1})
    def test_conflicting_claims_not_guessed(self):
        self.targets[1]["detail"]="1"
        self.assertEqual(m.suggest_matches(self.refs,self.targets,{},{}),{5:1})
    def test_ambiguous_location(self):
        for r in self.refs+self.targets: r["detail"]=""
        self.assertEqual(m.suggest_matches(self.refs,self.targets,{},{}),{})
    def test_location_and_type(self):
        for r in self.refs+self.targets: r["detail"]=""
        boxes = {r["id"]:a.viewport_rectangle(r["vp"]) for r in self.refs+self.targets}
        self.targets[2]["view_type"]="Section"
        self.assertEqual(m.suggest_matches(self.refs,self.targets,{},boxes),{3:1,4:2})
    def test_manual_reserved(self):
        self.assertEqual(m.suggest_matches(self.refs,self.targets,{3:2},{}),{3:2,4:1,5:1})


class PreviewApply(unittest.TestCase):
    def setUp(self):
        self.r1 = BoxVP(1,3,3,2,2,10)
        self.r2 = BoxVP(2,8,8,2,2,10)
        self.t1 = BoxVP(3,1,1,2,2,20)
        self.t2 = BoxVP(4,5,5,2,2,20)
        self.doc = Doc([self.r1,self.r2,self.t1,self.t2])
    def rows(self):
        return {vp.Id:row(vp) for vp in self.doc.viewports}
    def plan(self,workflow="multi",chosen=(3,4),assignments=None,axis="XY",spacing="",allow=False):
        return S.make_arrangement_preview(self.doc,self.rows(),10,set(chosen),workflow,1,
                  "center",axis,("left","top"),allow,{3:1,4:2} if assignments is None else assignments,spacing)
    def test_pair_apply_one_transaction(self):
        p=self.plan()
        self.assertEqual(p["ready"],2)
        m.apply_arrangement(self.doc,p,self.plan,DB)
        self.assertEqual(a.xy(self.t1.center),(3,3))
        self.assertEqual(a.xy(self.t2.center),(8,8))
        self.assertEqual(a.xy(self.r1.center),(3,3))
        self.assertEqual(self.doc.transaction.status,Status.Committed)
    def test_duplicate_or_unmapped(self):
        p=self.plan(assignments={3:1,4:1})
        self.assertEqual(p["skipped"],2)
        p=self.plan(assignments={3:1})
        self.assertEqual((p["ready"],p["skipped"]),(1,1))
    def test_full_layout_blocks_partial(self):
        self.assertEqual(self.plan("layout",chosen=(3,))["ready"],0)
        self.assertEqual(self.plan("layout")["ready"],2)
        self.t2.Pinned=True
        self.assertEqual(self.plan("layout")["ready"],0)
        self.assertEqual(self.plan("layout",allow=True)["ready"],2)
    def test_local_align_axis_only(self):
        plan=lambda:self.plan("local",(2,),axis="Y")
        p=plan()
        m.apply_arrangement(self.doc,p,plan,DB)
        self.assertEqual(a.xy(self.r2.center),(8,3))
    def test_distribution_custom_and_pin(self):
        plan=lambda:self.plan("dist_x",(1,2),spacing="304.8")
        p=plan()
        self.assertEqual(p["ready"],1)
        m.apply_arrangement(self.doc,p,plan,DB)
        self.assertEqual(a.xy(self.r2.center),(6,8))
    def test_distribution_blocked_group(self):
        self.r2.Pinned=True
        self.assertEqual(self.plan("dist_x",(1,2),spacing="304.8")["ready"],0)
    def test_stale_proof(self):
        p=self.plan()
        self.t2.center=Point(6,5)
        with self.assertRaises(RuntimeError): m.apply_arrangement(self.doc,p,self.plan,DB)
        self.assertEqual(self.doc.transaction.status,Status.RolledBack)
        self.assertEqual(a.xy(self.t1.center),(1,1))
    def test_rollback_after_second_failure(self):
        p=self.plan()
        self.t2.fail=True
        with self.assertRaises(RuntimeError): m.apply_arrangement(self.doc,p,self.plan,DB)
        self.assertEqual(a.xy(self.t1.center),(1,1))
        self.assertEqual(self.doc.transaction.status,Status.RolledBack)
    def test_verify_ignore_and_rollback(self):
        p=self.plan()
        self.t2.ignore=True
        with self.assertRaises(RuntimeError): m.apply_arrangement(self.doc,p,self.plan,DB)
        self.assertEqual(a.xy(self.t1.center),(1,1))
    def test_invalid_scope(self):
        with self.assertRaises(ValueError): self.plan("local",(3,),axis="X")
        with self.assertRaises(ValueError): self.plan("local",(1,),axis="X")
    def test_title_line(self):
        old=getattr(DB,"ViewportRotation",None)
        DB.ViewportRotation=types.SimpleNamespace(**{"None":0})
        try:
            for vp in self.doc.viewports:
                vp.Rotation=0
                vp.LabelOffset=Point(0,-.2)
                vp.GetLabelOutline=lambda:types.SimpleNamespace(MinimumPoint=Point(0,0),MaximumPoint=Point(1,1))
            plan=lambda:self.plan("title",(2,),axis="Y")
            p=plan()
            self.assertEqual((p["ready"],p["warning_count"]),(1,1))
            before=a.xy(self.r2.center)
            m.apply_arrangement(self.doc,p,plan,DB)
            self.assertEqual(a.xy(self.r2.center),before)
            self.assertAlmostEqual(m.label_anchor(self.r2,DB)[1],m.label_anchor(self.r1,DB)[1])
            self.r2.Rotation=1
            self.assertEqual(plan()["skipped"],1)
            with self.assertRaises(ValueError): self.plan("title",(2,),axis="XY")
        finally:
            if old is None: del DB.ViewportRotation
            else: DB.ViewportRotation=old


if __name__ == "__main__":
    unittest.main()
