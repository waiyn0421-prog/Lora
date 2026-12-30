# -*- coding: utf-8 -*-
"""Lora Scope Box Studio: native assisted creation, alignment, extents, assignment.

Revit 2024-2025 owner-authorized preview; live host qualification pending.
Revit native placement is deliberately interactive.
Never resize an XY scope box with unsupported geometry or replace it with a proxy.
"""
from __future__ import print_function
import json
import math
from pyrevit import DB, UI, revit, script, HOST_APP
from Autodesk.Revit.Exceptions import OperationCanceledException
from Autodesk.Revit.UI.Selection import ObjectType, ObjectSnapTypes
from System.Collections.Generic import List
from LoraCore import element_id_value, ids_equal, safe_text
from LoraDialogTheme import lora_alert, lora_confirm, lora_select_from_list, lora_checklist_from_list
from System.Windows.Markup import XamlReader
import LoraScopeBoxGeometry as g

TITLE = 'Lora | Scope Box Studio (2024-2025 Preview v1.0.1)'
PREVIEW_VERSIONS = (2024, 2025)
DRAFT_KEY = 'LORA_SCOPE_BOX_STUDIO_DRAFT_V1'
NS = 'http://schemas.microsoft.com/winfx/2006/xaml/presentation'
logger = script.get_logger()


def xyz(p, z=0.0):
    return DB.XYZ(float(p[0]), float(p[1]), float(z))


def tuple3(p):
    return (float(p.X), float(p.Y), float(p.Z))


def offset_text(value):
    # IronPython may reject float precision on integer-valued defaults (0, 3000).
    # Explicit conversion and percent formatting are compatible with Python 2.7.
    return '%.3f' % float(value)


def mm(value):
    return '%.2f mm' % (float(value) * g.MM_PER_FOOT)


def report(box):
    r = box['rect']
    return ('Length / width: %s x %s\nCenter (internal XY): %s, %s\n'
            'Axis angle (internal X): %.3f deg\nBottom: %s\nTop: %s\nHeight: %s') % (
                mm(r['length']), mm(r['width']), mm(r['center'][0]), mm(r['center'][1]),
                float(math.degrees(g.angle(r['u'])) % 180.0), mm(box['bottom']),
                mm(box['top']), mm(box['top'] - box['bottom']))


def alert(message, warning=False):
    lora_alert(message, title=TITLE, warn_icon=warning)


def confirm(message, yes='Continue'):
    return lora_confirm(message, title=TITLE, yes_text=yes, no_text='Cancel')


def choose(options, title):
    if not options:
        raise ValueError('No eligible items were found.')
    return lora_select_from_list(options, title=title, button_name='Continue', width=570, height=430)


def field_window(heading, description, specs, validate):
    """Native WPF field form matching LoraDialogTheme's palette and typography.

    specs: (key, label, kind, default, choices); choices are (display, value).
    The validation callback is read-only, and errors remain in the dialog.
    """
    xaml = r'''
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
 xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
 Title="Lora | Scope Box Studio" Width="580" SizeToContent="Height" MaxHeight="720"
 WindowStartupLocation="CenterScreen" ResizeMode="NoResize" ShowInTaskbar="False"
 Background="#151C2D" Foreground="#F3F5FF" FontFamily="Segoe UI" FontSize="13">
 <Grid><Rectangle Height="3" VerticalAlignment="Top" Fill="#8D5BFF"/>
 <Grid Margin="20,18,20,18">
  <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/>
   <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
  <StackPanel Grid.Row="0" Margin="0,0,0,12">
   <TextBlock Text="LORA  /  DESIGN • BIM" Foreground="#B18CFF" FontSize="10" FontWeight="Bold"/>
   <TextBlock x:Name="Heading" FontSize="22" FontWeight="SemiBold" Margin="0,4,0,6"/>
   <TextBlock x:Name="Description" TextWrapping="Wrap" Foreground="#A5B0CC"/>
  </StackPanel>
  <ScrollViewer Grid.Row="1" VerticalScrollBarVisibility="Auto" MaxHeight="465">
   <StackPanel x:Name="Fields" Margin="0,0,8,0"/>
  </ScrollViewer>
  <TextBlock Grid.Row="2" x:Name="Error" TextWrapping="Wrap" Foreground="#FF7EA0" Margin="0,8,0,4"/>
  <StackPanel Grid.Row="3" Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,8,0,0">
   <Button x:Name="Cancel" Content="Cancel" Width="105" Height="36" Margin="0,0,8,0"
           Background="#202A40" Foreground="#F3F5FF" BorderBrush="#596584" IsCancel="True"/>
   <Button x:Name="Go" Content="Continue" Width="125" Height="36" Background="#8057E8"
           Foreground="White" BorderBrush="#A783FF" FontWeight="SemiBold" IsDefault="True"/>
  </StackPanel>
 </Grid></Grid>
</Window>'''
    w = XamlReader.Parse(xaml)
    w.Title = TITLE
    w.FindName('Heading').Text = heading
    w.FindName('Description').Text = description
    body = w.FindName('Fields')
    controls = {}
    result = {}

    def parse(tag):
        return XamlReader.Parse(tag.format(ns=NS))

    for key, label, kind, default, choices in specs:
        if kind == 'check':
            ctl = parse('<CheckBox xmlns="{ns}" Foreground="#F3F5FF" Margin="0,8,0,5"/>')
            ctl.Content = label
            ctl.IsChecked = bool(default)
        else:
            title = parse('<TextBlock xmlns="{ns}" Foreground="#A5B0CC" Margin="0,7,0,4"/>')
            title.Text = label
            body.Children.Add(title)
            if kind == 'choice':
                ctl = parse('<ComboBox xmlns="{ns}" Height="33" Padding="6" Background="#F3F5FF" Foreground="#151C2D" BorderBrush="#596584"/>')
                index = 0
                for i, item in enumerate(choices):
                    ctl.Items.Add(safe_text(item[0]))
                    if item[1] == default:
                        index = i
                if choices:
                    ctl.SelectedIndex = index
            else:
                ctl = parse('<TextBox xmlns="{ns}" Height="33" Padding="7,5" Background="#202A40" Foreground="#F3F5FF" CaretBrush="#B18CFF" BorderBrush="#596584"/>')
                ctl.Text = safe_text(default)
        body.Children.Add(ctl)
        controls[key] = (ctl, kind, choices)

    def accept(sender, args):
        try:
            values = {}
            for key, (ctl, kind, choices) in controls.items():
                if kind == 'choice':
                    if ctl.SelectedIndex < 0:
                        raise ValueError('Select a value for ' + key)
                    values[key] = choices[ctl.SelectedIndex][1]
                elif kind == 'check':
                    values[key] = bool(ctl.IsChecked)
                else:
                    values[key] = safe_text(ctl.Text)
            result['value'] = validate(values)
        except Exception as exc:
            w.FindName('Error').Text = safe_text(exc)
            return
        w.Close()

    w.FindName('Go').Click += accept
    w.ShowDialog()
    return result.get('value')


class Studio(object):
    def __init__(self, doc, uidoc, uiapp):
        self.doc, self.uidoc, self.uiapp = doc, uidoc, uiapp
        self.view = uidoc.ActiveView
        self.version = int(doc.Application.VersionNumber)
        self.scope_cat = DB.ElementId(DB.BuiltInCategory.OST_VolumeOfInterest)

    def identity(self):
        # A session-bound identity: never use only a title, path or element numeric id.
        return [safe_text(self.doc.ProjectInformation.UniqueId), int(self.doc.GetHashCode())]

    def scope_boxes(self):
        return list(DB.FilteredElementCollector(self.doc)
                    .OfCategory(DB.BuiltInCategory.OST_VolumeOfInterest)
                    .WhereElementIsNotElementType())

    def is_scope(self, elem):
        return bool(elem and elem.Category and ids_equal(elem.Category.Id, self.scope_cat))

    def pick_scope(self, prompt='Select a native scope box.'):
        selected = list(self.uidoc.Selection.GetElementIds())
        if len(selected) == 1:
            element = self.doc.GetElement(selected[0])
            if self.is_scope(element):
                return element
        ref = self.uidoc.Selection.PickObject(ObjectType.Element, prompt)
        element = self.doc.GetElement(ref.ElementId)
        if not self.is_scope(element):
            raise ValueError('The selected element is not a native Revit scope box.')
        return element

    def editable(self, element):
        if element.Pinned:
            raise ValueError('Scope box is pinned. Unpin it explicitly before modifying it.')
        if self.doc.IsWorkshared:
            status = DB.WorksharingUtils.GetCheckoutStatus(self.doc, element.Id)
            if status == DB.CheckoutStatus.OwnedByOtherUser:
                raise ValueError('The selected scope box is owned by another user.')

    def transaction(self, title, action):
        tx = DB.Transaction(self.doc, title)
        if tx.Start() != DB.TransactionStatus.Started:
            tx.Dispose()
            raise ValueError('Revit did not start the transaction.')
        try:
            settings = tx.GetFailureHandlingOptions()
            settings.SetClearAfterRollback(True)
            settings.SetForcedModalHandling(True)
            tx.SetFailureHandlingOptions(settings)
            result = action()
            status = tx.Commit()
            if status != DB.TransactionStatus.Committed:
                raise RuntimeError('Revit did not commit the transaction: {}'.format(status))
            return result
        except Exception:
            if tx.GetStatus() == DB.TransactionStatus.Started:
                tx.RollBack()
            raise
        finally:
            if tx.GetStatus() != DB.TransactionStatus.Pending:
                tx.Dispose()

    def read_box(self, element):
        if not self.is_scope(element):
            raise ValueError('Expected a native scope box.')
        opts = DB.Options()
        opts.IncludeNonVisibleObjects = True
        points = []

        def line_points(curve):
            if not isinstance(curve, DB.Line) or not curve.IsBound:
                raise ValueError('Unexpected non-straight scope box geometry.')
            points.extend([tuple3(curve.GetEndPoint(0)), tuple3(curve.GetEndPoint(1))])

        def visit(items):
            if items is None:
                return
            for obj in items:
                if isinstance(obj, DB.Line):
                    line_points(obj)
                elif isinstance(obj, DB.GeometryInstance):
                    visit(obj.GetInstanceGeometry())
                elif isinstance(obj, DB.Solid):
                    for edge in obj.Edges:
                        line_points(edge.AsCurve())
                elif isinstance(obj, DB.PolyLine):
                    points.extend(tuple3(p) for p in obj.GetCoordinates())
                elif isinstance(obj, DB.Curve):
                    raise ValueError('Unexpected curved scope box geometry.')
        visit(element.get_Geometry(opts))
        return g.box_from_points(points)

    def require_plan(self):
        if not isinstance(self.view, DB.ViewPlan) or self.view.IsTemplate or self.view.GenLevel is None:
            raise ValueError('Open a non-template plan view with an associated level for guided creation.')

    def level_z(self, level):
        # ProjectElevation is independent of a level's shared/project elevation setting.
        # A displaced project base point in Z is not qualified; refuse rather than infer.
        bp = DB.BasePoint.GetProjectBasePoint(self.doc)
        if bp is None or abs(bp.Position.Z) > g.POS_TOL:
            raise ValueError('The project base point has a vertical displacement. '
                             'Level-based extents are not qualified for this coordinate setup.')
        return float(level.ProjectElevation)

    def boundary(self, method):
        self.require_plan()
        if method == 'lines':
            selection = list(self.uidoc.Selection.GetElementIds())
            elements = [self.doc.GetElement(eid) for eid in selection]
            if len(elements) != 4 or not all(isinstance(e, DB.CurveElement) for e in elements):
                refs = self.uidoc.Selection.PickObjects(ObjectType.Element,
                    'Select exactly four rectangular detail or model lines, then Finish.')
                elements = [self.doc.GetElement(ref.ElementId) for ref in refs]
            if len(elements) != 4 or len(set(e.UniqueId for e in elements)) != 4:
                raise ValueError('Select four different boundary lines.')
            lines = []
            for element in elements:
                if not isinstance(element, (DB.DetailCurve, DB.ModelCurve)):
                    raise ValueError('Use actual detail lines or model lines.')
                curve = element.GeometryCurve
                if not isinstance(curve, DB.Line) or not curve.IsBound:
                    raise ValueError('Curved or unbounded lines are not supported.')
                lines.append([tuple3(curve.GetEndPoint(i)) for i in (0, 1)])
            return g.rectangle_from_lines(lines), [
                {'uid': e.UniqueId, 'points': pts} for e, pts in zip(elements, lines)]
        snaps = (ObjectSnapTypes.Endpoints | ObjectSnapTypes.Intersections |
                 ObjectSnapTypes.Midpoints | ObjectSnapTypes.Nearest)
        points = [tuple3(self.uidoc.Selection.PickPoint(snaps, prompt)) for prompt in (
            'Pick starting corner.', 'Pick end of first edge (length and direction).',
            'Pick third point (perpendicular width).')]
        return g.rectangle_from_three(*points), []

    def levels(self):
        return sorted(list(DB.FilteredElementCollector(self.doc).OfClass(DB.Level)
                           .WhereElementIsNotElementType()),
                      key=lambda lev: (lev.ProjectElevation, safe_text(lev.Name), element_id_value(lev.Id)))

    def settings(self, rect=None, sources=None, existing=None):
        levels = self.levels()
        if not levels:
            raise ValueError('No project levels are available.')
        choices = [('%s  (%s)  [ID %s]' %
                    (safe_text(lev.Name), mm(self.level_z(lev)), element_id_value(lev.Id)),
                    lev.UniqueId) for lev in levels]
        if existing:
            bottom = min(levels, key=lambda lev: abs(self.level_z(lev) - existing['bottom']))
            top = min(levels, key=lambda lev: abs(self.level_z(lev) - existing['top']))
            bo = (existing['bottom'] - self.level_z(bottom)) * g.MM_PER_FOOT
            to = (existing['top'] - self.level_z(top)) * g.MM_PER_FOOT
        else:
            bottom = self.view.GenLevel
            above = [lev for lev in levels if self.level_z(lev) > self.level_z(bottom) + g.POS_TOL]
            top = above[0] if above else bottom
            bo, to = 0.0, (0.0 if above else 3000.0)
        specs = []
        if rect:
            specs.append(('name', 'New scope box name', 'text', 'SB - ', None))
        specs.extend([
            ('bottom', 'Bottom level', 'choice', bottom.UniqueId, choices),
            ('bo', 'Bottom offset (mm)', 'text', offset_text(bo), None),
            ('top', 'Top level', 'choice', top.UniqueId, choices),
            ('to', 'Top offset (mm)', 'text', offset_text(to), None)])
        if rect:
            specs.extend([
                ('assign', 'Assign new scope box to this plan', 'check', False, None),
                ('delete_sources', 'Delete original boundary lines after successful finalization', 'check', False, None)
            ] if sources else [('assign', 'Assign new scope box to this plan', 'check', False, None)])
        desc = ('Target footprint: %s x %s. Native creation requires two guide corner clicks.' %
                (mm(rect['length']), mm(rect['width']))) if rect else 'Select bottom and top levels; offsets are in millimetres.'
        if self.version == 2023:
            desc += ' Revit 2023: set the exact height in the native placement options, or resize using native grips.'

        def validate(vals):
            lo, hi = g.vertical(self.level_z(self.doc.GetElement(vals['bottom'])), vals['bo'],
                                self.level_z(self.doc.GetElement(vals['top'])), vals['to'])
            if rect:
                name = vals['name'].strip()
                if not name or name == 'SB -':
                    raise ValueError('Enter a unique scope box name.')
                if any(safe_text(e.Name).lower() == name.lower() for e in self.scope_boxes()):
                    raise ValueError('A scope box with this name already exists.')
                vals['name'] = name
            return {'name': vals.get('name'), 'bottom': lo, 'top': hi,
                    'bottom_uid': vals['bottom'], 'top_uid': vals['top'],
                    'bo': g.number(vals['bo'], 'Bottom offset'), 'to': g.number(vals['to'], 'Top offset'),
                    'assign': vals.get('assign', False), 'delete_sources': vals.get('delete_sources', False)}
        return field_window('Vertical extents', desc, specs, validate)

    def native_height(self, value):
        try:
            return DB.UnitFormatUtils.Format(self.doc.GetUnits(), DB.SpecTypeId.Length, value, False)
        except Exception:
            return mm(value)

    def get_draft(self):
        raw = script.get_envvar(DRAFT_KEY)
        if not raw:
            return None
        obj = json.loads(safe_text(raw))
        if obj.get('schema') != 1:
            raise ValueError('Unknown saved draft schema; discard the draft record to reset.')
        return obj

    def set_draft(self, obj):
        script.set_envvar(DRAFT_KEY, json.dumps(obj) if obj else '')

    def current_draft(self):
        draft = self.get_draft()
        if not draft:
            raise ValueError('No guided creation is pending. Start by four lines or three points.')
        if draft['identity'] != self.identity():
            raise ValueError('Pending guide belongs to a different or reopened document. '
                             'Return to the original open document, or discard the session record without deleting anything.')
        return draft

    def guide_segments(self, rect):
        right = self.view.RightDirection
        up = self.view.UpDirection
        r = g.unit((right.X, right.Y))
        u = g.unit((up.X, up.Y))
        if abs(g.dot(r, u)) > math.sin(g.ANG_TOL):
            raise ValueError('The plan view is not a horizontal orthogonal coordinate frame.')
        guide = g.rectangle(rect['center'], r, rect['length'], rect['width'])
        pts = g.corners(guide)
        try:
            plane = self.view.SketchPlane.GetPlane()
            if abs(abs(plane.Normal.Z) - 1.0) > 1e-6:
                raise ValueError('Use a horizontal plan sketch plane.')
            z = float(plane.Origin.Z)
        except AttributeError:
            z = self.level_z(self.view.GenLevel)
        return [[list(pts[i]) + [z], list(pts[(i+1)%4]) + [z]] for i in range(4)]

    def prepare(self, method):
        if self.get_draft():
            raise ValueError('Finish, cancel or discard the pending guided creation before starting another.')
        rect, sources = self.boundary(method)
        settings = self.settings(rect=rect, sources=sources)
        if settings is None:
            return
        box = {'rect': rect, 'bottom': settings['bottom'], 'top': settings['top']}
        try:
            command = UI.RevitCommandId.LookupPostableCommandId(UI.PostableCommand.ScopeBox)
        except Exception:
            command = None
        guide = self.guide_segments(rect)
        before = [safe_text(e.UniqueId) for e in self.scope_boxes()]
        draft = {'schema': 1, 'identity': self.identity(), 'view': safe_text(self.view.UniqueId),
                 'target': box, 'settings': settings, 'sources': sources,
                 'prior_scope_boxes': before, 'guides': []}
        msg = report(box) + ('\n\nLora will create four temporary violet detail lines in this view. '
                             'Draw a native scope box snapping to opposite guide corners. '
                             'Exit the native drawing command, then run Scope Box Studio > Finalize.\n'
                             'Native height: %s (%s).\n'
                             'If placement is not launched, use View > Scope Box manually.\n'
                             'Cancel guided creation removes only unmodified Lora guides. '
                             'Do not reload pyRevit or close the model mid-draft.') % (
                                self.native_height(box['top']-box['bottom']), mm(box['top']-box['bottom']))
        if not confirm(msg, 'Prepare guide'):
            return

        def work():
            for a, b in guide:
                elem = self.doc.Create.NewDetailCurve(self.view, DB.Line.CreateBound(DB.XYZ(*a), DB.XYZ(*b)))
                draft['guides'].append({'uid': safe_text(elem.UniqueId), 'points': [a, b]})
                overrides = DB.OverrideGraphicSettings()
                overrides.SetProjectionLineColor(DB.Color(141, 91, 255))
                overrides.SetProjectionLineWeight(5)
                self.view.SetElementOverrides(elem.Id, overrides)
            self.set_draft(draft)
        try:
            self.transaction('Lora - Prepare scope box guide', work)
        except Exception:
            # Preserve the draft when its guides might exist; cancellation checks exact UIDs.
            if not any(self.doc.GetElement(info['uid']) is not None for info in draft['guides']):
                self.set_draft(None)
            raise
        # The native command is posted AFTER our transaction, and runs after this script returns.
        try:
            if command is not None and self.uiapp.CanPostCommand(command):
                self.uiapp.PostCommand(command)
                return
        except Exception:
            logger.warning('Scope Box native command could not be posted; manual placement required.')
        alert('Guide prepared. Use View > Scope Box, pick the two opposite guide corners, exit the native command, then choose Finalize in Scope Box Studio.')

    def checked_line(self, info, owner=None):
        elem = self.doc.GetElement(info['uid'])
        if elem is None:
            return None
        if not isinstance(elem, (DB.DetailCurve, DB.ModelCurve)):
            raise ValueError('A recorded boundary/guide no longer resolves to a line.')
        if owner and not ids_equal(elem.OwnerViewId, owner.Id):
            raise ValueError('A recorded guide belongs to another view.')
        curve = elem.GeometryCurve
        if not isinstance(curve, DB.Line) or not curve.IsBound:
            raise ValueError('A recorded line has changed.')
        a, b = [tuple3(curve.GetEndPoint(i)) for i in (0, 1)]
        p, q = info['points']

        def near(x, y):
            return math.sqrt(sum((x[i]-y[i])**2 for i in range(3))) <= g.POS_TOL
        if not ((near(a, p) and near(b, q)) or (near(a, q) and near(b, p))):
            raise ValueError('A guide or source line was edited. No automatic deletion is performed; '
                             'restore it or remove it manually before discarding this draft.')
        return elem

    def delete_exact(self, infos, owner=None, missing_ok=False):
        elems = [self.checked_line(info, owner) for info in infos]
        if not missing_ok and any(e is None for e in elems):
            raise ValueError('A required source line is missing; no deletion was performed.')
        elems = [e for e in elems if e is not None]
        if not elems:
            return
        ids = List[DB.ElementId]()
        expected = set()
        for elem in elems:
            ids.Add(elem.Id)
            expected.add(element_id_value(elem.Id))
        deleted = set(element_id_value(eid) for eid in self.doc.Delete(ids))
        if deleted != expected:
            raise ValueError('Deleting lines would also delete other elements. Entire operation rolled back.')

    def set_height_and_bottom(self, element, bottom, top):
        before = self.read_box(element)
        h = top - bottom
        if abs((before['top'] - before['bottom']) - h) > g.DIM_TOL:
            bip = getattr(DB.BuiltInParameter, 'VOLUME_OF_INTEREST_HEIGHT', None)
            param = element.get_Parameter(bip) if bip is not None else None
            if self.version < 2024 or param is None or param.IsReadOnly or param.StorageType != DB.StorageType.Double:
                raise ValueError('This scope box does not expose a writable height. '
                                 'Use native scope box grips / placement options to set height to %s (%s), then retry.'
                                 % (self.native_height(h), mm(h)))
            if not param.Set(float(h)):
                raise ValueError('Revit rejected the scope box Height value.')
            self.doc.Regenerate()
        current = self.read_box(element)
        shift = bottom-current['bottom']
        if abs(shift) > 1e-8:
            DB.ElementTransformUtils.MoveElement(self.doc, element.Id, DB.XYZ(0, 0, shift))
            self.doc.Regenerate()
        result = self.read_box(element)
        if abs(result['bottom']-bottom) > g.DIM_TOL or abs(result['top']-top) > g.DIM_TOL:
            raise ValueError('Scope box vertical extents do not match the requested levels (2 mm tolerance).')
        return result

    def rotate(self, element, rect, rotation):
        if abs(rotation) > 1e-8:
            c = xyz(rect['center'])
            axis = DB.Line.CreateBound(c, c.Add(DB.XYZ.BasisZ))
            DB.ElementTransformUtils.RotateElement(self.doc, element.Id, axis, rotation)
            self.doc.Regenerate()

    def move_xy(self, element, delta):
        if g.norm(delta) > 1e-8:
            DB.ElementTransformUtils.MoveElement(self.doc, element.Id, xyz(delta))
            self.doc.Regenerate()

    def assign_param(self, element):
        # The built-in parameter avoids language-dependent LookupParameter.
        if isinstance(element, DB.View) and not element.IsTemplate:
            bip = DB.BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP
        elif isinstance(element, (DB.Grid, DB.Level)):
            bip = DB.BuiltInParameter.DATUM_VOLUME_OF_INTEREST
        else:
            return None
        p = element.get_Parameter(bip)
        if p is None or p.IsReadOnly or p.StorageType != DB.StorageType.ElementId:
            return None
        return p

    def assign_one(self, element, scope):
        p = self.assign_param(element)
        if p is None:
            raise ValueError('Scope box assignment is read-only or unavailable for %s.' % safe_text(element.Name))
        if not ids_equal(p.AsElementId(), scope.Id) and not p.Set(scope.Id):
            raise ValueError('Revit rejected assignment for %s.' % safe_text(element.Name))
        self.doc.Regenerate()
        if not ids_equal(p.AsElementId(), scope.Id):
            raise ValueError('Assignment verification failed for %s.' % safe_text(element.Name))

    def finalize(self):
        draft = self.current_draft()
        owner = self.doc.GetElement(draft['view'])
        if owner is None:
            raise ValueError('The original guide view is missing. Discard the draft record.')
        target = draft['target']
        for info in draft['guides']:
            self.checked_line(info, owner)
        settings = draft['settings']
        # Ensure chosen levels have not changed since the preview.
        bl = self.doc.GetElement(settings['bottom_uid'])
        tl = self.doc.GetElement(settings['top_uid'])
        if bl is None or tl is None:
            raise ValueError('A selected level is missing. Cancel and recreate the draft.')
        lo, hi = g.vertical(self.level_z(bl), settings['bo'], self.level_z(tl), settings['to'])
        if abs(lo - target['bottom']) > g.POS_TOL or abs(hi - target['top']) > g.POS_TOL:
            raise ValueError('Selected levels changed since preparation. Cancel and recreate the draft.')
        element = self.pick_scope('Select the newly placed native scope box (not an existing scope box).')
        if safe_text(element.UniqueId) in draft['prior_scope_boxes']:
            raise ValueError('This scope box existed before preparation. Pick the new native scope box.')
        self.editable(element)
        if any(e.UniqueId != element.UniqueId and safe_text(e.Name).lower() == settings['name'].lower()
               for e in self.scope_boxes()):
            raise ValueError('The intended name is now used by another scope box. Cancel and restart.')
        initial = self.read_box(element)
        delta = g.fit_rotation(initial['rect'], target['rect'])
        if not confirm('Finalize selected new scope box "%s".\n\n%s\n\n'
                       'Rotate %.3f deg, align its center, adjust height and verify geometry. '
                       'Temporary guides will be removed. %s%s' % (
                           safe_text(element.Name), report(target), math.degrees(delta),
                           'Original source lines will be deleted. ' if settings['delete_sources'] else 'Source lines will be retained. ',
                           'The original plan will be assigned.' if settings['assign'] else ''),
                       'Finalize'):
            return

        def work():
            self.rotate(element, initial['rect'], delta)
            box = self.read_box(element)
            self.move_xy(element, g.sub(target['rect']['center'], box['rect']['center']))
            result = self.set_height_and_bottom(element, lo, hi)
            if not g.same_points(g.corners(result['rect']), g.corners(target['rect'])):
                raise ValueError('Final footprint differs from target corners by more than 2 mm.')
            # Scope boxes expose a dedicated built-in Name parameter.
            if safe_text(element.Name) != settings['name']:
                name_param = element.get_Parameter(DB.BuiltInParameter.VOLUME_OF_INTEREST_NAME)
                if (name_param is None or name_param.IsReadOnly or
                        name_param.StorageType != DB.StorageType.String or
                        not name_param.Set(settings['name'])):
                    raise ValueError('Revit rejected the native scope box Name parameter.')
            if safe_text(element.Name) != settings['name']:
                raise ValueError('Scope box name verification failed.')
            if settings['assign']:
                self.assign_one(owner, element)
            self.delete_exact(draft['guides'], owner, missing_ok=True)
            if settings['delete_sources']:
                self.delete_exact(draft['sources'])
            self.doc.Regenerate()
            final = self.read_box(element)
            if (not g.same_points(g.corners(final['rect']), g.corners(target['rect'])) or
                    abs(final['bottom']-lo) > g.DIM_TOL or abs(final['top']-hi) > g.DIM_TOL):
                raise ValueError('Final verification failed after assignment / guide cleanup.')
            return final
        result = self.transaction('Lora - Finalize Scope Box', work)
        self.set_draft(None)
        alert('Native scope box "%s" finalized and verified.\n\n%s' % (settings['name'], report(result)))

    def cancel(self):
        draft = self.current_draft()
        owner = self.doc.GetElement(draft['view'])
        if owner is None:
            raise ValueError('Original view is missing. Discard the record without deleting anything.')
        if confirm('Remove only the temporary guide lines from this draft? '
                   'Any native scope box you placed and your original source lines will remain.', 'Remove guides'):
            self.transaction('Lora - Cancel scope box guide',
                             lambda: self.delete_exact(draft['guides'], owner, missing_ok=True))
            self.set_draft(None)
            alert('Draft cancelled. Original source lines and any native scope box were retained.')

    def discard(self):
        if self.get_draft() and confirm('Forget this session draft without changing the Revit model? '
                                       'Any remaining violet guide lines must be removed manually.', 'Forget draft'):
            self.set_draft(None)

    def reference_line(self, kind, target):
        transform = None
        if kind == 'edge':
            ref = self.uidoc.Selection.PickObject(ObjectType.Edge, 'Pick a straight host model edge.')
            elem = self.doc.GetElement(ref.ElementId)
            geom = elem.GetGeometryObjectFromReference(ref)
            curve = geom.AsCurve() if isinstance(geom, DB.Edge) else geom
        else:
            ref = self.uidoc.Selection.PickObject(
                ObjectType.LinkedElement if kind == 'linked' else ObjectType.Element,
                'Pick a straight grid, wall, beam, line, reference plane or scope box.')
            elem = self.doc.GetElement(ref.ElementId)
            if kind == 'linked':
                if not isinstance(elem, DB.RevitLinkInstance) or elem.GetLinkDocument() is None:
                    raise ValueError('Select an element in a loaded Revit link.')
                transform = elem.GetTotalTransform()
                elem = elem.GetLinkDocument().GetElement(ref.LinkedElementId)
            if elem is None:
                raise ValueError('Selected reference is unavailable.')
            if transform is None and ids_equal(elem.Id, target.Id):
                raise ValueError('Select a reference other than the target scope box.')
            if self.is_scope(elem):
                if transform is not None:
                    raise ValueError('For a linked scope box, use a straight linked grid or element instead.')
                rect = self.read_box(elem)['rect']
                use = choose(['Long edge', 'Short edge'], 'Match scope box orientation')
                if not use:
                    return None
                # Only orientation: this reference is the center axis, not an edge.
                direction = rect['u'] if ((use == 'Long edge') == (rect['length'] >= rect['width'])) else g.perp(rect['u'])
                return rect['center'], direction, False
            if isinstance(elem, DB.Grid):
                curve = elem.Curve
            elif isinstance(elem, DB.CurveElement):
                curve = elem.GeometryCurve
            elif isinstance(elem, DB.ReferencePlane):
                a, b = elem.BubbleEnd, elem.FreeEnd
                curve = DB.Line.CreateBound(a, b)
            elif isinstance(elem.Location, DB.LocationCurve):
                curve = elem.Location.Curve
            else:
                raise ValueError('Reference must be a straight grid, line, reference plane, location curve or edge.')
        if not isinstance(curve, DB.Line) or not curve.IsBound:
            raise ValueError('Only straight bounded references are supported; curved grids are not.')
        a, b = curve.GetEndPoint(0), curve.GetEndPoint(1)
        if transform is not None:
            a, b = transform.OfPoint(a), transform.OfPoint(b)
        origin = (a.X, a.Y)
        direction = g.unit((b.X-a.X, b.Y-a.Y))
        return origin, direction, True

    def align(self):
        element = self.pick_scope()
        self.editable(element)
        box = self.read_box(element)
        labels = ['Host grid / wall / beam / line / reference plane / scope box',
                  'Host straight model edge', 'Linked grid / wall / beam / line / reference plane']
        mode = choose(labels, 'Select reference type')
        if not mode:
            return
        ref = self.reference_line(['host', 'edge', 'linked'][labels.index(mode)], element)
        if ref is None:
            return
        origin, direction, can_shift = ref
        specs = [
            ('axis', 'Scope box edge to align', 'choice', 'nearest',
             [('Nearest orientation', 'nearest'), ('Long edge', 'long'), ('Short edge', 'short')]),
            ('relation', 'Reference relationship', 'choice', 0.0, [('Parallel', 0.0), ('Perpendicular', 90.0)]),
            ('angle', 'Additional rotation (degrees)', 'text', '0', None)]
        if can_shift:
            specs.extend([('shift', 'Move nearest aligned edge onto the offset reference', 'check', False, None),
                          ('offset', 'Edge offset from reference (mm)', 'text', '0', None)])

        def validate(vals):
            extra = g.number(vals['angle'], 'Additional rotation')
            # Edge-to-line translation is only meaningful for parallel edges.
            if vals.get('shift') and abs(g.signed_axis_delta(0, math.radians(vals['relation']+extra))) > g.ANG_TOL:
                raise ValueError('Edge snapping requires parallel alignment and a multiple-of-180 degree offset.')
            vals['angle'] = vals['relation'] + extra
            vals['offset'] = g.number(vals.get('offset', 0), 'Edge offset') / g.MM_PER_FOOT
            return vals
        vals = field_window('Align existing scope box', 'Choose how the selected box should align. Model references are projected into plan.', specs, validate)
        if vals is None:
            return
        r = box['rect']
        delta = g.align_rotation(r, direction, vals['axis'], vals['angle'])
        expected = g.rotate_rect(r, delta)
        shift = g.edge_shift(expected, origin, direction, vals['offset']) if vals.get('shift') else (0.0, 0.0)
        expected['center'] = g.add(expected['center'], shift)
        if not confirm('Scope box: %s\nRotation: %.3f deg\nTranslation: %s\n\n'
                       'Any assigned views, grids and levels may change extents. Continue?' %
                       (safe_text(element.Name), math.degrees(delta), mm(g.norm(shift))), 'Align'):
            return

        def work():
            self.rotate(element, r, delta)
            self.move_xy(element, shift)
            result = self.read_box(element)
            if (not g.same_points(g.corners(result['rect']), g.corners(expected)) or
                    abs(result['bottom']-box['bottom']) > g.DIM_TOL or
                    abs(result['top']-box['top']) > g.DIM_TOL):
                raise ValueError('Alignment geometry verification failed; changes rolled back.')
            return result
        result = self.transaction('Lora - Align Scope Box', work)
        alert('Scope box aligned and verified.\n\n' + report(result))

    def extents(self):
        element = self.pick_scope()
        self.editable(element)
        box = self.read_box(element)
        settings = self.settings(existing=box)
        if settings is None:
            return
        if not confirm('Set scope box "%s" to bottom %s and top %s (height %s)? '
                       'Assigned views or datums may be affected.' % (safe_text(element.Name), mm(settings['bottom']),
                           mm(settings['top']), mm(settings['top']-settings['bottom'])), 'Set extents'):
            return

        def work():
            result = self.set_height_and_bottom(element, settings['bottom'], settings['top'])
            if not g.same_points(g.corners(result['rect']), g.corners(box['rect'])):
                raise ValueError('XY footprint unexpectedly changed; operation rolled back.')
            return result
        result = self.transaction('Lora - Scope Box Vertical Extents', work)
        alert('Vertical extents verified.\n\n' + report(result))

    def assignments(self):
        element = self.pick_scope()
        candidates = []
        for cls in (DB.View, DB.Grid, DB.Level):
            for obj in DB.FilteredElementCollector(self.doc).OfClass(cls).WhereElementIsNotElementType():
                if self.assign_param(obj) is not None:
                    candidates.append(obj)
        labels = {}
        for obj in candidates:
            label = '%s | %s [ID %s]' % (obj.GetType().Name, safe_text(obj.Name), element_id_value(obj.Id))
            labels[label] = obj
        if not labels:
            raise ValueError('No views, grids or levels expose an editable scope box assignment.')
        picked = lora_checklist_from_list(sorted(labels), title='Assign scope box: ' + safe_text(element.Name),
                                          button_name='Continue', width=650, height=520)
        if not picked:
            return
        targets = [labels[label] for label in picked]
        if not confirm('Assign "%s" to %s selected views / grids / levels? '
                       'Existing scope box assignments on those targets will be replaced. '
                       'The operation is all-or-nothing.' % (safe_text(element.Name), len(targets)), 'Assign'):
            return

        def work():
            for obj in targets:
                self.assign_one(obj, element)
        self.transaction('Lora - Assign Scope Box', work)
        alert('Scope box assigned and verified on %d targets.' % len(targets))


def run():
    doc, uidoc = revit.doc, revit.uidoc
    if doc is None or uidoc is None or doc.IsFamilyDocument or doc.IsReadOnly:
        alert('Open an editable Revit project (not a family or read-only document).', True)
        return
    version = int(doc.Application.VersionNumber)
    if version not in PREVIEW_VERSIONS:
        alert('Scope Box Studio preview is enabled only for Revit 2024 and 2025. Detected %s. Other versions are deferred; other Lora commands are unchanged.' % version, True)
        return
    studio = Studio(doc, uidoc, HOST_APP.uiapp)
    actions = [
        ('Create - four boundary lines', lambda: studio.prepare('lines')),
        ('Create - three points', lambda: studio.prepare('points')),
        ('Finalize - newly placed native scope box', studio.finalize),
        ('Align existing scope box to grid / element / edge', studio.align),
        ('Set vertical extents from levels', studio.extents),
        ('Assign scope box to views / grids / levels', studio.assignments),
        ('Inspect scope box geometry', lambda: alert(report(studio.read_box(studio.pick_scope())))),
        ('Cancel guided creation - remove guide lines', studio.cancel),
        ('Discard pending record - no model changes', studio.discard)]
    try:
        picked = choose([label for label, func in actions], 'Scope Box Studio | 2024-2025 Preview v1.0.1')
        if picked:
            dict(actions)[picked]()
    except OperationCanceledException:
        # Revit selection cancellation is normal. Existing pending drafts remain resumable.
        return
    except ValueError as exc:
        alert(safe_text(exc), True)
    except Exception as exc:
        logger.exception('Scope Box Studio operation failed')
        alert('Revit could not complete this operation. Check the model and pending draft before retrying.\n\n%s' %
              safe_text(exc), True)
