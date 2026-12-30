# Scope Box Studio — V1.0.1 preview (Revit 2024–2025)

**Location:** Lora → View → Scope Box Studio  
**Preview availability:** Revit 2024 and 2025 with an attached pyRevit engine able to load Lora's existing WPF dialogs. Revit 2023, 2026 and other versions are deferred; other Lora commands are unchanged.  
**Qualification status:** The owner explicitly authorized publication of the preview without live version-compatibility testing. Earlier offline geometry/control-flow checks passed; no live Revit or WPF qualification is claimed, including for 2024 and 2025. Use in a disposable project copy first; do not describe this as production-qualified.

**Update:** Existing users tracking `main` can close Revit, run `pyrevit extensions update Lora`, and reopen Revit. New users can install with `pyrevit extend ui Lora https://github.com/waiyn0421-prog/Lora.git --branch=main`.

## V1.0.1 hotfix

Normalizes numeric display values to floating-point numbers before formatting level offsets, dimensions and angles. This addresses the reported `Precision not allowed in integer format specifier` warning (notably default zero offsets and the single-level fallback). The warning was reported in Revit; 40 offline Scope Box tests passed after this correction, including four new numeric display/settings regression cases. No live Revit rerun was performed. Preview availability remains 2024–2025.

## What it does

- **Create — four boundary lines:** use four existing straight detail/model lines forming a closed planar rectangle. Their actual orientation, center and dimensions define the target. The optional source deletion is off by default.
- **Create — three points:** first and second points define the length and heading; the third is projected perpendicular to the first edge to get the width.
- **Finalize:** align and position a newly placed *native* scope box to the calculated footprint; set/verify its level-based elevations; name it; optionally assign to the original plan; clean up the temporary guide lines. All changes in the finalize transaction are checked before commit.
- **Align existing:** pick a host grid, wall/beam with a straight location curve, straight detail/model line, reference plane, straight model edge, another scope box, or a straight linked element. Match long/short/nearest side, parallel/perpendicular, and optional angle. The optional edge shift moves the nearest parallel edge onto the reference with a signed perpendicular offset. Additional angle is in degrees; positive offset is left of the picked curve's start-to-end direction.
- **Set vertical extents:** choose bottom and top project levels and enter signed offsets in mm. The tool checks the resulting geometry rather than assuming a parameter write worked.
- **Assign:** select existing views, grids or levels with writable native scope box parameters. Assignment replaces the existing value for selected targets only; template-controlled/read-only assignments are excluded.
- **Inspect:** reports actual length, width, internal XY center, axis angle, lower/upper elevations and height.
- **Cancel/Discard:** remove unchanged draft guides only, or forget session state without deleting model elements.

The tool uses existing Lora navy/violet WPF theme helpers and a matching settings window. All project-facing edits stay in the current host project. Linked geometry is reference-only.

## Guided creation: exact native workflow

1. Open a floor plan in a disposable copy of the model, ensure Scope Boxes are visible, and choose **Create — four boundary lines** or **Create — three points**.
2. Select the geometry, give the new box a unique name, choose bottom/top levels and optional offsets (mm).
3. Check the numeric footprint/elevations in the preview; click **Prepare guide**.
4. The tool creates four temporary violet detail lines forming a staging rectangle in the active plan's right/up coordinate system. Revit's native Scope Box command is posted if available. Otherwise open **View → Scope Box** manually.
5. Snap to the two opposite corners of that guide. **Use the exact guide dimensions**. The Revit 2024–2025 preview tries the exposed Height parameter during finalization.
6. Press Esc to exit native drawing. Select the newly created scope box (Tab can help), re-open Studio and choose **Finalize**. Confirm the box and target. A success message gives actual verified extents.
7. Inspect in 3D and in an assigned plan. Source lines are kept unless explicitly opted in to deletion.
8. If footprint mismatch is reported, fix the native width/length with native grips or create a correctly sized native box using the guide, then retry. Do not rotate or resize existing project scope boxes to compensate. If height cannot be set, set it natively, then retry.

The native command and guide transaction are separate Undo steps; the Finalize transaction is one Undo step. Undoing Finalize can restore guide lines, but does not restore session state. Use normal Revit Undo or carefully delete guide lines manually in that situation. Cancel does not delete any native scope box created by the user. A draft is session-only; finish/cancel before closing the model or reloading pyRevit. If the session is lost, identify the violet guide lines in the original view and remove them manually, leaving original geometry intact. Discard record never deletes anything.

## API constraints and safeguards

- The public Revit API does not expose arbitrary XY scope-box creation or resizing. Native interactive placement is required. No keyboard automation, journal playback, unsupported reflection or fake scope-box family is used.
- Revit 2024 and 2025: tries the guarded `VOLUME_OF_INTEREST_HEIGHT` built-in parameter if writable. If unavailable, it requires manual native height adjustment, then verifies. Earlier/later versions are not enabled in this preview.
- Geometry is read from scope-box line/solid edge vertices, not an axis-aligned bounding box. A rectangular prism must be recognized; unexpected geometry is refused.
- Rectangle and elevation tolerances: 1 mm for point/plane checks, 2 mm for final side/corner/elevation verification, 0.05 degrees for rectangular input angle checks. Existing pinned/other-owned boxes are refused. Moving existing boxes may affect assigned datum/view extents; confirm explicitly.
- Selected levels use ProjectElevation, independent of the level's shared/project display mode. Projects with a vertically displaced project base point are deliberately refused for level-based height operations pending coordinate qualification. Rotated/reference links use the loaded link transform; linked scope-box geometry and linked element edges are not included (select a straight linked grid/curve instead).
- No automatic changes to source lines by default. Optional deletion verifies their recorded unique IDs and geometry, and rolls back if Revit would delete additional dependent elements. Native name and assignment writes use language-independent built-in parameters.
- One pending draft per session. Document identity, original view, prior scope boxes and line unique IDs are checked. A previously existing box cannot be finalized as a new creation.
- A guide requires an editable plan that permits creating detail curves and element overrides. If native creation is not available, use an eligible view. If the native command cannot be posted, manual launch is supported. PickPoint requires a suitable plan work plane.
- The shared Lora picker/theme and WPF controls are not runtime-tested here; actual display, scope-box geometry and native placement are still unqualified. The owner authorized preview distribution, not production qualification.
- Revit versions other than 2024 and 2025 are deferred.

## Revit API / pyRevit references

- Autodesk: [Create a Scope Box](https://help.autodesk.com/cloudhelp/2023/ENU/Revit-Model/files/GUID-3E75F88D-D212-43D4-8176-5B7F305B60F2.htm)
- Autodesk: [Scope Box Height Parameter, new in 2024](https://help.autodesk.com/view/RVT/2026/ENU/?guid=GUID-65ABD23A-140B-4171-83BA-84BE29BC2AB8)
- Autodesk: [PostableCommand enumeration](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/f6ccdc1b-6ac3-9c49-d0bb-8a7d1877eab0.htm)
- Autodesk API forum: [Scope box creation limitations](https://forums.autodesk.com/t5/revit-api-forum/create-modify-revit-scope-boxes-through-api/td-p/11838431)
- [BuiltInParameter 2024](https://www.revitapidocs.com/2024/fb011c91-be7e-f737-28c7-3f1e1917a0e0.htm)
- [pyRevit 6.5 script reference](https://docs.pyrevitlabs.io/6.5/reference/pyrevit/script/)

## Developer checks

Run from extension root with CPython 3:
```
python -m unittest discover -s tests -v
```
The initial run: 36 offline tests passed, including 300 deterministic randomized rotated footprint trials; eight tests use fake host objects for transaction/height/draft guards. Python 2 grammar parsing and Python 3 AST/bytecode compilation were also checked for production code, and the XAML was XML-parsed. This is not IronPython, Revit or WPF runtime validation.

## Recommended future live qualification checklist

Record exact Revit build, pyRevit version/engine, input RVT type, before/after geometry, and PASS/FAIL with screenshots or journal evidence. Use disposable non-workshared project copies first.

| Case | 2024 | 2025 |
|---|---|---|
| Ribbon icon and all dialogs load; Cancel exits without errors | Deferred | Deferred |
| Four lines: axis-aligned and 27.5° rotated; shuffled order | Deferred | Deferred |
| Three points: rotated and opposite side of first edge | Deferred | Deferred |
| Native guide snaps; manually launch command fallback | Deferred | Deferred |
| Native footprint mismatch refuses without modifying old box | Deferred | Deferred |
| Level offsets: -500/+1000 mm; confirm native height handling | Deferred | Deferred |
| Height change on existing box; manual native fallback | Deferred | Deferred |
| Alignment to straight grid, wall, linked grid; perpendicular/offset | Deferred | Deferred |
| Name, inspect, batch assignment, Undo, pinned box rejection | Deferred | Deferred |
| Wrong doc / no levels / read-only / bad references / cancelled pick | Deferred | Deferred |
| Guide/source deletion: opt-in, cancel, missing/edited and dependent cases | Deferred | Deferred |
| Rotation with true-north plan; metric/imperial and large coordinates | Deferred | Deferred |
| Workshared ownership and assigned datums — after non-workshared validation | Deferred | Deferred |

Acceptance: output remains a native scope box; positions match expected footprint corners and vertical elevations within 2 mm; no unrelated model changes; no unhandled exceptions; no orphan guides after successful finalization or normal cancellation. These cases remain deferred at the owner's request; until verified, this remains a preview.
