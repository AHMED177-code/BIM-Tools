# Spec: Slope

Checks the slope of drainage pipes and shows the result. Never modifies a pipe.

## User stories

### 1. Find the pipes that are too flat

As a plumbing BIM coordinator, I want every drainage pipe compared with a minimum
slope, so that I find problems before the site does.

- Pipes checked: Sanitary and Storm systems. Vents are not checked in V1.
- Default minimums, editable before each check: 2% up to and including 80 mm,
  1% above 80 mm.
- Slope is measured between the two ends of the pipe.
- Pipes steeper than 45 degrees count as vertical and are skipped.
- A tolerance of 0.05% (editable) avoids false alarms from rounding.

### 2. Read a clear report

As a plumbing BIM coordinator, I want a table of results, so that I can correct
the pipes one by one.

- Totals: compliant, too flat, skipped.
- For each pipe that is too flat: diameter, length, measured slope, required slope
  and a link that selects it.
- Too-flat pipes shorter than 300 mm (editable) go to a second table, after the
  longer ones. They are never hidden. This limit is a display choice, not a code rule.
- The report says that the direction of flow is not checked.
- The report says that it is a checking aid, not proof of code compliance.

### 3. See the result in 3D

As a plumbing BIM coordinator, I want a coloured view, so that I can locate the
problems and explain them.

- After confirmation, a 3D view named `BIM Tools - Slope Check` is created, or
  refreshed if it already exists.
- Compliant pipes are green, too-flat pipes are red and short too-flat pipes are
  orange.
- No other view changes. Answering No keeps the report and creates no view.

## Out of scope

Correcting slopes, vents, flow direction and pipe sizing.

## Versions and quality (all tools)

- Must work in Revit 2024, 2025, 2026 and 2027.
- Calculations live in a separate module without Revit, covered by tests on both
  IronPython engines.
- Real tests are done on a copy in Revit 2024 and 2026. Until someone tests 2025
  and 2027, the documentation says "designed for", not "tested".
