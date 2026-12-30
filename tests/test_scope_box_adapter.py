"""CPython 3 offline adapter tests with narrow, explicitly fake host objects.

Not Revit API/runtime qualification. These tests exercise control flow and guards.
"""
import importlib.util
import os
import sys
import types
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, os.path.join(ROOT, 'lib'))
import LoraScopeBoxGeometry as g


class Status:
    Started = 'started'
    Committed = 'committed'
    RolledBack = 'rolledback'
    Pending = 'pending'


class FakeFailureOptions:
    def SetClearAfterRollback(self, value):
        self.clear = value
    def SetForcedModalHandling(self, value):
        self.modal = value


class FakeTransaction:
    def __init__(self, doc, title):
        self.doc = doc
        self.status = None
        doc.tx = self
        self.disposed = False
    def Start(self):
        self.status = Status.Started
        return self.status
    def GetFailureHandlingOptions(self):
        return FakeFailureOptions()
    def SetFailureHandlingOptions(self, options):
        self.options = options
    def GetStatus(self):
        return self.status
    def RollBack(self):
        self.status = Status.RolledBack
    def Commit(self):
        self.status = getattr(self.doc,'commit_result',Status.Committed)
        return self.status
    def Dispose(self):
        self.disposed = True


class XYZ:
    def __init__(self,x,y,z):
        self.X,self.Y,self.Z=x,y,z


class FakeTransform:
    @staticmethod
    def MoveElement(doc,eid,d):
        doc.box['bottom']+=d.Z
        doc.box['top']+=d.Z


class FakeParam:
    IsReadOnly=False
    StorageType='double'
    def __init__(self,doc):
        self.doc=doc
    def Set(self,h):
        self.doc.box['top']=self.doc.box['bottom']+h
        return True


class FakeElement:
    Id=123
    def __init__(self,doc):
        self.doc=doc
    def get_Parameter(self,bip):
        return FakeParam(self.doc)


class FakeDoc:
    def __init__(self):
        self.box={'rect':g.rectangle((0,0),(1,0),20,10),'bottom':0,'top':10}
    def Regenerate(self):
        pass


def load_adapter():
    pyrevit=types.ModuleType('pyrevit')
    db=types.SimpleNamespace(Transaction=FakeTransaction,TransactionStatus=Status,
        XYZ=XYZ, ElementTransformUtils=FakeTransform,
        BuiltInParameter=types.SimpleNamespace(VOLUME_OF_INTEREST_HEIGHT='height'),
        StorageType=types.SimpleNamespace(Double='double'))
    pyrevit.DB=db
    pyrevit.UI=types.SimpleNamespace()
    pyrevit.revit=types.SimpleNamespace()
    pyrevit.HOST_APP=types.SimpleNamespace()
    pyrevit.script=types.SimpleNamespace(get_logger=lambda:types.SimpleNamespace())
    stubs={'pyrevit':pyrevit}
    for name in ['Autodesk','Autodesk.Revit','Autodesk.Revit.Exceptions','Autodesk.Revit.UI',
                 'Autodesk.Revit.UI.Selection','System','System.Collections','System.Collections.Generic',
                 'System.Windows','System.Windows.Markup','LoraCore','LoraDialogTheme']:
        stubs[name]=types.ModuleType(name)
    stubs['Autodesk.Revit.Exceptions'].OperationCanceledException=type('Canceled',(Exception,),{})
    stubs['Autodesk.Revit.UI.Selection'].ObjectType=object
    stubs['Autodesk.Revit.UI.Selection'].ObjectSnapTypes=object
    stubs['System.Collections.Generic'].List=list
    stubs['System.Windows.Markup'].XamlReader=object
    for name in ['element_id_value','ids_equal','safe_text']:
        setattr(stubs['LoraCore'],name,str if name=='safe_text' else lambda *args:args[0])
    for name in ['lora_alert','lora_confirm','lora_select_from_list','lora_checklist_from_list']:
        setattr(stubs['LoraDialogTheme'],name,lambda *args,**kwargs:None)
    with patch.dict(sys.modules,stubs):
        spec=importlib.util.spec_from_file_location('lora_scope_box_adapter_test',
            os.path.join(ROOT,'lib','LoraScopeBoxStudio.py'))
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module=load_adapter()
    def setUp(self):
        self.studio=object.__new__(self.module.Studio)
        self.studio.doc=FakeDoc()
        self.studio.version=2024
        self.studio.read_box=lambda elem: dict(self.studio.doc.box)
        self.studio.native_height=lambda h: str(h)
        self.elem=FakeElement(self.studio.doc)

    def test_offset_text_int_float_and_negative(self):
        class StrictInt(int):
            def __format__(self, spec):
                if '.' in spec and 'f' in spec:
                    raise ValueError('Precision not allowed in integer format specifier')
                return super().__format__(spec)
        self.assertEqual(self.module.offset_text(StrictInt(0)), '0.000')
        self.assertEqual(self.module.offset_text(StrictInt(3000)), '3000.000')
        self.assertEqual(self.module.offset_text(-125.75), '-125.750')
        self.assertEqual(self.module.mm(0), '0.00 mm')

    def test_new_settings_zero_offsets_with_two_levels(self):
        bottom = types.SimpleNamespace(Name='L1', Id=1, UniqueId='L1', ProjectElevation=0)
        top = types.SimpleNamespace(Name='L2', Id=2, UniqueId='L2', ProjectElevation=10)
        self.studio.levels = lambda: [bottom, top]
        self.studio.level_z = lambda level: level.ProjectElevation
        self.studio.view = types.SimpleNamespace(GenLevel=bottom)
        with patch.object(self.module, 'field_window', side_effect=lambda title, desc, specs, validate: specs):
            specs = self.studio.settings(rect=self.studio.doc.box['rect'])
        fields = {item[0]: item[3] for item in specs}
        self.assertEqual(fields['bo'], '0.000')
        self.assertEqual(fields['to'], '0.000')
        self.assertEqual(fields['top'], 'L2')

    def test_new_settings_single_level_3000mm_fallback(self):
        level = types.SimpleNamespace(Name='L1', Id=1, UniqueId='L1', ProjectElevation=0)
        self.studio.levels = lambda: [level]
        self.studio.level_z = lambda value: value.ProjectElevation
        self.studio.view = types.SimpleNamespace(GenLevel=level)
        with patch.object(self.module, 'field_window', side_effect=lambda title, desc, specs, validate: specs):
            specs = self.studio.settings(rect=self.studio.doc.box['rect'])
        fields = {item[0]: item[3] for item in specs}
        self.assertEqual(fields['bo'], '0.000')
        self.assertEqual(fields['to'], '3000.000')

    def test_existing_settings_signed_offsets_and_report(self):
        bottom = types.SimpleNamespace(Name='L1', Id=1, UniqueId='L1', ProjectElevation=0)
        top = types.SimpleNamespace(Name='L2', Id=2, UniqueId='L2', ProjectElevation=10)
        self.studio.levels = lambda: [bottom, top]
        self.studio.level_z = lambda level: level.ProjectElevation
        box = dict(self.studio.doc.box, bottom=-1.0, top=11.0)
        with patch.object(self.module, 'field_window', side_effect=lambda title, desc, specs, validate: specs):
            specs = self.studio.settings(existing=box)
        fields = {item[0]: item[3] for item in specs}
        self.assertEqual(fields['bo'], '-304.800')
        self.assertEqual(fields['to'], '304.800')
        self.assertIn('Axis angle (internal X): 0.000 deg', self.module.report(box))

    def test_successful_transaction(self):
        self.assertEqual(self.studio.transaction('test',lambda:23),23)
        self.assertEqual(self.studio.doc.tx.status, Status.Committed)
        self.assertTrue(self.studio.doc.tx.disposed)

    def test_action_failure_rolls_back(self):
        def fail():
            raise ValueError('test')
        with self.assertRaises(ValueError):
            self.studio.transaction('test',fail)
        self.assertEqual(self.studio.doc.tx.status,Status.RolledBack)
        self.assertTrue(self.studio.doc.tx.disposed)

    def test_commit_rejection_no_success(self):
        self.studio.doc.commit_result=Status.RolledBack
        with self.assertRaises(RuntimeError):
            self.studio.transaction('test',lambda:True)

    def test_2023_height_mismatch_refuses(self):
        self.studio.version=2023
        with self.assertRaises(ValueError):
            self.studio.set_height_and_bottom(self.elem,-1,20)
        self.assertEqual(self.studio.doc.box['top'],10)

    def test_2023_matching_height_moves_only(self):
        self.studio.version=2023
        actual=self.studio.set_height_and_bottom(self.elem,-5,5)
        self.assertEqual((actual['bottom'],actual['top']),(-5,5))

    def test_2024_height_and_bottom(self):
        actual=self.studio.set_height_and_bottom(self.elem,-5,30)
        self.assertEqual((actual['bottom'],actual['top']),(-5,30))

    def test_draft_wrong_document_rejected(self):
        self.studio.get_draft=lambda:{'identity':['other',1]}
        self.studio.identity=lambda:['current',2]
        with self.assertRaises(ValueError):
            self.studio.current_draft()

    def test_draft_missing_rejected(self):
        self.studio.get_draft=lambda:None
        with self.assertRaises(ValueError):
            self.studio.current_draft()

if __name__ == '__main__':
    unittest.main()
