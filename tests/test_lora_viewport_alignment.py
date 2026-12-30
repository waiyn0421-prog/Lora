"""Pure Python and mocked transaction tests; no Autodesk runtime."""
import os
import sys
import unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
import LoraViewportAlignment as M

class Point(object):
    def __init__(self, x, y, z=0):
        self.X, self.Y, self.Z = x, y, z

class Status(object):
    Started = "Started"
    Committed = "Committed"
    RolledBack = "RolledBack"

class Options(object):
    def SetForcedModalHandling(self, value): pass
    def SetClearAfterRollback(self, value): pass
    def SetFailuresPreprocessor(self, value): self.preprocessor = value

class Transaction(object):
    def __init__(self, doc, title):
        self.doc = doc
        doc.transaction = self
        self.status = None
        self.disposed = False
    def Start(self):
        self.snapshot = [(v, v.center, v.Pinned) for v in self.doc.viewports]
        self.status = Status.Started
        return self.status
    def GetStatus(self): return self.status
    def GetFailureHandlingOptions(self): return Options()
    def SetFailureHandlingOptions(self, opts): self.options = opts
    def Commit(self):
        if self.doc.fail_commit:
            return self.RollBack()
        self.status = Status.Committed
        return self.status
    def RollBack(self):
        for v, center, pinned in self.snapshot:
            v.center, v.Pinned = center, pinned
        self.status = Status.RolledBack
        return self.status
    def Dispose(self): self.disposed = True

class DB(object):
    IFailuresPreprocessor = object
    Transaction = Transaction
    TransactionStatus = Status
    XYZ = Point

class VP(object):
    def __init__(self, id, x, y, pinned=False):
        self.Id = id
        self.center = Point(x, y)
        self.Pinned = pinned
        self.IsValidObject = True
        self.fail = False
        self.ignore = False
    def GetBoxCenter(self): return self.center
    def SetBoxCenter(self, value):
        if self.fail: raise RuntimeError("injected failure")
        if not self.ignore: self.center = value

class Doc(object):
    IsWorkshared = False
    def __init__(self, viewports):
        self.viewports = viewports
        self.fail_commit = False
    def Regenerate(self): pass

class AlignmentTests(unittest.TestCase):
    def test_axes(self):
        self.assertEqual(M.displacement((4, 8), (1, 2), "XY"), (3, 6))
        self.assertEqual(M.displacement((4, 8), (1, 2), "X"), (3, 0))
        self.assertEqual(M.displacement((4, 8), (1, 2), "Y"), (0, 6))
    def test_mapping_different_crop(self):
        r = ((2, 3), (.01, 0), (0, .01), (0, 0))
        t = ((.5, 1), (.01, 0), (0, .01), (0, 0))
        self.assertEqual(M.model_displacement(r, t, "XY"), (1.5, 2))
    def test_scale_rotation_rejected(self):
        r = ((2, 3), (.01, 0), (0, .01), (0, 0))
        for t in [((1, 1), (.02, 0), (0, .02), (0, 0)),
                  ((1, 1), (0, .01), (-.01, 0), (0, 0)),
                  ((1, 1), (.01, 0), (0, .01), (.01, 0))]:
            with self.assertRaises(ValueError):
                M.model_displacement(r, t, "XY")
    def test_bad_values(self):
        with self.assertRaises(ValueError):
            M.displacement((float("nan"), 0), (1, 1), "XY")
        with self.assertRaises(ValueError):
            M.displacement((1, 1), (1, 1), "bad")
    def setup_batch(self):
        r, a, b = VP(1, 4, 8), VP(2, 1, 2, True), VP(3, 2, 3)
        return Doc([r, a, b]), r, a, b
    def test_commit_and_pin_restore(self):
        d, r, a, b = self.setup_batch()
        M.apply_batch(d, r, [(a, (3, 6)), (b, (2, 5))], "center", "XY", True, DB)
        self.assertEqual(M.xy(a.center), (4, 8))
        self.assertEqual(M.xy(b.center), (4, 8))
        self.assertEqual(M.xy(r.center), (4, 8))
        self.assertTrue(a.Pinned)
        self.assertEqual(d.transaction.status, Status.Committed)
        self.assertTrue(d.transaction.disposed)
    def test_failure_rolls_back_all(self):
        d, r, a, b = self.setup_batch()
        b.fail = True
        with self.assertRaises(RuntimeError):
            M.apply_batch(d, r, [(a, (3, 6)), (b, (2, 5))], "center", "XY", True, DB)
        self.assertEqual(M.xy(a.center), (1, 2))
        self.assertTrue(a.Pinned)
        self.assertEqual(d.transaction.status, Status.RolledBack)
        self.assertTrue(d.transaction.disposed)
    def test_verification_rolls_back(self):
        d, r, a, b = self.setup_batch()
        b.ignore = True
        with self.assertRaises(RuntimeError):
            M.apply_batch(d, r, [(a, (3, 6)), (b, (2, 5))], "center", "XY", True, DB)
        self.assertEqual(M.xy(a.center), (1, 2))
        self.assertEqual(d.transaction.status, Status.RolledBack)
    def test_commit_failure(self):
        d, r, a, b = self.setup_batch()
        d.fail_commit = True
        with self.assertRaises(RuntimeError):
            M.apply_batch(d, r, [(a, (3, 6))], "center", "XY", True, DB)
        self.assertEqual(M.xy(a.center), (1, 2))
        self.assertTrue(d.transaction.disposed)
    def test_pinned_rejected(self):
        d, r, a, b = self.setup_batch()
        with self.assertRaises(ValueError):
            M.apply_batch(d, r, [(a, (3, 6))], "center", "XY", False, DB)
        self.assertTrue(a.Pinned)
        self.assertEqual(d.transaction.status, Status.RolledBack)
    def test_stale_preview(self):
        d, r, a, b = self.setup_batch()
        with self.assertRaises(RuntimeError):
            M.apply_batch(d, r, [(a, (2, 6))], "center", "XY", True, DB)
        self.assertEqual(M.xy(a.center), (1, 2))

if __name__ == "__main__":
    unittest.main()
