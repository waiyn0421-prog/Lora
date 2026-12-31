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

def finite(values):
    return all(not math.isnan(float(v)) and not math.isinf(float(v)) for v in values)


def rectangle(values):
    """Validated paper-space rectangle: xmin, ymin, xmax, ymax."""
    if len(values) != 4 or not finite(values):
        raise ValueError("Invalid sheet rectangle")
    x0, y0, x1, y1 = tuple(float(v) for v in values)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("Empty or reversed sheet rectangle")
    return (x0, y0, x1, y1)


def viewport_rectangle(viewport):
    outline = viewport.GetBoxOutline()
    lo, hi = outline.MinimumPoint, outline.MaximumPoint
    return rectangle((lo.X, lo.Y, hi.X, hi.Y))


def sheet_rectangle(sheet):
    """ViewSheet.Outline is paper-space UV; unavailable bounds are unknown."""
    outline = sheet.Outline
    return rectangle((outline.Min.U, outline.Min.V, outline.Max.U, outline.Max.V))


def edge_anchor(bounds, anchors):
    x0, y0, x1, y1 = rectangle(bounds)
    if anchors is None or len(anchors) != 2:
        raise ValueError("Choose horizontal and vertical anchors")
    x = {"left": x0, "center": (x0+x1)/2.0, "right": x1}
    y = {"bottom": y0, "center": (y0+y1)/2.0, "top": y1}
    if anchors[0] not in x or anchors[1] not in y:
        raise ValueError("Invalid viewport edge anchor")
    return (x[anchors[0]], y[anchors[1]])


def moved_rectangle(bounds, delta):
    x0,y0,x1,y1 = rectangle(bounds)
    if len(delta) != 2 or not finite(delta):
        raise ValueError("Invalid movement")
    dx,dy = delta
    return rectangle((x0+dx,y0+dy,x1+dx,y1+dy))


def overlaps(a, b, tol=PAPER_TOL):
    a,b = rectangle(a),rectangle(b)
    return (min(a[2],b[2])-max(a[0],b[0]) > tol and
            min(a[3],b[3])-max(a[1],b[1]) > tol)


def outside(bounds, sheet, tol=PAPER_TOL):
    a,b = rectangle(bounds),rectangle(sheet)
    return (a[0]<b[0]-tol or a[1]<b[1]-tol or
            a[2]>b[2]+tol or a[3]>b[3]+tol)


def layout_warnings(items, deltas, sheets):
    """Pure advisory bounding-box preflight.
    items maps id -> (sheet_id, rectangle or None); deltas only moving ids.
    Compare simultaneous final positions, including stationary viewports.
    """
    result = dict((key, []) for key in deltas)
    if any(key not in items for key in deltas):
        raise ValueError("Moving viewport missing from layout inventory")
    final = {}
    by_sheet = {}
    for key,(sid,bounds) in items.items():
        final[key] = (moved_rectangle(bounds,deltas[key]) if key in deltas
                      and bounds is not None else bounds)
        by_sheet.setdefault(sid, []).append(key)
    for key in sorted(deltas):
        sid,_ = items[key]
        proposed = final[key]
        if proposed is None:
            result[key].append("Viewport box unavailable; layout cannot be checked")
            continue
        sheet = sheets.get(sid)
        if sheet is None:
            result[key].append("Sheet bounds unavailable; inspect manually")
        elif outside(proposed, sheet):
            result[key].append("Proposed box extends outside reported sheet outline")
        for other in sorted(by_sheet[sid]):
            if other == key:
                continue
            if final[other] is None:
                result[key].append("Cannot check viewport ID {} (box unavailable)".format(other))
            elif overlaps(proposed, final[other]):
                result[key].append("Possible overlap with viewport ID {}".format(other))
    return result


def get_mapping(doc, viewport, mode, DB, anchors=None):
    if mode == "model":
        return read_model_mapping(doc, viewport, DB)
    if mode == "center":
        return xy(viewport.GetBoxCenter())
    if mode == "edge":
        return edge_anchor(viewport_rectangle(viewport), anchors)
    raise ValueError("Unknown alignment mode")

def get_delta(reference, target, mode, axis):
    if mode == "model":
        return model_displacement(reference, target, axis)
    if mode in ("center", "edge"):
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

def apply_batch(doc, reference, planned, mode, axis, allow_pinned, DB, anchors=None):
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

    # Reject duplicate targets before opening a transaction.
    if len(set(vp.Id for vp, _ in planned)) != len(planned):
        raise ValueError("Duplicate target viewport")
    if not planned:
        raise ValueError("No viewport moves to apply")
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
        reference_map = get_mapping(doc, reference, mode, DB, anchors)
        reference_center = xy(reference.GetBoxCenter())
        expected_centers = []
        for viewport, expected_delta in planned:
            check_editable(doc, viewport, DB, allow_pinned)
            if viewport.Id == reference.Id:
                raise ValueError("Reference viewport cannot be a target")
            if hasattr(viewport, "SheetId") and viewport.SheetId == reference.SheetId:
                raise ValueError("Reference sheet cannot contain a target")
            delta = get_delta(reference_map, get_mapping(doc, viewport, mode, DB, anchors), mode, axis)
            if not close_xy(delta, expected_delta):
                raise RuntimeError("Viewport position changed since preview; run again")
            center = viewport.GetBoxCenter()
            was_pinned = viewport.Pinned
            expected_centers.append((viewport, (center.X+delta[0], center.Y+delta[1]), was_pinned))
            if was_pinned:
                viewport.Pinned = False
            viewport.SetBoxCenter(DB.XYZ(center.X + delta[0], center.Y + delta[1], center.Z))
            if was_pinned:
                viewport.Pinned = True
        doc.Regenerate()
        # Verify actual residual alignment, not merely successful API calls.
        fresh_reference = get_mapping(doc, reference, mode, DB, anchors)
        ref_before = reference_map[0] if mode == "model" else reference_map
        ref_after = fresh_reference[0] if mode == "model" else fresh_reference
        if not close_xy(ref_before, ref_after):
            raise RuntimeError("Reference moved unexpectedly")
        if not close_xy(reference_center, xy(reference.GetBoxCenter())):
            raise RuntimeError("Reference center moved unexpectedly")
        for viewport, expected_center, was_pinned in expected_centers:
            if not close_xy(expected_center, xy(viewport.GetBoxCenter())):
                raise RuntimeError("Viewport center verification failed; no changes kept")
            if viewport.Pinned != was_pinned:
                raise RuntimeError("Viewport pin verification failed; no changes kept")
            residual = get_delta(fresh_reference, get_mapping(doc, viewport, mode, DB, anchors), mode, axis)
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
