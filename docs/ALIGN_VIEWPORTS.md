# Lora - View Aligner Studio 3.0

**Release status:** Feature-branch candidate. Revit 2023, 2024, 2025 and 2026 / pyRevit IronPython 2.7 are intended targets, not live-verified compatibility claims. The offline suite covers pure calculations and mocked adapters. Test in a disposable RVT before production use.

## Install / update

Ribbon location: **Lora > Documentation > Align Viewports**. The window is **View Aligner Studio**; no new ribbon button.

After this change is merged to public main, new users can close Revit and run:

```powershell
pyrevit extend ui Lora https://github.com/waiyn0421-prog/Lora.git --branch=main
```

Existing Git-tracked main-branch users can close Revit and run:

```powershell
pyrevit extensions update Lora
```

Reopen Revit. Back up local edits first; do not install duplicate Lora extensions. These are distribution instructions, not evidence of an installation test. A feature branch does not update main installations.

## Choose the workflow

Open the reference sheet (or the sheet you want to arrange); finish editing and deactivate any activated viewport. Select the command.

| Workflow | Operation |
| --- | --- |
| Single reference across sheets | Original V2 workflow: one fixed reference, many targets on other sheets. |
| Multiple reference viewports | One explicit reference per selected target; each reference may be assigned once per target sheet, and reused on different sheets. |
| Complete reference sheet layout | Transfer viewport box centers in absolute paper XY. Every viewport on each target sheet must be selected and paired one-to-one with all readable reference viewports. Partial/ineligible sheets are not moved. |
| Align on active sheet | Move selected viewport boxes to a fixed reference's left/center/right or top/center/bottom edge, using X, Y or XY. |
| Distribute horizontally | Equal paper gaps from left to right, or custom mm spacing starting from the leftmost viewport. |
| Distribute vertically | Equal paper gaps from top to bottom, or custom mm spacing starting from the topmost viewport. |
| Align title lines on active sheet | Align label-line starts using X or Y only; viewport position and label line length remain unchanged. Unrotated viewports with readable, nonempty label outlines only. |

### Multiple references and full layout

1. On the reference sheet, choose **Multiple reference viewports** or **Complete reference sheet layout**.
2. Find and check target viewports. Filter by sheet, type or scale; search also recognizes sheet name, view name, level and ID. Use **Select filtered** to check all matches, across pages.
3. Click **Suggest matches** for checked targets or select a reference using the combo box beneath each target. Automatic suggestions require matching exact view type and scale, then use detail number, view name, shared name tokens and current sheet-position proximity. Ties and competing claims remain unmapped. Suggestions are not proof of equivalence; always review. Manual dropdowns permit overriding a suggestion or marking it unmapped. One reference cannot be assigned twice on the same target sheet.
4. In multiple mode, choose method, axis and anchors. Complete layout uses viewport center XY regardless of the displayed disabled method/axis. It moves existing viewports only; it does not create, delete, copy or resize views, sheets, schedules or title blocks.
5. Preview; each mapped target identifies its reference and delta. In multiple mode, unmapped, incompatible and pinned targets are skipped individually. Full layout skips the whole affected sheet if any required move cannot be performed or coverage is incomplete. Other fully eligible sheets can still proceed.

### Arrange a sheet

- **Align on active sheet:** choose fixed Reference, axis X or Y, and appropriate anchor; XY aligns both and can overlap. Check other viewports only (reference excluded).
- **Distribute:** select at least three viewports for equal gaps (first and last positions fixed). Blank spacing computes equal edge gaps. Enter a nonnegative custom paper-mm value to allow two or more viewports; first viewport stays fixed. The perpendicular axis is unchanged. Tied leading edges or insufficient space for automatic gaps are refused. If any required moving participant is ineligible, the group is skipped.
- **Title lines:** choose fixed Reference and X or Y; check other unrotated viewports. Review label-line movement warnings. This aligns the line start via LabelOffset, not arbitrary title text edges or line length. The preview box remains fixed (not a rendered title graphic).

### Alignment methods for single / multiple workflows

- **Model geometry (plans):** composes model-to-projection and projection-to-sheet transforms. Matching horizontal projected XY bases allow translation independent of crop and level height. Refuses split crops, unavailable transforms, nonplan/nonhorizontal mappings and differing projected scale/orientation. No view geometry or crop changes.
- **Viewport center:** absolute viewport box center. Not model-coordinate alignment.
- **Viewport edges:** uses sheet-axis-aligned viewport box boundaries excluding labels. Choose Left/Center/Right and Top/Center/Bottom, combined with X, Y or XY. Rotation, scale and crop are unchanged. Not a rotated local crop/annotation boundary.

All modes use absolute sheet paper coordinates. Use comparable title-block placement, orientation, and sheet setup.

## Preview, apply, and validation

- **Select filtered** checks every current match (including other pages of 80). Selections and dropdown mappings persist when changing filters; **Clear all** clears both. Changing workflow clears selection and mapping. Review counts including outside-filter selections.
- Pinned moves skip by default; explicitly allow temporary unpin and restore. No forced checkout or relinquish. Other-user-owned workshared viewports skip or cause group skip.
- **Preview Alignment** is read-only; review every Ready, Already aligned or Skipped row, references, paper mm deltas and individual box schematics. Gray = original; violet = proposed. Changing settings, selection, mapping or workflow invalidates the preview.
- Layout check compares simultaneous final viewport boxes with reported sheet outline and stationary viewport boxes. Positive-area overlap above 0.1 paper mm, bounds unavailable and outside outline are advisory warnings. The reported sheet outline is not the usable drawing-safe margin. Labels, schedules, notes, title blocks and non-viewport obstacles are not included. Title alignment always requires visual review. Acknowledge warnings only after inspecting them.
- **Apply Alignment** closes Studio and recollects/compares identity, mapping, centers, pins, bounds and preview outcome. V3 rechecks the reviewed plan inside one transaction, verifies expected centers, boxes, pins and pair/title residual; failures request rollback. Actual Revit failure handling needs host qualification. Inspect output and affected sheets. One Undo reverses the batch; no automatic save or sync.
- Only single/multiple method, axes and anchor preferences may persist. No target identifiers, mappings or pinned policy are stored.

## Qualification checklist

- Revit 2023-2026 and IronPython 2.7 are targets; no live host version is verified for V3.
- Baseline 68 offline tests pass. V3 adds matching, distribution, group skip, stale-preview protection, mocked commit/rollback and title tests; see the PR for final test totals. Static Python 2 grammar and XAML named controls are checked; WPF bindings and Autodesk behavior require host testing.
- In a disposable model, test each workflow, same and differing crop plans, matched and ambiguous rows, full layouts with missing/pinned targets, mixed scales, same-sheet edges, three unequal-size viewports, custom spacing, title alignment, warning acknowledgment, cancellation, rollback and Undo. Compare actual common grid locations and paper positions. Record exact Revit and pyRevit versions, screenshots and results.
- Avoid production models until a live host smoke test has passed. No automatic save/sync.

API reference: [Viewport.LabelOffset](https://help.autodesk.com/view/RVT/2025/ENU/?guid=d2856541-4f08-f212-99b3-0eee98bdb43c) (unrotated lower-left-to-label-start vector); [Viewport.GetBoxOutline](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/034750ce-be6c-456b-7f3f-ee0ab5b5e2c0.htm); [pyRevit extension CLI](https://docs.pyrevitlabs.io/latest/cli/extensions/).
