# -*- coding: utf-8 -*-
"""Single-window, read-only viewport preflight followed by one guarded batch.

Revit 2023-2026 / pyRevit IronPython 2.7 targets; live host qualification pending.
No writes occur inside the Studio dialog. The command rechecks the preview
after the dialog closes, then passes only approved movements to the engine.
"""
from __future__ import print_function
import codecs
from pyrevit import DB, revit, script
from LoraCore import element_id_value, safe_text
from LoraDialogTheme import lora_alert
import LoraViewportAlignment as a
import LoraViewportArrangement as arrange
from System.Windows.Markup import XamlReader
from System.Windows.Controls import Canvas

TITLE = "Lora | View Aligner Studio 3.0"
NS = "http://schemas.microsoft.com/winfx/2006/xaml/presentation"
PAGE_SIZE = 80
METHODS = ("model", "center", "edge")
AXES = ("XY", "X", "Y")
HORIZONTAL = ("left", "center", "right")
VERTICAL = ("top", "center", "bottom")
WORKFLOWS = ("single", "multi", "layout", "local", "dist_x", "dist_y", "title")
PAIR_WORKFLOWS = ("multi", "layout")
LOCAL_WORKFLOWS = ("local", "dist_x", "dist_y", "title")


def alert(message, warning=False):
    lora_alert(message, title=TITLE, warn_icon=warning)


def eid(element_id):
    value = element_id_value(element_id)
    if value is None:
        raise ValueError("Unreadable Revit element ID")
    return value


def optional_rect(fn, elem):
    try:
        return fn(elem)
    except Exception:
        return None


def scale_text(view):
    try:
        n = int(view.Scale)
        return "1:{}".format(n) if n > 0 else "N/A"
    except Exception:
        return "N/A"


def collect(doc):
    rows = {}
    for vp in DB.FilteredElementCollector(doc).OfClass(DB.Viewport).WhereElementIsNotElementType():
        key, sid = eid(vp.Id), eid(vp.SheetId)
        sheet, view = doc.GetElement(vp.SheetId), doc.GetElement(vp.ViewId)
        # An unreadable viewport still participates in layout checks.
        sheet_no = safe_text(sheet.SheetNumber) if sheet is not None else "Unknown sheet"
        sheet_name = safe_text(sheet.Name) if sheet is not None else ""
        view_name = safe_text(view.Name) if view is not None else "Unknown view"
        view_type = safe_text(view.ViewType) if view is not None else "Unknown"
        level = ""
        try:
            if view.GenLevel is not None:
                level = safe_text(view.GenLevel.Name)
        except Exception:
            pass
        scale = scale_text(view)
        detail = ""
        try:
            param = vp.get_Parameter(DB.BuiltInParameter.VIEWPORT_DETAIL_NUMBER)
            detail = safe_text(param.AsString()) if param is not None else ""
        except Exception:
            pass
        pinned = bool(vp.Pinned)
        label = u"{} | {} | {} | {} | ID {}{}".format(
            sheet_no, view_name, view_type, scale, key, " | PINNED" if pinned else "")
        rows[key] = dict(id=key, uid=safe_text(vp.UniqueId), sid=sid, sheet=sheet,
                         vp=vp, sheet_no=sheet_no, sheet_name=sheet_name,
                         view_name=view_name, view_type=view_type, scale=scale,
                         level=level, detail=detail, pinned=pinned, label=label,
                         searchable=u" ".join((label, sheet_name, level)).lower(),
                         readable=sheet is not None and view is not None)
    return rows


def sort_key(row):
    return (row["sheet_no"].lower(), row["view_name"].lower(), row["id"])


def filtered_rows(rows, query="", sheet=None, view_type=None, scale=None):
    tokens = safe_text(query).lower().split()
    return sorted((r for r in rows if
                   (sheet is None or r["sid"] == sheet) and
                   (view_type is None or r["view_type"] == view_type) and
                   (scale is None or r["scale"] == scale) and
                   all(token in r["searchable"] for token in tokens)), key=sort_key)


def make_preview(doc, rows, ref_id, chosen, mode, axis, anchors, allow_pinned):
    """Read-only plan. All selected rows get an explicit outcome."""
    if mode not in METHODS or axis not in AXES:
        raise ValueError("Invalid alignment method or axes")
    if ref_id not in rows or not rows[ref_id]["readable"]:
        raise ValueError("Reference viewport is unavailable")
    if not chosen:
        raise ValueError("Select at least one target viewport")
    if not set(chosen).issubset(rows):
        raise ValueError("A selected viewport is missing; reopen Studio")
    reference = rows[ref_id]
    ref_mapping = a.get_mapping(doc, reference["vp"], mode, DB, anchors)
    planned, results, deltas = [], [], {}
    affected = set(rows[k]["sid"] for k in chosen)
    # Read actual boxes only for the selected sheets, including stationary
    # viewports. Snapshot every one for stale-preview detection.
    items, sheets = {}, {}
    for key, row in rows.items():
        if row["sid"] in affected:
            items[key] = (row["sid"], optional_rect(a.viewport_rectangle, row["vp"]))
            if row["sid"] not in sheets:
                sheets[row["sid"]] = optional_rect(a.sheet_rectangle, row["sheet"])
    for row in sorted((rows[k] for k in chosen), key=sort_key):
        key, vp = row["id"], row["vp"]
        result = dict(id=key, label=row["label"], status="Skipped", delta=None,
                      reason="", warnings=[], before=items[key][1], after=None,
                      sheet=sheets.get(row["sid"]))
        try:
            if row["sid"] == reference["sid"] or key == ref_id:
                raise ValueError("Reference sheet is excluded")
            if not row["readable"]:
                raise ValueError("Sheet or view unavailable")
            a.check_editable(doc, vp, DB, allow_pinned)
            delta = a.get_delta(ref_mapping, a.get_mapping(doc, vp, mode, DB, anchors), mode, axis)
            result["delta"] = delta
            if a.close_xy(delta, (0.0, 0.0)):
                result["status"] = "Already aligned"
                result["after"] = result["before"]
            else:
                if result["before"] is not None:
                    result["after"] = a.moved_rectangle(result["before"], delta)
                result["status"] = "Ready"
                planned.append((vp, delta))
                deltas[key] = delta
        except Exception as exc:
            result["reason"] = safe_text(exc)
        results.append(result)
    warnings = a.layout_warnings(items, deltas, sheets)
    for result in results:
        result["warnings"] = warnings.get(result["id"], [])
    # A complete, value-only signature. Same numeric ID reused for a
    # different UniqueId or any movement/status/layout change is rejected.
    signature = (
        reference["uid"], reference["sid"], ref_mapping,
        a.xy(reference["vp"].GetBoxCenter()), bool(reference["vp"].Pinned),
        tuple((key, rows[key]["uid"], rows[key]["pinned"], items[key])
              for key in sorted(items)),
        tuple(sorted(sheets.items())),
        tuple((r["id"], r["status"], r["delta"], r["reason"], tuple(r["warnings"]))
              for r in results))
    return dict(ref=reference["vp"], planned=planned, results=results, signature=signature,
                warning_count=sum(bool(r["warnings"]) for r in results),
                ready=len(planned), aligned=sum(r["status"] == "Already aligned" for r in results),
                skipped=sum(r["status"] == "Skipped" for r in results))



def make_arrangement_preview(doc, rows, active_sid, chosen, workflow, ref_id,
                             mode, axis, anchors, allow_pinned, assignments, spacing):
    """Plan new V3 workflows without changing Revit. Every target has an outcome."""
    if workflow not in WORKFLOWS[1:] or mode not in METHODS or axis not in AXES:
        raise ValueError("Invalid arrangement settings")
    if not chosen or not set(chosen).issubset(rows):
        raise ValueError("Select existing target viewports")
    local = workflow in LOCAL_WORKFLOWS
    if any((rows[k]["sid"] == active_sid) != local for k in chosen):
        raise ValueError("Selected viewports are outside the workflow scope")
    refs = dict((k,r) for k,r in rows.items() if r["sid"] == active_sid and r["readable"])
    if not refs or ref_id not in refs:
        raise ValueError("Reference sheet changed or is empty")
    if workflow in ("local","title") and ref_id in chosen:
        raise ValueError("The fixed reference cannot be a target")
    if workflow == "layout":
        mode, axis, anchors = "center", "XY", ("center","center")
    elif workflow == "local":
        mode = "edge"
    if workflow == "title" and axis == "XY":
        raise ValueError("Choose X or Y for title-line alignment")
    affected = set(rows[k]["sid"] for k in chosen) | {active_sid}
    items, sheets, snapshot = {}, {}, {}
    for key,r in rows.items():
        if r["sid"] in affected:
            vp = r["vp"]
            box = optional_rect(a.viewport_rectangle,vp)
            items[key] = (r["sid"],box)
            sheets[r["sid"]] = optional_rect(a.sheet_rectangle,r["sheet"])
            snapshot[key] = (vp,a.xy(vp.GetBoxCenter()),box,bool(vp.Pinned))
    results, planned, deltas = [], [], {}
    distribution = None
    if workflow in ("dist_x","dist_y"):
        gap = None if spacing.strip() == "" else float(spacing)/304.8
        if gap is not None and (not a.finite((gap,)) or gap < 0):
            raise ValueError("Spacing must be a finite nonnegative paper mm value")
        distribution = arrange.distribution(dict((k,items[k][1]) for k in chosen),
                                             "X" if workflow == "dist_x" else "Y",gap)
    pair_map = dict((k,assignments.get(k)) for k in chosen) if workflow in PAIR_WORKFLOWS else {}
    claims = {}
    for k,rid in pair_map.items():
        if rid is not None:
            claims.setdefault((rows[k]["sid"],rid),[]).append(k)
    incomplete = set()
    if workflow == "layout":
        if len(refs) != sum(r["sid"] == active_sid for r in rows.values()):
            raise ValueError("Reference sheet contains unreadable viewports")
        for sid in affected - {active_sid}:
            keys = set(k for k,r in rows.items() if r["sid"] == sid)
            picked = keys & set(chosen)
            mapped = [pair_map.get(k) for k in picked]
            if picked != keys or set(mapped) != set(refs) or len(mapped) != len(refs):
                incomplete.add(sid)
    reference_proof = {}
    for r in sorted((rows[k] for k in chosen), key=sort_key):
        k,vp,sid = r["id"],r["vp"],r["sid"]
        result = dict(id=k,label=r["label"],status="Skipped",delta=None,reason="",
                      warnings=[],before=items[k][1],after=None,sheet=sheets[sid])
        results.append(result)
        try:
            if not r["readable"]:
                raise ValueError("Sheet or view unavailable")
            kind, reference = "distribution", None
            if distribution is not None:
                delta = distribution[k]
            else:
                rid = pair_map.get(k) if workflow in PAIR_WORKFLOWS else ref_id
                if rid not in refs:
                    raise ValueError("Unmapped; choose a reference viewport")
                reference = refs[rid]["vp"]
                result["label"] += u"  |  Ref: "+refs[rid]["view_name"]+u" (ID {})".format(rid)
                if sid in incomplete:
                    raise ValueError("Full layout requires every viewport and a one-to-one match")
                if workflow in PAIR_WORKFLOWS and len(claims[(sid,rid)]) != 1:
                    raise ValueError("Duplicate reference assignment on this sheet")
                if workflow == "title":
                    kind = "title"
                    refmap = arrange.label_anchor(reference,DB)
                    tm = arrange.label_anchor(vp,DB)
                    delta = a.displacement(refmap,tm,axis)
                    expected_label = (tm[0]+delta[0],tm[1]+delta[1])
                    reference_proof[k] = (rid,kind,refmap,tm)
                else:
                    kind = "pair"
                    refmap = a.get_mapping(doc,reference,mode,DB,anchors)
                    tm = a.get_mapping(doc,vp,mode,DB,anchors)
                    delta = a.get_delta(refmap,tm,mode,axis)
                    reference_proof[k] = (rid,kind,refmap,tm)
            result["delta"] = delta
            if a.close_xy(delta,(0.0,0.0)):
                result["status"],result["after"] = "Already aligned",result["before"]
                continue
            a.check_editable(doc,vp,DB,allow_pinned)
            move = dict(id=k,vp=vp,delta=delta,kind=kind,reference=reference,
                        mode=mode,axis=axis,anchors=anchors)
            if kind == "title":
                move["expected_label"] = expected_label
                move["reference_before"] = refmap
                result["warnings"].append("Title-line start only; label/title conflicts require visual inspection")
                result["after"] = result["before"]
            else:
                if kind == "pair":
                    move["reference_before"] = refmap
                deltas[k] = delta
                if result["before"] is not None:
                    result["after"] = a.moved_rectangle(result["before"],delta)
            result["status"] = "Ready"
            planned.append(move)
        except Exception as exc:
            result["reason"] = safe_text(exc)
    # Do not partially arrange a distribution or transfer an incomplete sheet.
    bad_sheets = set(rows[r["id"]]["sid"] for r in results if r["status"] == "Skipped")
    if workflow == "layout" or distribution is not None:
        for r in results:
            if rows[r["id"]]["sid"] in bad_sheets and r["status"] == "Ready":
                r.update(status="Skipped",reason="Another required viewport was skipped; group not moved",
                         delta=None,after=None,warnings=[])
        planned = [r for r in planned if rows[r["id"]]["sid"] not in bad_sheets]
        deltas = dict((k,v) for k,v in deltas.items() if rows[k]["sid"] not in bad_sheets)
    warnings = a.layout_warnings(items,deltas,sheets)
    for r in results:
        r["warnings"].extend(warnings.get(r["id"],[]))
    signature = (
        workflow,active_sid,ref_id,mode,axis,anchors,allow_pinned,spacing,
        tuple(sorted(pair_map.items())),
        tuple((k,rows[k]["uid"],rows[k]["sid"],v[1],v[2],v[3]) for k,v in sorted(snapshot.items())),
        tuple(sorted(sheets.items())),tuple(sorted(reference_proof.items())),
        tuple((r["id"],r["status"],r["delta"],r["reason"],tuple(r["warnings"])) for r in results))
    return dict(planned=planned,results=results,signature=signature,snapshot=snapshot,
                allow_pinned=allow_pinned,ready=len(planned),
                aligned=sum(r["status"]=="Already aligned" for r in results),
                skipped=sum(r["status"]=="Skipped" for r in results),
                warning_count=sum(bool(r["warnings"]) for r in results))


def mm_text(delta):
    if delta is None:
        return u"X —  |  Y —"
    return u"X %+.2f mm  |  Y %+.2f mm" % (float(delta[0])*304.8, float(delta[1])*304.8)


def fill_combo(control, choices, default=0):
    control.Items.Clear()
    for label in choices:
        control.Items.Add(safe_text(label))
    control.SelectedIndex = default


def text_block(text, color="#F3F5FF"):
    item = XamlReader.Parse('<TextBlock xmlns="%s" TextWrapping="Wrap" Foreground="%s"/>' % (NS, color))
    item.Text = safe_text(text)
    return item


def draw_box(canvas, bounds, project, stroke, fill, dash=False):
    x0,y0,x1,y1 = bounds
    left, top = project(x0,y1)
    right, bottom = project(x1,y0)
    shape = XamlReader.Parse('<Rectangle xmlns="%s" Stroke="%s" Fill="%s" StrokeThickness="1.5" %s/>' %
                             (NS, stroke, fill, 'StrokeDashArray="4,3"' if dash else ""))
    shape.Width, shape.Height = max(0.5,right-left), max(0.5,bottom-top)
    Canvas.SetLeft(shape, left)
    Canvas.SetTop(shape, top)
    canvas.Children.Add(shape)


class Studio(object):
    def __init__(self, doc, uidoc, rows, xaml_path):
        self.doc, self.uidoc, self.rows = doc, uidoc, rows
        self.active_sid = eid(uidoc.ActiveView.Id)
        self.refs = sorted((r for r in rows.values() if r["sid"] == self.active_sid
                            and r["readable"]), key=sort_key)
        self.targets = [r for r in rows.values() if r["readable"]]
        self.assignments = {}
        if not self.refs:
            raise ValueError("No placed reference viewport on this sheet")
        self.chosen, self.page, self.filtered = set(), 0, []
        self.preview_data, self.result = None, None
        self.refreshing = False
        with codecs.open(xaml_path, "r", "utf-8") as handle:
            self.window = XamlReader.Parse(handle.read())
        self.controls = dict((name, self.window.FindName(name)) for name in (
            "Workflow", "Spacing", "Suggest", "Reference", "ReferenceInfo", "Method", "Axis", "Horizontal", "Vertical",
            "AllowPinned", "Search", "SheetFilter", "TypeFilter", "ScaleFilter", "Targets",
            "SelectionCount", "AllFiltered", "Clear", "Previous", "Next", "PreviewRows",
            "Summary", "Diagram", "DiagramCaption", "Acknowledge", "Status", "Preview", "Apply", "Cancel"))
        c = self.controls
        selected = set(eid(i) for i in uidoc.Selection.GetElementIds())
        selected_refs = [i for i,r in enumerate(self.refs) if r["id"] in selected]
        fill_combo(c["Workflow"], ["Single reference across sheets", "Multiple reference viewports",
            "Complete reference sheet layout", "Align on active sheet", "Distribute horizontally",
            "Distribute vertically", "Align title lines on active sheet"])
        fill_combo(c["Reference"], [r["label"] for r in self.refs],
                   selected_refs[0] if len(selected_refs) == 1 else 0)
        # Preferences are harmless UI defaults only; never persist targets or
        # the temporarily-unpin policy.
        old_mode, old_axis, old_h, old_v = 0,0,1,1
        try:
            cfg = script.get_config()
            old_mode = METHODS.index(getattr(cfg, "align_mode", "model"))
            old_axis = AXES.index(getattr(cfg, "align_axis", "XY"))
            old_h = HORIZONTAL.index(getattr(cfg, "align_horizontal", "center"))
            old_v = VERTICAL.index(getattr(cfg, "align_vertical", "center"))
        except Exception:
            pass
        fill_combo(c["Method"], ["Model geometry (plans)", "Viewport center", "Viewport edges"], old_mode)
        fill_combo(c["Axis"], ["XY - Both", "X - Horizontal", "Y - Vertical"], old_axis)
        fill_combo(c["Horizontal"], ["Left", "Center", "Right"], old_h)
        fill_combo(c["Vertical"], ["Top", "Center", "Bottom"], old_v)
        sheets = dict((r["sid"], r["sheet_no"]+u" | "+r["sheet_name"]) for r in self.targets)
        self.sheet_keys = [None]+sorted(sheets, key=lambda k:(sheets[k].lower(),k))
        self.types = [None]+sorted(set(r["view_type"] for r in self.targets))
        self.scales = [None]+sorted(set(r["scale"] for r in self.targets))
        fill_combo(c["SheetFilter"], ["All sheets"]+[sheets[k] for k in self.sheet_keys[1:]])
        fill_combo(c["TypeFilter"], ["All view types"]+self.types[1:])
        fill_combo(c["ScaleFilter"], ["All scales"]+self.scales[1:])
        c["Workflow"].SelectionChanged += self.workflow_changed
        c["Spacing"].TextChanged += self.settings_changed
        c["Suggest"].Click += self.suggest
        for name in ("Reference","Method","Axis","Horizontal","Vertical"):
            c[name].SelectionChanged += self.settings_changed
        c["AllowPinned"].Checked += self.settings_changed
        c["AllowPinned"].Unchecked += self.settings_changed
        c["Search"].TextChanged += self.filter_changed
        for name in ("SheetFilter","TypeFilter","ScaleFilter"):
            c[name].SelectionChanged += self.filter_changed
        c["AllFiltered"].Click += self.select_filtered
        c["Clear"].Click += self.clear
        c["Previous"].Click += self.previous
        c["Next"].Click += self.next
        c["Preview"].Click += self.preview
        c["Apply"].Click += self.accept
        c["PreviewRows"].SelectionChanged += self.draw
        c["Acknowledge"].Checked += self.acknowledge
        c["Acknowledge"].Unchecked += self.acknowledge
        self.workflow_changed()

    def workflow(self):
        return WORKFLOWS[self.controls["Workflow"].SelectedIndex]

    def workflow_changed(self, sender=None, args=None):
        c = self.controls
        self.chosen.clear()
        self.assignments.clear()
        if self.workflow() == "title":
            c["Axis"].SelectedIndex = 1
        if self.workflow() == "local":
            c["Method"].SelectedIndex = 2
        c["SheetFilter"].SelectedIndex = 0
        c["TypeFilter"].SelectedIndex = 0
        c["ScaleFilter"].SelectedIndex = 0
        self.settings_changed()
        self.filter_changed()

    def settings(self):
        c = self.controls
        return (self.refs[c["Reference"].SelectedIndex]["id"],
                METHODS[c["Method"].SelectedIndex], AXES[c["Axis"].SelectedIndex],
                (HORIZONTAL[c["Horizontal"].SelectedIndex], VERTICAL[c["Vertical"].SelectedIndex]),
                bool(c["AllowPinned"].IsChecked))

    def invalidate(self, message="Preview required. No model changes made."):
        self.preview_data = None
        c = self.controls
        c["Apply"].IsEnabled = False
        c["Acknowledge"].IsChecked = False
        c["Acknowledge"].IsEnabled = False
        c["PreviewRows"].Items.Clear()
        c["Diagram"].Children.Clear()
        c["DiagramCaption"].Text = "Choose a preview row to inspect its movement."
        c["Summary"].Text = "Select targets and preview. No model changes."
        c["Status"].Text = message

    def settings_changed(self, sender=None, args=None):
        c = self.controls
        ref_id, mode, axis, _, _ = self.settings()
        r = self.rows[ref_id]
        workflow = self.workflow()
        c["Reference"].IsEnabled = workflow in ("single","local","title")
        c["Method"].IsEnabled = workflow in ("single","multi")
        c["Axis"].IsEnabled = workflow in ("single","multi","local","title")
        c["Horizontal"].IsEnabled = (workflow == "local" or (workflow in ("single","multi") and mode == "edge")) and axis != "Y"
        c["Vertical"].IsEnabled = (workflow == "local" or (workflow in ("single","multi") and mode == "edge")) and axis != "X"
        c["Spacing"].IsEnabled = workflow in ("dist_x","dist_y")
        c["Suggest"].IsEnabled = workflow in PAIR_WORKFLOWS
        if workflow in PAIR_WORKFLOWS:
            c["ReferenceInfo"].Text = "Select targets; use Suggest matches or choose a reference in each target row."
        elif workflow in ("dist_x","dist_y"):
            c["ReferenceInfo"].Text = "Select viewports on this sheet. Blank spacing = equal gaps; custom mm anchors first."
        else:
            c["ReferenceInfo"].Text = u"{} • {} • {} • Fixed reference".format(r["sheet_name"],r["view_type"],r["scale"])
        if workflow in ("local","title"):
            self.chosen.discard(ref_id)
        self.invalidate()
        self.filter_changed()

    def scoped_rows(self):
        workflow = self.workflow()
        ref_id = self.settings()[0]
        return [r for r in self.targets if (r["sid"] == self.active_sid) == (workflow in LOCAL_WORKFLOWS)
                and not (workflow in ("local","title") and r["id"] == ref_id)]

    def suggest(self,sender,args):
        selected = [self.rows[k] for k in self.chosen]
        if not selected:
            self.controls["Status"].Text = "Check target viewports before suggesting matches."
            return
        boxes = dict((r["id"],optional_rect(a.viewport_rectangle,r["vp"])) for r in self.refs+selected)
        self.assignments.update(arrange.suggest_matches(self.refs,selected,self.assignments,boxes))
        self.invalidate("Suggestions added for checked targets. Review or override each mapping.")
        self.render_targets()

    def mapping_changed(self,sender,args):
        if self.refreshing:
            return
        key,index = int(sender.Tag),sender.SelectedIndex
        if index > 0:
            self.assignments[key] = self.refs[index-1]["id"]
        else:
            self.assignments.pop(key,None)
        self.invalidate()

    def filter_changed(self, sender=None, args=None):
        c = self.controls
        self.filtered = filtered_rows(self.scoped_rows(), c["Search"].Text,
            self.sheet_keys[c["SheetFilter"].SelectedIndex],
            self.types[c["TypeFilter"].SelectedIndex], self.scales[c["ScaleFilter"].SelectedIndex])
        self.page = 0
        self.render_targets()

    def update_count(self):
        c = self.controls
        total = len(self.filtered)
        start = self.page*PAGE_SIZE
        shown = "{}-{}".format(start+1, min(start+PAGE_SIZE,total)) if total else "0"
        filtered_selected = sum(r["id"] in self.chosen for r in self.filtered)
        c["SelectionCount"].Text = "{} selected ({} outside filter) | showing {} of {} matches".format(
            len(self.chosen), len(self.chosen)-filtered_selected, shown,total)
        c["Previous"].IsEnabled = self.page > 0
        c["Next"].IsEnabled = start+PAGE_SIZE < total
        c["AllFiltered"].IsEnabled = total > 0
        c["Clear"].IsEnabled = bool(self.chosen)
        c["Preview"].IsEnabled = bool(self.chosen)

    def render_targets(self):
        c = self.controls
        self.refreshing = True
        try:
            c["Targets"].Items.Clear()
            for row in self.filtered[self.page*PAGE_SIZE:(self.page+1)*PAGE_SIZE]:
                cb = XamlReader.Parse('<CheckBox xmlns="%s" Foreground="#F3F5FF" Padding="3" VerticalContentAlignment="Center"/>' % NS)
                cb.Tag = row["id"]
                cb.Content = text_block(row["label"], "#A5B0CC" if row["pinned"] else "#F3F5FF")
                cb.IsChecked = row["id"] in self.chosen
                cb.Checked += self.toggle
                cb.Unchecked += self.toggle
                if self.workflow() in PAIR_WORKFLOWS:
                    panel = XamlReader.Parse('<StackPanel xmlns="%s" Margin="0,1,0,5"/>' % NS)
                    combo = XamlReader.Parse('<ComboBox xmlns="%s" MinHeight="28" Margin="20,0,0,0" Foreground="#151C2D" Background="#F3F5FF"/>' % NS)
                    combo.Tag = row["id"]
                    rid = self.assignments.get(row["id"])
                    ref_ids = [r["id"] for r in self.refs]
                    index = ref_ids.index(rid)+1 if rid in ref_ids else 0
                    fill_combo(combo, ["Unmapped - choose reference"]+[r["label"] for r in self.refs],index)
                    combo.SelectionChanged += self.mapping_changed
                    panel.Children.Add(cb)
                    panel.Children.Add(combo)
                    c["Targets"].Items.Add(panel)
                else:
                    c["Targets"].Items.Add(cb)
        finally:
            self.refreshing = False
        self.update_count()

    def toggle(self, sender, args):
        if self.refreshing:
            return
        key = int(sender.Tag)
        if sender.IsChecked:
            self.chosen.add(key)
        else:
            self.chosen.discard(key)
        self.invalidate()
        self.update_count()

    def select_filtered(self, sender, args):
        self.chosen.update(r["id"] for r in self.filtered)
        self.invalidate()
        self.render_targets()

    def clear(self, sender, args):
        self.chosen.clear()
        self.assignments.clear()
        self.invalidate()
        self.render_targets()

    def previous(self, sender, args):
        if self.page > 0:
            self.page -= 1
            self.render_targets()

    def next(self, sender, args):
        if (self.page+1)*PAGE_SIZE < len(self.filtered):
            self.page += 1
            self.render_targets()

    def preview(self, sender, args):
        self.invalidate()
        c = self.controls
        try:
            ref_id, mode, axis, anchors, allow_pinned = self.settings()
            self.preview_data = self.plan(self.rows,self.settings(),self.chosen,
                                          self.workflow(),self.assignments,c["Spacing"].Text)
            p = self.preview_data
            for row in p["results"]:
                color = "#FFB65D" if row["warnings"] else (
                    "#83E1A4" if row["status"] == "Ready" else "#A5B0CC")
                content = u"{} | {}\n{}".format(row["status"],row["label"],mm_text(row["delta"]))
                if row["reason"]:
                    content += u"\n"+row["reason"]
                if row["warnings"]:
                    content += u"\n"+u"\n".join(row["warnings"])
                c["PreviewRows"].Items.Add(text_block(content,color))
            c["Summary"].Text = "{} ready | {} aligned | {} skipped | {} with warnings".format(
                p["ready"],p["aligned"],p["skipped"],p["warning_count"])
            c["Acknowledge"].IsEnabled = bool(p["warning_count"])
            c["Status"].Text = ("Review preview. Paper-space millimetres; no changes made."
                                if p["ready"] else "No eligible movements; review skipped/aligned rows.")
            if c["PreviewRows"].Items.Count:
                c["PreviewRows"].SelectedIndex = 0
            self.acknowledge()
        except Exception as exc:
            self.invalidate("Preview failed: "+safe_text(exc))
            script.get_logger().exception("View Aligner preview failed")

    def plan(self,rows,settings,chosen,workflow,assignments,spacing):
        ref_id,mode,axis,anchors,allow_pinned = settings
        if workflow == "single":
            return make_preview(self.doc,rows,ref_id,chosen,mode,axis,anchors,allow_pinned)
        return make_arrangement_preview(self.doc,rows,self.active_sid,chosen,workflow,ref_id,
                                        mode,axis,anchors,allow_pinned,assignments,spacing)

    def draw(self, sender=None, args=None):
        c = self.controls
        canvas = c["Diagram"]
        canvas.Children.Clear()
        p = self.preview_data
        idx = c["PreviewRows"].SelectedIndex
        if not p or idx < 0 or idx >= len(p["results"]):
            return
        row = p["results"][idx]
        before, after, sheet = row["before"],row["after"],row["sheet"]
        boxes = [b for b in (before,after,sheet) if b is not None]
        c["DiagramCaption"].Text = row["status"]+u" | "+mm_text(row["delta"])
        if self.workflow() == "title":
            c["DiagramCaption"].Text += " | Title-line moves only; viewport stays fixed."
        if not boxes:
            c["DiagramCaption"].Text += u" | No outline available"
            return
        xmin,ymin = min(b[0] for b in boxes),min(b[1] for b in boxes)
        xmax,ymax = max(b[2] for b in boxes),max(b[3] for b in boxes)
        scale = min(320.0/(xmax-xmin), 104.0/(ymax-ymin))
        left, top = (340.0-(xmax-xmin)*scale)/2.0, (120.0-(ymax-ymin)*scale)/2.0
        def project(x,y):
            return (left+(x-xmin)*scale,top+(ymax-y)*scale)
        if sheet is not None:
            draw_box(canvas,sheet,project,"#596584","Transparent")
        if before is not None:
            draw_box(canvas,before,project,"#A5B0CC","Transparent",True)
        if after is not None:
            draw_box(canvas,after,project,"#B18CFF","#405F38B5")

    def acknowledge(self, sender=None, args=None):
        p,c = self.preview_data,self.controls
        c["Apply"].IsEnabled = bool(p and p["ready"] and
            (not p["warning_count"] or c["Acknowledge"].IsChecked))

    def accept(self, sender, args):
        p = self.preview_data
        if not p or not self.controls["Apply"].IsEnabled:
            return
        self.result = (self.settings(), set(self.chosen), p["signature"], self.workflow(),
                       dict(self.assignments),self.controls["Spacing"].Text)
        self.window.Close()

    def show(self):
        self.window.ShowDialog()
        return self.result


def print_report(p, mode, axis, anchors, committed, workflow="single"):
    output = script.get_output()
    output.print_md("## Lora View Aligner Studio 3.0 | {}".format("Result" if committed else "Preview"))
    if workflow == "layout":
        mode,axis,anchors = "center","XY",("center","center")
    elif workflow == "local":
        mode = "edge"
    elif workflow in ("dist_x","dist_y"):
        mode,axis = "distribution", "X" if workflow == "dist_x" else "Y"
    elif workflow == "title":
        mode = "title-line start"
    output.print_md("Workflow: {} | Method: {} | Axis: {} | Anchors: {}".format(workflow,mode,axis,", ".join(anchors)))
    for r in p["results"]:
        status = "Aligned" if committed and r["status"] == "Ready" else r["status"]
        print(u"{} | {} | {}{}".format(status,r["label"],mm_text(r["delta"]),
            u" | "+r["reason"] if r["reason"] else ""))
        for warning in r["warnings"]:
            print(u"  WARNING: "+warning)
    output.print_md("**{} {} | {} already aligned | {} skipped | {} with layout warnings**".format(
        p["ready"],"committed" if committed else "planned",p["aligned"],p["skipped"],p["warning_count"]))


def run(xaml_path):
    doc, uidoc = revit.doc, revit.uidoc
    if doc is None or uidoc is None or doc.IsFamilyDocument or doc.IsReadOnly:
        alert("Open an editable Revit project.",True)
        return
    version = int(doc.Application.VersionNumber)
    if version not in (2023,2024,2025,2026):
        alert("This preview targets Revit 2023-2026. Detected: {}".format(version),True)
        return
    if doc.IsModifiable or not isinstance(uidoc.ActiveView, DB.ViewSheet):
        alert("Open the reference sheet and finish any active edit or activated view.",True)
        return
    studio = Studio(doc,uidoc,collect(doc),xaml_path)
    result = studio.show()
    if result is None:
        return
    settings, chosen, signature, workflow, assignments, spacing = result
    ref_id, mode, axis, anchors, allow_pinned = settings
    if (not doc.IsValidObject or doc.IsReadOnly or doc.IsModifiable or
            revit.doc != doc or eid(uidoc.ActiveView.Id) != studio.active_sid):
        alert("Document or reference sheet changed. Reopen Studio; no changes made.",True)
        return
    def replan():
        return studio.plan(collect(doc),settings,chosen,workflow,assignments,spacing)
    fresh = replan()
    if fresh["signature"] != signature:
        alert("The reviewed viewport positions, status or sheet layout changed. Reopen Studio. No changes made.",True)
        return
    print_report(fresh,mode,axis,anchors,False,workflow)
    if workflow == "single":
        a.apply_batch(doc,fresh["ref"],fresh["planned"],mode,axis,allow_pinned,DB,anchors)
    else:
        arrange.apply_arrangement(doc,fresh,replan,DB)
    # Preferences are best-effort and never allowed to mask a successful commit.
    try:
        cfg = script.get_config()
        if workflow in ("single","multi"):
            cfg.align_mode, cfg.align_axis = mode,axis
            cfg.align_horizontal,cfg.align_vertical = anchors
            script.save_config()
    except Exception:
        script.get_logger().exception("View Aligner preference save failed")
    try:
        print_report(fresh,mode,axis,anchors,True,workflow)
    except Exception:
        script.get_logger().exception("View Aligner result output failed after commit")
    alert("Aligned {} viewport(s). {} already aligned; {} skipped.\n"
          "{} target(s) had advisory layout warnings. Inspect affected sheets.\n"
          "One Undo reverses this batch; no automatic save or sync.".format(
              fresh["ready"],fresh["aligned"],fresh["skipped"],fresh["warning_count"]))
