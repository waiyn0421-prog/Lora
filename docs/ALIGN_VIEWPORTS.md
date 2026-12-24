# Lora - Align Viewports | v1.0
Targets Autodesk Revit 2023–2026, pyRevit IronPython 2.7 engine. This is a test candidate, not a qualified production release.

## Installation
Use the feature branch ZIP from GitHub (Code > Download ZIP after selecting the feature branch). Close Revit. Back up your installed Lora extension and any local changes. Extract the ZIP outside the installed extension. Copy only the following new items to the root of your existing Lora extension, preserving the paths:
- `Lora.tab/Documentation.panel/Align Viewports.pushbutton/` (folder with script.py and bundle.yaml)
- `lib/LoraViewportAlignment.py`

No existing files need replacement; don't install a second Lora extension with the same tab. Reopen Revit or reload pyRevit. Find Lora > Documentation > Align Viewports. This candidate uses the standard pyRevit icon and modal selection forms. The extension's existing LoraCore.py is required.

## Workflow
1. Open the sheet with the correct/reference layout. Select the viewport frame (not an activated plan) or pick it in the reference dialog.
2. Choose model geometry (horizontal plans) or viewport box center.
3. Choose both axes, X only or Y only.
4. Select individual target viewports from other sheets. Filter by sheet number or view name; the list includes viewport IDs.
5. If a target is pinned, choose Skip or temporarily unpin/re-pin.
6. Inspect the pyRevit preview of X/Y movement in paper mm and the skipped items; confirm only if correct. Cancel leaves the document unchanged.
7. Visually inspect all affected sheets. Undo once to reverse a successful batch. No automatic sync or save is performed.

## Model geometry mode
The Revit 2023+ model-to-projection and projection-to-sheet transforms are composed. For planar horizontal views with matching projected XY bases, the difference in affine origins is the same sheet translation for every common projected model point. This does not change view crop extents, scales, orientation, title positions relative to their viewport, or model geometry. Split crops, unavailable transforms, nonplan views, mismatched projected scale/orientation and nonhorizontal mappings are rejected rather than approximated. Center mode matches the viewport box center instead; it does not promise matching grid lines when crops differ.

Absolute sheet XY coordinates are used in both modes. Use sheets with consistent title-block placement and inspect borders, annotation and overlap. Targets on the same sheet as the fixed reference are excluded. Multiple targets on another single sheet can overlap; the confirmation warns about that case. Schedules are not viewport elements. No layout or collision detection is implemented.

## Transaction policy
Preview does not mutate the model. The command checks pinned and worksharing ownership status. It does not force checkout or relinquish. Eligible targets are applied in one transaction, temporarily restoring pinned state where chosen. Position residuals are verified after regeneration (0.1 paper mm tolerance on the selected axes). Any caught write/verification failure aborts the batch, and a failure preprocessor requests rollback for posted failures. A forced modal failure handling option is used; the transaction is explicitly finalized in a finally block. No independent write transactions are committed per viewport. Revit can still refuse edits because of model state, permissions, or host-specific problems. Check the output and Undo state after unexpected errors.

## Qualification checklist
Run on a disposable non-workshared RVT before a live project, separately in Revit 2023, 2024, 2025 and 2026 with the installed pyRevit IronPython engine:
- Same scale/orientation plans, identical crops, offset viewport; compare same model grid intersections on sheets.
- Different crop rectangles and annotations, matching scale/orientation; compare same model grid intersections.
- Different levels with matching XY orientation; compare a common plan point.
- Different scale/rotation, split crop; model mode should skip.
- Center mode including a legend or drafting viewport; check centers.
- X only, Y only, both axes; verify the unselected axis does not change.
- Pinned policy skip, then unpin/re-pin; verify final pin status.
- Cancel preview; verify unchanged positions.
- Align multiple target sheets; single Undo restores all.
- Workshared disposable test: a target owned by another user should be skipped; check reference and excluded elements are unchanged.
- Force a failed batch in a test fixture and verify no partial viewport movement.

## Test evidence
CPython syntax compilation, Python 2 grammar parse, and 10 pure Python / mocked transaction tests passed in the development environment. These tests cover translation, axis selection, mismatch rejection, pin preservation, stale preview, write failure rollback, verification rollback, commit failure and disposal. They do not exercise Revit API, UI, IronPython host binding, actual model geometry, or actual Revit rollback. No live Revit or pyRevit runtime tests have been executed for any supported version. Do not treat this as production-qualified until the host checklist passes.

API references: Revit 2023 API change notes (https://rvtdocs.com/2023/whats-new/); Autodesk View API overview (https://help.autodesk.com/cloudhelp/2024/ENU/Revit-API/files/Revit_API_Developers_Guide/Basic_Interaction_with_Revit_Elements/Views/Revit_API_Revit_API_Developers_Guide_Basic_Interaction_with_Revit_Elements_Views_About_views_html.html).
