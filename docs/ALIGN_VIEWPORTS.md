# Lora – View Aligner Studio 2.0 (release candidate)

**Status:** Offline-tested candidate. Live Autodesk Revit and pyRevit/WPF qualification is required before promoting this feature branch to production.
**Targets:** Revit 2023, 2024, 2025 and 2026; pyRevit IronPython 2.7. No host version has been verified in development.

## Installation and release gate

Existing ribbon location is unchanged: **Lora > Documentation > Align Viewports**.
The command window is called **View Aligner Studio**. The ribbon bundle keeps its existing name, so this is not a second extension.

For a **clean, isolated test environment with no existing Lora extension**:

```powershell
pyrevit extend ui Lora https://github.com/waiyn0421-prog/Lora.git --branch=feature/view-aligner-studio-v2
```

Do not install a duplicate Lora next to an existing one. If you already have a working main-branch installation, use a clean Windows test profile/VM, or back it up and temporarily test the feature branch in an isolated extension directory with only one Lora registered. Close Revit when changing extension files. Never overwrite uncommitted local changes.

After qualification and promotion to main, existing Git-tracked main-branch installations can be updated with:

```powershell
pyrevit extensions update Lora
```

New stable installs will still use the existing main-branch command:

```powershell
pyrevit extend ui Lora https://github.com/waiyn0421-prog/Lora.git --branch=main
```

Confirm command availability via `pyrevit extensions help Lora` or `pyrevit --help` on your installed CLI. Reload pyRevit/reopen Revit. These commands are distribution instructions, not evidence of a live installation test. **The main branch does not get the new candidate until approved and merged.**

## User workflow

1. Open the reference sheet; deactivate any activated viewport. Preselect one viewport frame or select the fixed reference in Studio's dropdown.
2. Choose method and X, Y or XY. For edges, choose the horizontal and vertical anchors independently.
3. Search sheet number, sheet name, view name, level, scale or viewport ID; optionally filter by exact sheet, view type and scale. The list shows 80 matches per page to keep rendering bounded. **Select filtered** checks all matching targets (including other pages); checkboxes persist as filters change. The count shows checked targets outside the current filter. Clear all resets them.
4. Pinned targets are skipped by default. Explicitly allow temporary unpin/re-pin if required. Targets on the reference sheet, missing views, and schedules are not offered.
5. Click **Preview Alignment**. Review each target's movement in paper mm and its Ready, Already aligned or Skipped status. Select an individual preview row to see a schematic of its original and proposed viewport box and reported sheet outline (if available). No Revit changes occur at preview.
6. If there are advisory warnings, inspect them and check the acknowledgment before applying. Modify selection/settings to invalidate the preview and recalculate.
7. Click **Apply Alignment**. The window closes; the command recollects and verifies reference, selected viewport identities, proof of the preview and affected-sheet layout before any transaction. If changed, stop and reopen Studio. Revit applies the explicit moves in one guarded transaction. Read the final pyRevit output and summary, inspect each changed sheet. Undo once to reverse the batch. There is no automatic save or sync.

Only method, axis and edge-anchor preferences are remembered after a successful commit; no selected element IDs, pinned policy or project contents are persisted.

## Alignment methods

- **Model geometry (plans):** Existing Revit 2023+ model-to-projection and projection-to-sheet transformations are composed. Matching horizontal projected XY bases allow a translation independent of crop and level height. The engine refuses split crops, missing transforms, nonplan or nonhorizontal mappings, and differing projected scale/orientation. No view geometry or crop is modified.
- **Viewport center:** Match Revit's viewport box center, not model-coordinate geometry. Supports placed viewports that expose a valid center.
- **Viewport edges:** Use the sheet-space axis-aligned viewport box bounds from GetBoxOutline, excluding viewport labels. Choose Left/Center/Right horizontally and Top/Center/Bottom vertically; XY can combine anchors. X or Y ignores the opposite anchor. A translation is applied to the existing viewport; view rotation, scale and crop are untouched. This aligns bounding-box edges, not arbitrary rotated local crop boundaries, annotation edges, or titles.

All use absolute sheet XY coordinates. Use comparable title-block placement, orientation and sheet setup.

## Preflight and limits

The preview compares proposed final viewport boxes with the reported sheet Outline and the final boxes of other viewports on each affected sheet (including stationary ones). It evaluates simultaneous moves and warns on positive-area overlap above 0.1 paper mm. Unknown/degenerate/unreadable outlines generate warnings. The paper outline is not a drawing-safe margin or usable-title-block region.

The layout check is **advisory**. GetBoxOutline excludes the viewport label. Schedules, title blocks, notes, legends that are not viewport elements, and other sheet content are not modeled as obstacles. Visual review is mandatory. The preview is a schematic, not a rendering of Revit geometry. Model geometry mode does not support elevations/sections; use center or edge instead. No batch multiple-reference mapping or viewport-title alignment in this version.

The existing guarded transaction is retained: precheck ownership, validity and pinned policy; no forced checkout or relinquish; check expected delta again inside the transaction; move via SetBoxCenter; restore pins; regenerate and verify both actual center displacement (including the unused axis) and residual alignment at 0.1 paper mm tolerance. Duplicate or reference-sheet targets are refused. The failure preprocessor requests rollback for posted failures. Caught failures abort the batch; Revit's actual failure handling/rollback must still be verified in host. Inspect Undo state if an unexpected error is reported.

## Offline test evidence

- Baseline: 50 existing tests passed.
- Candidate: 68 tests passed (18 additional pure-Python and mocked adapter cases). Covered all nine anchor combinations, X/Y/XY, different box sizes, pin restoration, rollback, duplicate/reference-sheet rejection, unknown bounds, simultaneous overlap, outside-sheet warning, read-only preview, status reporting, filter combination and stale preview on changed target/reference/stationary geometry and identity. Existing rollback, geometry and Scope Box tests still pass.
- Python compilation, Python 2-compatible grammar parsing and XAML XML well-formedness/named-control checks. These are static checks; XML validation does not exercise WPF parsing or CLR event bindings.
- New 96x96 transparent PNG icon visually inspected at 96 and 32 pixels.

## Live qualification checklist (each target Revit version separately)

Use a disposable non-workshared RVT and record exact Revit build, pyRevit version and engine. Preserve screenshots, before/after paper coordinates and the result report.

- Launch WPF window; verify controls, layout, resize, keyboard cancel, reference dropdown and ribbon icon. Test screen scaling, long/non-ASCII names, multiple pages, search/filter persistence, select filtered and clear all.
- Same scale/orientation horizontal plans with identical/different crops, separate levels; compare common grid intersections. Run X, Y and XY. Incompatible scale/rotation and split crops must skip. Model mode should reject nonplan reference.
- Center alignment for plans, drafting views, sections, elevations and legends. Edge-align differently sized boxes using all anchors; compare actual bounds; verify unselected axis stays fixed.
- Pinned skip vs explicit temporary unpin/re-pin; verify reference unchanged. Already-aligned targets result in no transaction.
- Test two moving targets on one sheet, an overlapping stationary viewport, a viewport outside reported sheet outline and unavailable bounds; warnings require acknowledgment. Independently review labels and title blocks.
- Cancel main window or preview, change settings after preview, and verify no changes.
- Apply approved batch and undo once; confirm all target positions/pins restore. Force failure in disposable fixture; verify no partial movement; no auto save/sync.
- In disposable workshared test, verify another-user-owned target is skipped. Do not force checkout.
- Restart Revit, validate preference persistence and pinned opt-in reset.
- Confirm existing main users' other Lora tools are unaffected.

API references: [Viewport.GetBoxOutline](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/034750ce-be6c-456b-7f3f-ee0ab5b5e2c0.htm), [View.Outline](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/43a99f7c-6eb1-efb9-6aff-9540c434f8f2.htm), [pyRevit extension CLI](https://docs.pyrevitlabs.io/latest/cli/extensions/).
