# -*- coding: utf-8 -*-
"""Pure V3 matching/arrangement math and guarded absolute movement.
Distances are internal paper feet. No pyRevit dependency; IronPython 2.7 syntax.
"""
import math
import re
import LoraViewportAlignment as a


def name_tokens(value):
    return set(re.findall(r"[^\W\d_]+", value.lower(), re.UNICODE))


def suggest_matches(refs, targets, existing, boxes):
    """Return conservative, one-to-one-per-sheet suggestions. No writes.
    Exact view type and scale are mandatory for automatic suggestions. A
    unique detail number, name, token similarity, or location breaks ties.
    Equal scores and competing claims remain unmapped, not arbitrarily paired.
    """
    result = dict(existing)
    reserved = set((r["sid"], result[r["id"]]) for r in targets if r["id"] in result)
    proposals = {}
    for t in targets:
        if t["id"] in result:
            continue
        candidates = []
        for r in refs:
            if (t["sid"], r["id"]) in reserved:
                continue
            if r["view_type"] != t["view_type"] or r["scale"] != t["scale"]:
                continue
            # Strong semantic cues precede location; suggest only unique best.
            detail = bool(t.get("detail") and t.get("detail") == r.get("detail"))
            exact = t["view_name"].strip().lower() == r["view_name"].strip().lower()
            rt, tt = name_tokens(r["view_name"]), name_tokens(t["view_name"])
            similarity = float(len(rt & tt)) / max(1, len(rt | tt))
            rb, tb = boxes.get(r["id"]), boxes.get(t["id"])
            dist = 0.0
            if rb is not None and tb is not None:
                rc, tc = a.edge_anchor(rb, ("center", "center")), a.edge_anchor(tb, ("center", "center"))
                dist = math.hypot(rc[0]-tc[0], rc[1]-tc[1])
            else:
                dist = float("inf")
            score = (int(detail), int(exact), round(similarity, 6),
                     -round(dist, 4) if not math.isinf(dist) else -1e100)
            candidates.append((score, r["id"]))
        candidates.sort(reverse=True)
        if candidates and (len(candidates) == 1 or candidates[0][0] != candidates[1][0]):
            key = (t["sid"], candidates[0][1])
            proposals.setdefault(key, []).append(t["id"])
    for key, ids in proposals.items():
        if len(ids) == 1:
            result[ids[0]] = key[1]
    return result


def distribution(boxes, axis, gap=None):
    """Equal edge gaps, not center gaps. X left-to-right; Y top-to-bottom.
    Auto keeps first and last outside extents; custom anchors first only.
    Refuse negative computed gaps, duplicate ordering ties, invalid bounds.
    """
    if axis not in ("X", "Y"):
        raise ValueError("Choose horizontal or vertical distribution")
    if len(boxes) < (3 if gap is None else 2):
        raise ValueError("Select at least three viewports for equal gaps, or two for custom spacing")
    spans = []
    for key, box in boxes.items():
        x0, y0, x1, y1 = a.rectangle(box)
        lo, hi = (x0, x1) if axis == "X" else (-y1, -y0)
        spans.append((lo, hi, key))
    spans.sort()
    if any(abs(spans[i][0]-spans[i-1][0]) <= a.PAPER_TOL for i in range(1,len(spans))):
        raise ValueError("Viewport order is ambiguous; separate leading edges first")
    if gap is None:
        # Leading and trailing viewport positions must remain fixed.
        gap = (spans[-1][1]-spans[0][0]-sum(hi-lo for lo,hi,_ in spans))/(len(spans)-1)
    if not a.finite((gap,)) or gap < -1e-10:
        raise ValueError("Not enough room for equal nonnegative gaps; try custom spacing")
    gap = max(0.0, gap)
    leading = spans[0][0]
    result = {}
    for lo, hi, key in spans:
        d = leading-lo
        result[key] = (d, 0.0) if axis == "X" else (0.0, -d)
        leading += hi-lo+gap
    return result


def label_anchor(vp, DB):
    """Sheet position of the label-line start, not text bounding-box anchor.
    Autodesk LabelOffset is relative to the lower left of an unrotated viewport.
    Rotated viewports and missing/empty label boxes are refused.
    """
    if vp.Rotation != getattr(DB.ViewportRotation, "None"):
        raise ValueError("Title alignment supports unrotated viewports only")
    outline = vp.GetLabelOutline()
    lo, hi = outline.MinimumPoint, outline.MaximumPoint
    a.rectangle((lo.X,lo.Y,hi.X,hi.Y))
    box = a.viewport_rectangle(vp)
    offset = a.xy(vp.LabelOffset)
    pos = (box[0]+offset[0], box[1]+offset[1])
    if not a.finite(pos):
        raise ValueError("Invalid viewport title position")
    return pos


def apply_arrangement(doc, preview, recalculate, DB):
    """Recalculate reviewed plan inside ONE transaction. Verify expected
    centers, pins, stationary references, actual alignment residuals and title
    line start; failure rolls back. recalculate returns value-only signature.
    """
    if not preview["planned"]:
        raise ValueError("No eligible movements")
    class RollbackOnFailure(DB.IFailuresPreprocessor):
        def __init__(self):
            self.messages = []
        def PreprocessFailures(self, accessor):
            for message in accessor.GetFailureMessages():
                self.messages.append(message.GetDescriptionText())
            return (DB.FailureProcessingResult.ProceedWithRollBack if self.messages
                    else DB.FailureProcessingResult.Continue)
    tx = DB.Transaction(doc, "Lora - Arrange Viewports")
    handler = RollbackOnFailure()
    try:
        if tx.Start() != DB.TransactionStatus.Started:
            raise RuntimeError("Could not start arrangement transaction")
        opt = tx.GetFailureHandlingOptions()
        opt.SetForcedModalHandling(True)
        opt.SetClearAfterRollback(True)
        opt.SetFailuresPreprocessor(handler)
        tx.SetFailureHandlingOptions(opt)
        fresh = recalculate()
        if fresh["signature"] != preview["signature"]:
            raise RuntimeError("Reviewed arrangement changed. Reopen Studio.")
        planned = fresh["planned"]
        if len(set(r["id"] for r in planned)) != len(planned):
            raise ValueError("Duplicate target viewport")
        for r in planned:
            vp, delta = r["vp"], r["delta"]
            a.check_editable(doc, vp, DB, fresh["allow_pinned"])
            pin = vp.Pinned
            if pin:
                vp.Pinned = False
            if r["kind"] == "title":
                o = vp.LabelOffset
                vp.LabelOffset = DB.XYZ(o.X+delta[0], o.Y+delta[1], o.Z)
            else:
                c = vp.GetBoxCenter()
                vp.SetBoxCenter(DB.XYZ(c.X+delta[0], c.Y+delta[1], c.Z))
            if pin:
                vp.Pinned = True
        doc.Regenerate()
        # Check all affected known centers/pins, including stationary viewports.
        # Also check each box (when available) and requested alignment residual.
        planned_by_id = dict((r["id"],r) for r in planned)
        for key, info in fresh["snapshot"].items():
            vp, center, box, pin = info
            r = planned_by_id.get(key)
            delta = r["delta"] if r and r["kind"] != "title" else (0.0,0.0)
            expected = (center[0]+delta[0], center[1]+delta[1])
            if not a.close_xy(expected, a.xy(vp.GetBoxCenter())) or vp.Pinned != pin:
                raise RuntimeError("Viewport movement/pin verification failed")
            if box is not None:
                final = a.viewport_rectangle(vp)
                expected_box = a.moved_rectangle(box,delta)
                if not (a.close_xy(final[:2],expected_box[:2]) and
                        a.close_xy(final[2:],expected_box[2:])):
                    raise RuntimeError("Viewport box changed unexpectedly")
        for r in planned:
            vp, kind = r["vp"],r["kind"]
            if kind == "title":
                if not a.close_xy(r["expected_label"], label_anchor(vp,DB)):
                    raise RuntimeError("Title position verification failed")
                ref_anchor = label_anchor(r["reference"],DB)
                if not a.close_xy(ref_anchor,r["reference_before"]):
                    raise RuntimeError("Reference title moved unexpectedly")
                residual = a.displacement(ref_anchor,label_anchor(vp,DB),r["axis"])
            elif kind == "pair":
                reference = r["reference"]
                refmap = a.get_mapping(doc,reference,r["mode"],DB,r["anchors"])
                if not a.close_xy(a.get_delta(r["reference_before"],refmap,r["mode"],"XY"),(0.0,0.0)):
                    raise RuntimeError("Reference mapping moved unexpectedly")
                residual = a.get_delta(refmap,a.get_mapping(doc,vp,r["mode"],DB,r["anchors"]),
                                       r["mode"],r["axis"])
            else:
                continue
            if not a.close_xy(residual,(0.0,0.0)):
                raise RuntimeError("Alignment residual verification failed")
        status = tx.Commit()
        if status != DB.TransactionStatus.Committed:
            raise RuntimeError("Arrangement was not committed: {}. {}".format(status,"; ".join(handler.messages)))
    finally:
        try:
            if tx.GetStatus() == DB.TransactionStatus.Started:
                tx.RollBack()
        finally:
            tx.Dispose()
