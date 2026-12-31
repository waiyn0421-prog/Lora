# Lora In-Place Family Studio 2.0

**Ribbon:** Lora > Family > In-Place Family Studio (existing bundle path retained).
**Targets:** Revit 2023–2026, pyRevit IronPython 2.7 (including 6.5.5 as a target). Live host verification is pending. Do not use first on production files.

## Workflow

1. Select in-place instances from Revit's selection, pick elements, active view, or project. Search name, category, level or ID; select filtered rows or select multiple rows. Unselected rows are not affected.
2. Configure naming. Automatic mode uses project-originator-volume-level-type-role-number, with project codes and sequence width editable. Set the originator code. AUTO on project/level/role uses project number, original level name, or an English-category role suggestion respectively. ISO-style codes must be nonempty alphanumeric strings; set a project code manually if the extracted value does not fit. The type RF is a configurable example, not an ISO requirement. This is based on the seven-field information-container convention used in UK National Annex guidance, not a universal RFA naming specification.
3. Manual mode uses a list of fields: add, update, delete and reorder; choose literal text, Revit project number/name, original family, category, level, material (only unambiguous), mark, type mark, element ID, sequence or a specified unique element/type parameter name. Select delimiter and uppercase. A manual name without a sequence is permitted. Use the name override on an analyzed row for any fully custom filename.
4. Save/export and import the naming preset JSON; last successfully started batch's naming settings are also stored in the current Windows user's AppData Lora folder. Presets contain naming fields/codes only. Store custom project/HiVE presets as separately named JSON files. No model data is transmitted by the command.
5. Configure category, explicit RFT or auto recommendation, material, subcategory, geometry mode, family origin, parameter list, output folder and output mode. Analysis shows geometry bounds and counts, suggested template and warnings. Duplicate or invalid names will block the batch until fixed or the affected rows are deselected. Analyze is read-only.
6. Create Families. Warnings require confirmation. Conversion continues per element on ordinary failures; cancellation takes effect between elements. A rollback uncertainty stops further processing. View the result in pyRevit output and optional CSV.

## Geometry and project safety

- **Export Family Only** is default and is the recommended first use. RFA files do not overwrite existing files. Existing loaded family names are rejected as well.
- **Preserve Geometry** creates a FreeFormElement per valid exposed positive-volume solid. A failed solid creation fails the family, not a silent partial success. Meshes, curves and unsupported nested geometry are flagged; the conversion is not a reconstruction of source sketches, formulas, voids, joins, hosted relationships, reference planes or constraints.
- **Combine Geometry** attempts Boolean union; separate solids are retained on failures or when preserving incompatible material groups. Union may change volumes for overlapping solids. In-project placement must match original metrics.
- **Cutting Family** is export-only; only explicit template-supported void settings are applied. Existing host cutting relationships are not recreated. Verify cuts manually.
- Origins: bounding minimum, bottom center, geometry/bounds center, original point location if available, or user-picked project point. World orientation of copied geometry is kept; original local axes and rotation parameters are not reconstructed. Custom point applies to all selected elements.
- Basic material graphics properties are copied per solid when faces share one known material, or an explicit material override can be applied. Mixed face assignments, appearance assets, textures, thermal/physical assets and parameter associations are not preserved. Category and template must be compatible; Revit may reject special or hosted categories. Template recommendations are heuristics using English template filenames; browse manually when needed.
- Specify exact names of parameters to transfer; use existing compatible family parameters (GUID or built-in ID when available), or matching shared parameter GUID definitions from the existing configured shared parameter file. No shared parameter file or project bindings are modified. Instance/type is inferred from the source; missing/ambiguous values, incompatible storage/specification/instance-type, unavailable definitions, read-only parameters and document-specific ElementId references are reported. Check IFC+SG and HDB MCR mappings manually. No automatic regulatory compliance claim.
- **Create and Place** targets non-hosted OneLevelBased templates. New instance bounds are compared within 1 mm, and total solid volume within 0.1%. Failure rolls back the project transaction group where Revit allows; already exported RFA remains. Original retained.
- **Replace Original** is opt-in, non-workshared only, and requires confirmation. Pinned, hosted, grouped, assembly, design option and dependent elements are blocked. Source warnings and transfer warnings block replacement. A deletion probe must roll back and report only the source ID, then actual placement must pass geometry checks and one-to-one intersection-volume checks, and actual deletion must remove only that original ID. Never assume all tags, dimensions, join/constraint semantics or references will survive; model ownership and semantic dependencies may still require review. Make a backup and use disposable models first. Revit Undo does not remove exported files.
- This is a modal WPF Studio and runs Revit API operations on the command thread. Closing/canceling before creation does not change models. Family-document creation and RFA export have external filesystem effects independent of the project transaction.

## Verification status

Offline checks: naming and duplicate tests plus XAML control wiring, Python syntax and PNG header checks. Run `python -m unittest discover -s tests -p "test_lora_in_place*.py" -v` outside Revit. Python 2 grammar inspection is not equivalent to IronPython execution. The Revit API methods, XAML rendering, RFA conversion, placement, parameter/material results and project rollback have **not** been exercised in live Revit.

Recommended first live check for each Revit 2023, 2024, 2025, 2026 / pyRevit 6.5.5 installation:

- Open a backed-up non-workshared disposable test project containing an isolated generic-model in-place extrusion and a multi-solid object.
- Check both naming modes, sequence, duplicate rejection, preset import/export, category and template suggestions.
- Export only and open RFA: check solid count, size, materials, category, origin and parameter behavior.
- Load/place in disposable project and compare position, bounds and volume; check Undo.
- Exercise failed geometry and template paths, hosted/void and mixed material examples, cancellation and report.
- Only after non-destructive passes, check replacement on an isolated disposable source, then verify rejection on pinned, grouped or dependent objects. Inspect model semantics and Undo.
