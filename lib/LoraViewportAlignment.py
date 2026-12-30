# -*- coding: utf-8 -*-
"""Lora viewport alignment math and Revit transaction adapter.
IronPython 2.7 compatible source; distances are internal paper feet.
"""
import math

PAPER_TOL = 0.1 / 304.8  # 0.1 mm on sheet
BASIS_TOL = 1e-8

def close_xy(a, b, tol=PAPER_TOL):
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol

def displacement(reference, target, axis):
    """Reference and target are sheet XY tuples."""
    if axis not in ("XY", "X", "Y"):
        raise ValueError("Unknown alignment axis")
    values = tuple(reference) + tuple(target)
    if any(math.isnan(v) or math.isinf(v) for v in values):
        raise ValueError("Non-finite sheet coordinates")
    return (reference[0] - target[0] if axis != "Y" else 0.0,
            reference[1] - target[1] if axis != "X" else 0.0)

def model_displacement(reference, target, axis):
    """Affine transform: (sheet origin, projected model X, Y, Z basis XY).
    Matching horizontal mappings make the translation independent of model point,
    crop extent and level height. No arbitrary out-of-crop point is projected.
    """
    if len(reference) != 4 or len(target) != 4:
        raise ValueError("Invalid transform")
    for basis in (reference[3], target[3]):
        if not close_xy(basis, (0.0, 0.0), BASIS_TOL):
            raise ValueError("Only horizontal plan mappings are supported")
    for a, b in zip(reference[1:], target[1:]):
        if not close_xy(a, b, BASIS_TOL):
            raise ValueError("Different scale or sheet orientation; cannot model-align by translation")
    return displacement(reference[0], target[0], axis)

def xy(point):
    return (float(point.X), float(point.Y))

def read_model_mapping(doc, viewport, DB):
    view = doc.GetElement(viewport.ViewId)
    if not isinstance(view, DB.ViewPlan):
        raise ValueError("Model alignment supports plan views only")
    if not viewport.HasViewportTransforms():
        raise ValueError("No viewport projection transform")
    transforms = list(view.GetModelToProjectionTransforms())
    if len(transforms) != 1:
        raise ValueError("Split crop or unavailable projection transform")
    model_to_projection = transforms[0].GetModelToProjectionTransform()
    projection_to_sheet = viewport.GetProjectionToSheetTransform()
    combined = projection_to_sheet.Multiply(model_to_projection)
    return (xy(combined.Origin), xy(combined.BasisX),
            xy(combined.BasisY), xy(combined.BasisZ))

def get_mapping(doc, viewport, mode, DB):
    if mode == "model":
        return read_model_mapping(doc, viewport, DB)
    if mode == "center":
        return xy(viewport.GetBoxCenter())
    raise ValueError("Unknown alignment mode")

def get_delta(reference, target, mode, axis):
    if mode == "model":
        return model_displacement(reference, target, axis)
    if mode == "center":
        return displacement(reference, target, axis)
    raise ValueError("Unknown alignment mode")

def check_editable(doc, viewport, DB, allow_pinned):
    if not viewport.IsValidObject:
        raise ValueError("Viewport is no longer valid")
    if viewport.Pinned and not allow_pinned:
        raise ValueError("Pinned viewport (skip policy)")
    if doc.IsWorkshared:
        status = DB.WorksharingUtils.GetCheckoutStatus(doc, viewport.Id)
        if status == DB.CheckoutStatus.OwnedByOtherUser:
            raise ValueError("Viewport is owned by another user")

def apply_batch(doc, reference, planned, mode, axis, allow_pinned, DB):
    """Move only explicitly planned viewport elements, atomically.
    planned: list of (viewport, preflight delta); return None on success.
    """
    class RollbackOnFailure(DB.IFailuresPreprocessor):
        def __init__(self):
            self.messages = []
        def PreprocessFailures(self, accessor):
            for message in accessor.GetFailureMessages():
                self.messages.append(message.GetDescriptionText())
            if self.messages:
                return DB.FailureProcessingResult.ProceedWithRollBack
            return DB.FailureProcessingResult.Continue

    failure_handler = RollbackOnFailure()
    transaction = DB.Transaction(doc, "Lora - Align Viewports")
    try:
        if transaction.Start() != DB.TransactionStatus.Started:
            raise RuntimeError("Could not start alignment transaction")
        options = transaction.GetFailureHandlingOptions()
        options.SetForcedModalHandling(True)
        options.SetClearAfterRollback(True)
        options.SetFailuresPreprocessor(failure_handler)
        transaction.SetFailureHandlingOptions(options)
        reference_map = get_mapping(doc, reference, mode, DB)
        for viewport, expected_delta in planned:
            check_editable(doc, viewport, DB, allow_pinned)
            if viewport.Id == reference.Id:
                raise ValueError("Reference viewport cannot be a target")
            delta = get_delta(reference_map, get_mapping(doc, viewport, mode, DB), mode, axis)
            if not close_xy(delta, expected_delta):
                raise RuntimeError("Viewport position changed since preview; run again")
            center = viewport.GetBoxCenter()
            was_pinned = viewport.Pinned
            if was_pinned:
                viewport.Pinned = False
            viewport.SetBoxCenter(DB.XYZ(center.X + delta[0], center.Y + delta[1], center.Z))
            if was_pinned:
                viewport.Pinned = True
        doc.Regenerate()
        # Verify actual residual alignment, not merely successful API calls.
        fresh_reference = get_mapping(doc, reference, mode, DB)
        ref_before = reference_map[0] if mode == "model" else reference_map
        ref_after = fresh_reference[0] if mode == "model" else fresh_reference
        if not close_xy(ref_before, ref_after):
            raise RuntimeError("Reference moved unexpectedly")
        for viewport, _ in planned:
            residual = get_delta(fresh_reference, get_mapping(doc, viewport, mode, DB), mode, axis)
            if not close_xy(residual, (0.0, 0.0)):
                raise RuntimeError("Alignment verification failed; no changes kept")
        status = transaction.Commit()
        if status != DB.TransactionStatus.Committed:
            raise RuntimeError("Transaction not committed: {}. {}".format(
                status, "; ".join(failure_handler.messages)))
    finally:
        # Cover failures in calculations, SetBoxCenter, regeneration and commit.
        try:
            if transaction.GetStatus() == DB.TransactionStatus.Started:
                transaction.RollBack()
        finally:
            transaction.Dispose()
