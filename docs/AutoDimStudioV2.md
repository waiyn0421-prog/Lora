# Lora Auto Dim Studio V2.0 — development review

**Status:** feature-branch review candidate, not a qualified public release. Target Revit 2023–2026 / pyRevit; native Revit, IronPython, CPython/.NET and WPF runtime have not been exercised in the offline workspace. Do not rely on this candidate for submission drawings until the relevant native tests pass.

## What is included

- Retains the existing Auto Dim ribbon button. The setup window uses the Lora gold/charcoal theme. Source instances, available categories, profiles, rule choices, check all / clear and layout settings are in one window. A second review window chooses **only the host's linear dimension types** as the final setup step, offers a type sample (generic ticks, actual text height when available), shows a schematic plan of the proposed dimension-line segments, and supports individually checking/unchecking proposals. It is not an in-view Revit temporary-graphics overlay; labels and native ticks are not exact renderings.
- Source choices: host, direct loaded RVT links or both. Revit 2024–2026 use the host-view/link-instance collector. Revit 2023, failed/empty supported-category collectors and explicit Pick Elements mode use native linked-element picks. Unloaded/tilted links cannot be selected. No full linked-document visibility fallback. The collector is not exact for occlusion and complex/split/nonrectangular crops.
- Coordinate transforms account for linked instance rotations/translations and reflection. Wall/family geometry is read in its owning document; all dimensions are written in the host view. Source identity uses link instance ID, not the name or linked element ID alone. Original planar solid references are used; copied instance geometry references are not substituted.
- Scope: active plan, explicit host/link picks or enclosing rectangle (conservative transformed element bounding-box test in the active view directions). When picking openings, select the hosting wall as well. In Revit 2023, linked items must be picked even in area mode.
- Rules:
  - straight-wall length, wall thickness;
  - hosted door/window complete Left/Right reference pairs: individual opening width or an opening-and-wall-gap chain (must also include usable wall end faces);
  - overall outer extremes of selected parallel walls, not automatic façade perimeter detection;
  - clear face-to-face between exactly two selected, parallel, longitudinally overlapping walls (including a host wall and a linked wall); no automatic room recognition, centreline or guaranteed finish/core classification;
  - straight parallel grid chain, including selected linked grids; coincident grids are reduced to one stable representative;
  - two sizes of upright compatible column families with unique typed Left/Right and Front/Back references; reference-plane spacing may differ from physical width in a nonstandard family.
- Page/model-space placement (scale-aware paper offsets), reverse side, and bounded separation of overlapping proposed parallel line segments. The separation heuristic does not detect text, symbols, other annotations or every type of overlap.
- Read-only active-view linear dimension audit: same-type repeated signatures and unresolved references. It does not remove/recreate any existing dimensions.
- Local user presets, with general arrangement/exterior/interior/opening/clearance/grid-and-column profiles and personal saved configurations. Named settings and last-used settings are written to pyRevit config after the creation transaction. Source IDs and project-specific type IDs are not persisted. Profiles are drafting aids, not Singapore authority compliance certification.
- Stable-reference signature checking occurs in review and again before commit. An Autodesk native dimension may reject a converted linked reference. The command tries the recognized dimension wrapper only if parsing preserves the intended link instance/element and canonical tokens. If that proposal returns no native dimension, the verified original wrapper can be retried **after a confirmed subtransaction rollback**. Reference wrapper formats are not a guaranteed public API contract. Creation failures are reported, and only a committed host transaction can report committed dimensions.
- If the WPF components cannot import/load, an explicit confirmation offers a simpler list workflow using default model offsets. The shared Lora checklist, selection and confirmation dialogs are attempted first; native pyRevit dialogs remain the last-resort fallback if shared WPF dialogs fail. It supports profiles and custom categories/rules, but no graphical preview, personal preset controls, or area picker in that fallback.

## Main Revit link selection

The source picker lists the host and each top-level Revit link type, using the type's Project Browser name rather than its instance name. All eligible visible placements of a checked RVT type are included automatically; each retains its separate instance ID and transform. Root types with no available visible placement are disabled. Nested link types are not shown or dimensioned by this direct-link workflow. A file separately linked directly into the host is a separate eligible root type. Hidden/unloaded or unsupported placements are skipped; Revit 2023 or an unavailable automatic scan may still require explicit visible element picks. The native list fallback uses the same grouped selection as the graphical dialog.

## Existing dimension tidy-up and graphical review

- Open Auto Dim in an editable plan view and choose **Tidy existing dimensions**. Optionally preselect dimension annotations before opening. Choose the paper-space lane spacing (1–30 mm, default 6 mm), and direction; refresh the before/after overlay before applying.
- Tidy uses the measured origins and values of supported straight linear dimension segments. It separates overlapping parallel spans with bounded moves, keeps unselected dimensions and protected (pinned, locked, grouped, equal-constrained, unavailable-reference or custom-text) dimensions as obstacles when measurable, and reports unsupported/unresolved cases. It does not delete or recreate dimensions, edit text, repair duplicate references, or detect all text/annotation collisions. It does not guarantee a complete drawing layout or submission compliance.
- Apply requires a current preview and explicit confirmation. A single transaction moves existing dimensions, regenerates, and compares their original IDs, types, ordered stable references, measured values and expected segment-origin positions; an unexpected result aborts the transaction. Native move behavior, Revit constraints, actual rendered text and worksharing have not been tested. Use Revit Undo for a successful committed tidy operation if needed.
- The larger Auto Dim review canvas shows actual projected straight wall/grid axes and projected door/window/column bounding outlines from the chosen view-scoped sources (capped at 500 context lines), proposed line endpoints and generic ticks, matching proposal IDs, selected/excluded colors, zoom and fit. Context/IDs are toggleable. The preview is schematic, not a full Revit rendering or exact witness/reference placement or dimension value. Native element geometry and reference creation logic are unchanged.
- The list-only fallback remains for dimension creation, but tidy requires the graphical preview and does not apply moves through a list-only fallback.

## Lora UI consistency

The setup and final review windows follow the MEP Tag Creation dialog and LoraDialogTheme's navy/violet palette, Segoe UI, section headings, rounded primary actions, secondary buttons and contrast states. Preview line colors use the same violet and muted slate palette. No dimension geometry, source selection algorithm, type filtering, or transaction behavior was changed by the theme correction. Native Revit pick prompts remain native. Native WPF loading, interactions and screen scaling still require a Windows/Revit environment.

## Use in a live test

1. Install a separate test copy from the feature branch, not alongside an enabled main copy with the same ribbon. Preserve an existing production installation and use disposable non-workshared RVTs. Confirm the branch/install path in pyRevit before running.
2. Open a floor plan, RCP or engineering plan. Run **Lora → Auto Dim**. Check the host or desired main RVT file(s); visible placements are included automatically. Pick a profile or customize categories/rules; choose scope and model/paper offset.
3. Click **Prepare dimensions**. For manual scope, complete Revit's native selection prompt (Tab/select links may be needed). If no valid items, read the scan notes before going back.
4. In review choose the actual host linear dimension type, examine the proposed lines and notes, uncheck undesired items, and click **Create selected dimensions**. Cancel/back makes no model writes. Read failure notes and compare with native manual dimensions.
5. Run Auto Dim → **Audit active view** for a read-only same-type duplicate/reference summary.

## Native acceptance matrix (not yet run)

For each target version, record the exact Revit build, pyRevit version, engine, linked display mode, test model and pass/fail.

| Case | Expected acceptance |
|---|---|
| Standalone host straight wall length and thickness | Match manually dimensioned native wall references; no duplicate after same-type rerun |
| Linked RVT only, same-origin | Linked witness references, dimension created solely in host view |
| Linked RVT rotated 90°, shifted XY and Z | Correct actual dimension value and host-plan position |
| Reflected/direct repeated links, separate instances | No instance ID collision; inspect actual reference identity and geometry |
| Hosted opening complete/incomplete plane refs | Only compatible selected pairs; missing family refs are skipped/reported |
| Revit 2023 native linked picks | Only picked visible link items; no whole-building scan |
| Revit 2024+ collector exception/empty result | Explicit link pick fallback; no hidden-floor scan |
| Unloaded/hidden link, complex crop/linked overrides | Verify view-scope results manually; no modifications to link |
| Two parallel walls in one or two sources | Correct clear gap, reject coincident/overlapping/nonparallel/nonoverlapping walls |
| Linked and host straight grids; coincident grids | Correct native grid spacing; report incompatible references |
| Upright compatible rectangular columns | Compare typed reference-plane widths against manually dimensioned family planes |
| Review cancel, back, duplicate and failed native proposal | No unintended writes; failed subtransactions not reported as created |
| Rerun with different type | Duplicate policy is per type; equivalent geometry with a different type may be created intentionally |
| Paper-space offset at 1:50 / 1:100 | Correct scale conversion; review overlaps and line placement |
| Link reload after moving wall | Verify native associativity and correct dimension update; not assumed |
| WPF theme/controls at varied screen scales and engines | Controls fit, no clipped/frozen dialog; explicit fallback if window fails |
| Local presets, active-view audit and cancellation | Config persists, audit is read-only, user selection honored |

## Offline verification

Run in repository root:

`python tests/test_autodim_studio.py`

This executes the command and engine against simulated Revit/pyRevit APIs and simulates the WPF controller's event handlers. It does **not** run native XAML loaders, Revit's dimension creation, actual view rendering, Autodesk geometry or IronPython. The two XAML files are parsed as XML; that is not WPF layout validation. Production Python modules were compiled under the available Python 3. Targeting Python 2.7 syntax is not an IronPython runtime claim.

## Deferred

Full architectural perimeter / multi-chain building recognition, automatic rooms and finish/core-face classification, wall centres, beams, slabs, stairs, MEP, section/elevation vertical dimensions, nested links, CAD/IFC-import references, actual in-Revit temporary graphics, exact family tick/units preview, annotation/text collision avoidance, automatic dimension refresh/repair, and multi-view batch processing remain future work. Scan-only categories are visibly disabled. Do not infer regulatory compliance; project and authority requirements must be separately verified.
