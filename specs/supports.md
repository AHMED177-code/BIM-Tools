# Spec: Supports

Places supports along the selected pipes at a calculated spacing. Each rod goes up
to the underside of the slab above.

## User stories

### 1. Use the support families of the project

As a BIM coordinator, I want to use a support family already loaded in my model, so
that the supports match the products of the project.

- The tool lists the loaded families it can drive: single-rod supports whose pipe
  size and rod length can be set on each support. V1 is prepared with six
  manufacturer clevis and ring hangers.
- A family it cannot drive is not offered, and the report says why. Double-rod
  strut hangers are not in V1.
- No family is shipped with the extension and none is stored in this repository:
  their distribution rights are not verified.
- A family saved in Revit 2026 cannot be used in 2024 or 2025. Those versions need
  families saved in their own format or an older one.
- Postponed: a simple generic family in Revit 2024 format.

### 2. Choose the pipes and settings

As a BIM coordinator, I want to select one or more pipes, so that I control where
supports are placed.

- The material is read from each pipe. If it is not recognised, the tool asks.
- Maximum spacings have default values and are editable.
- Rod diameters are chosen in a list of exact inch sizes: 1/4, 3/8, 1/2 and 5/8 in.
  Defaults: 1/4 in. for pipes up to 2 in., 3/8 in. up to 4 in. and 1/2 in. above.
  The families build a wrong shape with any other size. They replace the
  6, 8 and 13 mm first chosen. That 1/2 in. (12.7 mm) satisfies the 13 mm of the code
  is still to be confirmed for Quebec.
- Distance from each pipe end: 300 mm by default, editable.
- Slab thickness: one setting per project. It is asked the first time, kept in the
  model and proposed again at the next run, where it can be changed. There is no
  default value: the tool never guesses it.
- The thickness is saved in the same confirmed operation as the supports. Cancel
  saves nothing.

### 2b. Anchor the rod under the slab

As a BIM coordinator, I want each rod to stop at the underside of the slab above, so
that its length is right.

The anchor height is found in this order:

1. **Real slab:** the underside of the first floor found straight above the support,
   in the model or in a loaded link.
2. **Level:** the first level above the pipe, minus the slab thickness of the project.
   This assumes that the level is at the top of the slab.
3. **Neither:** the support is not placed and is listed with the reason, for example
   on the top storey.

A support is also listed and not placed when the anchor is too close to the pipe for
the smallest rod of the family.

The same applies when the anchor is more than 1,500 mm above the pipe axis (editable,
a choice of the project owner, not a code value). Such a pipe usually runs near the
floor and is fixed to a wall or to the floor instead.

### 3. Check before placing

As a BIM coordinator, I want a preview, so that I can check the numbers first.

- For each pipe: length, diameter, material, maximum spacing, actual spacing and
  number of supports.
- For each pipe: how the anchor was found (slab or level) and the shortest and
  longest rod.
- For each pipe: the file of the slab used, this model or the name of the link. A slab of
  an architectural link may only be a floor finish.
- Supports are evenly spaced and never exceed the maximum spacing.
- Example: a 9,000 mm PVC pipe, 1,200 mm maximum and 300 mm at each end gives
  8 supports every 1,200 mm.
- A pipe no longer than both end distances together gets one support, in the
  middle.
- Two supports are never closer than 300 mm (editable, a choice of the project
  owner, not a code value): the pipe then gets one support in the middle, as long
  as the maximum spacing is respected.
- Metric DN150 counts as 6 in. for steel, so the size limit is 150 mm.
- Skipped and listed with the reason: pipes shorter than 300 mm, and pipes
  steeper than 10%.
- A pipe that already has supports placed by this tool is reported and not processed again.
- Cancel changes nothing.

### 4. Place the supports

As a BIM coordinator, I want all supports placed in one step, so that the model is
complete without manual work.

- Supports are placed only after confirmation, in a single operation. If it
  fails, nothing is kept.
- Each support follows the pipe direction and height, and its rod is vertical.
- The wide side of the hanger is across the pipe, so that it straddles it.
- An insulated pipe gets a hanger around its insulation: the smallest size of the family
  whose opening is at least the outside diameter plus twice the insulation. Never smaller
  than the size of the bare pipe. If the family has no such size, the pipe is skipped and
  the reason says so.
- Spacing and rod diameter still follow the size of the pipe itself.
- After placing, the tool measures the top of each rod. A rod that does not reach the
  anchor within 5 mm is reported.
- Pipes are not cut, moved or reconnected.
- In a workshared model, each support goes in the workset of its pipe.
- Each support remembers its pipe, so that duplicates can be detected.

### 5. Read the report

As a BIM coordinator, I want a report, so that I know what still needs attention.

- Supports placed, pipes skipped and failures, with links.
- Reminders: extra supports at joints, branch ends and changes of direction are
  not placed, spacing does not continue through fittings, and insulation shields or
  saddles are not placed.
- The report says that it is a design aid, not proof of code compliance.

### 6. Update the supports after a change

As a BIM coordinator, I want the supports to follow their pipe when it changes, so
that they stay right during coordination.

- A separate "Update Supports" button in the MEP Supports panel. Nothing is updated
  automatically.
- It works on the selected pipes, or on every pipe that has supports of this tool when
  no pipe is selected.
- The supports are found by the pipe they remember, and calculated again with the
  settings used when they were placed. Placing therefore stores those settings on each
  support: spacings, rods, distances, maximum height, slab thickness and material
  answers.
- Pipe moved, turned or raised, or slab changed: supports are moved and turned, and rods
  recalculated up to the slab.
- Pipe size or insulation changed: hanger size and rod diameter follow.
- Pipe length changed: positions are calculated again, and supports are added or removed
  if needed.
- Nothing changed (within 1 mm): the support is not touched.
- Pipe deleted: its supports are listed, never deleted by the tool.
- No anchor possible any more, for example a pipe now inside the slab: the supports stay
  as they are and are listed.
- A support moved by hand goes back to its calculated position. The preview says so first.
- Supports placed before the settings were stored are listed and not updated.
- A support deleted by hand is not put back: it is listed.
- A pinned, grouped or borrowed support, a hand copy, or a changed pipe material: the
  whole pipe is listed and left as it is.
- A slab that could not be read, for example an unloaded link: a pipe whose anchors would
  change is listed and left as it is.
- A pipe split in Revit: supports beyond its new end are removed; the new piece gets none.
- Preview of what is moved, added, removed and left alone, then confirmation, in a
  single operation that keeps all or nothing. Rods are measured as when placing.

### 7. Identify each support by its system

As a BIM coordinator, I want each support to carry the system of its pipe, so that I can
schedule and filter supports by system.

- Mark: the System Name of the pipe and a number, unique in the model, for example
  "Sanitary 1-001".
- Comments: the System Type of the pipe, for example "Sanitary".
- Numbers continue after the highest one used for that system. Existing supports are
  never renumbered, so gaps can appear.
- Update supports: when the pipe changes system, Mark and Comments follow. Supports
  placed before this story get theirs if the fields are empty.
- A Mark or Comments changed by hand is never overwritten: it is listed.
- A pipe without a system: the support is placed, both fields stay empty, and it is listed.
- The System fields of the support itself are not filled: Revit makes them read-only.

## Out of scope

Anchor hardware and its strength, a different slab thickness for each level, beams,
double-rod and trapeze supports, ducts, seismic supports, loads, and insulation shields or saddles.

## Versions and quality (all tools)

- Must work in Revit 2024, 2025, 2026 and 2027.
- Calculations live in a separate module without Revit, covered by tests on both
  IronPython engines.
- Real tests are done on a copy in Revit 2024 and 2026. Until someone tests 2025
  and 2027, the documentation says "designed for", not "tested".
