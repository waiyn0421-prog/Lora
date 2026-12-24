# -*- coding: utf-8 -*-
"""Align placed viewports across sheets without modifying view crops."""
__title__ = "Align\nViewports"
__author__ = "Lora"
import os
import sys
from pyrevit import DB, forms, revit, script

_lib = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'lib'))
if _lib not in sys.path:
    sys.path.insert(0, _lib)
from LoraCore import element_id_value, safe_text
from LoraViewportAlignment import (PAPER_TOL, close_xy, get_mapping, get_delta,
                                   check_editable, apply_batch)
TITLE = "Lora | Align Viewports"
logger = script.get_logger()

def alert(message):
    forms.alert(message, title=TITLE)

def pick(options, title, multi=False):
    return forms.SelectFromList.show(options, title=title, multiselect=multi,
                                     button_name="Continue", width=760, height=500)

def label(doc, viewport):
    sheet = doc.GetElement(viewport.SheetId)
    view = doc.GetElement(viewport.ViewId)
    if sheet is None or view is None:
        return None
    return u"{} | {} | {} | 1:{} | ID {}{}".format(
        safe_text(sheet.SheetNumber), safe_text(sheet.Name), safe_text(view.Name),
        view.Scale, element_id_value(viewport.Id), " | PINNED" if viewport.Pinned else "")

def main():
    doc, uidoc = revit.doc, revit.uidoc
    if doc is None or uidoc is None or doc.IsFamilyDocument or doc.IsReadOnly:
        alert("Open an editable Revit project.")
        return
    version = int(doc.Application.VersionNumber)
    if not 2023 <= version <= 2026:
        alert("This command targets Revit 2023-2026. Detected: {}".format(version))
        return
    if doc.IsModifiable:
        alert("Finish the current Revit edit or transaction before aligning.")
        return
    sheet = uidoc.ActiveView
    if not isinstance(sheet, DB.ViewSheet):
        alert("Open the reference sheet. Deactivate any active viewport first.")
        return
    viewports = {}
    for vp in DB.FilteredElementCollector(doc).OfClass(DB.Viewport).WhereElementIsNotElementType():
        name = label(doc, vp)
        if name:
            viewports[name] = vp
    reference_labels = sorted(k for k, vp in viewports.items() if vp.SheetId == sheet.Id)
    if not reference_labels:
        alert("No placed viewports found on this sheet.")
        return
    selected_ids = list(uidoc.Selection.GetElementIds())
    selected_refs = [k for k in reference_labels if viewports[k].Id in selected_ids]
    ref_label = selected_refs[0] if len(selected_refs) == 1 else pick(
        reference_labels, "Select the fixed reference viewport")
    if not ref_label:
        return
    reference = viewports[ref_label]
    model_option = "Model geometry (plans, matching scale and orientation)"
    center_option = "Viewport box center (any placed viewport)"
    selected_mode = pick([model_option, center_option], "Alignment method")
    if not selected_mode:
        return
    mode = "model" if selected_mode == model_option else "center"
    ref_mapping = get_mapping(doc, reference, mode, DB)
    axis_options = {"Both X and Y": "XY", "X only - horizontal": "X", "Y only - vertical": "Y"}
    direction = pick(["Both X and Y", "X only - horizontal", "Y only - vertical"], "Alignment axes")
    if not direction:
        return
    axis = axis_options[direction]
    # Other sheets only; avoids accidental overlap with reference on same sheet.
    target_labels = sorted(k for k, vp in viewports.items() if vp.SheetId != reference.SheetId)
    if not target_labels:
        alert("No target viewports on other sheets.")
        return
    chosen = pick(target_labels, "Select target viewports on other sheets", multi=True)
    if not chosen:
        return
    allow_pinned = False
    if any(viewports[k].Pinned for k in chosen):
        choice = pick(["Skip pinned viewports", "Temporarily unpin and restore pin"],
                      "Pinned viewport policy")
        if not choice:
            return
        allow_pinned = choice == "Temporarily unpin and restore pin"
    planned, skipped, already = [], [], []
    for key in chosen:
        vp = viewports[key]
        try:
            check_editable(doc, vp, DB, allow_pinned)
            delta = get_delta(ref_mapping, get_mapping(doc, vp, mode, DB), mode, axis)
            if close_xy(delta, (0.0, 0.0), PAPER_TOL):
                already.append(key)
            else:
                planned.append((vp, delta))
        except Exception as ex:
            skipped.append(u"{}: {}".format(key, safe_text(ex)))
    output = script.get_output()
    output.print_md("## Lora - Align Viewports | Preview")
    output.print_md("Reference: {}".format(ref_label))
    if planned:
        output.print_table(table_data=[[label(doc, vp).replace("|", "/"),
                                       round(d[0]*304.8, 2), round(d[1]*304.8, 2)]
                                      for vp, d in planned],
                           columns=["Target viewport", "Move X (paper mm)", "Move Y (paper mm)"])
    for item in skipped:
        print(u"SKIPPED: {}".format(item))
    for item in already:
        print(u"ALREADY ALIGNED: {}".format(item))
    if not planned:
        alert("No viewport moves to apply. See output for skipped or aligned items.")
        return
    # Selected target viewports across sheets may share a sheet and overlap.
    sheet_ids = [element_id_value(vp.SheetId) for vp, _ in planned]
    overlap = len(sheet_ids) != len(set(sheet_ids))
    note = ("\nMultiple targets share a sheet; they may overlap." if overlap else "")
    confirm = forms.alert(
        "{} viewport(s) will move. {} already aligned; {} skipped.\n"
        "Review the output preview (paper millimetres).\n"
        "Uses absolute sheet coordinates; verify title blocks, margins and overlaps.{}\n\n"
        "Apply changes?".format(len(planned), len(already), len(skipped), note),
        title=TITLE, yes=True, no=True)
    if not confirm:
        print("Cancelled; no changes made.")
        return
    apply_batch(doc, reference, planned, mode, axis, allow_pinned, DB)
    output.print_md("**Committed: {} viewport(s) aligned.**".format(len(planned)))
    alert("Aligned {} viewport(s). Skipped: {}. Already aligned: {}.\n"
          "One Undo reverses this batch.".format(len(planned), len(skipped), len(already)))

try:
    main()
except Exception as ex:
    logger.exception("Lora Align Viewports failed")
    alert(u"Alignment stopped.\n{}\n\nReview the pyRevit output for details. "
          "If an edit was attempted, check Revit Undo and the transaction result.".format(safe_text(ex)))
