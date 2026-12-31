# Spec: Ventilation in MEP Worksets

Adds air systems to the existing Worksets button. Same preview, same
confirmation, same report.

## User stories

### 1. See the air systems in the preview

As a BIM coordinator, I want the duct systems listed with the piping systems, so
that I sort the whole MEP model with one tool.

- Read: ducts, duct fittings, duct accessories, flex ducts and air terminals.
- Not read: mechanical equipment, often connected to several systems.
- One line per duct system type. A duct system and a piping system with the same
  name stay on two separate lines.
- A model without ducts gives the same preview as before. A model with ducts and
  no pipes also works.

### 2. Get a clear workset name

As a BIM coordinator, I want simple names, so that the function is readable at
once.

| System type | Workset |
|---|---|
| Supply Air | `VE_SUPPLY_AIR` |
| Return Air | `VE_RETURN_AIR` |
| Exhaust Air | `VE_EXHAUST_AIR` |

- The name is `VE_` followed by the system type name, in the language of the
  model, without its leading code.
- Every duct system gets `VE_`. The piping keywords (vent, drain, heating...) are
  not applied to ducts.
- Temporary and generic systems stay to be decided, as for piping.
- An existing workset with the same name is reused. Names stay editable.

### 3. Sort the ducts without touching the pipes

As a BIM coordinator, I want each discipline to stay in its own worksets, so that
the tool never mixes them.

- A duct element is moved only from a `VE_` workset or a default workset.
- A duct element found in `PL_` or `CR_` is left in place and reported.
- A piping element found in `VE_` is still left in place, as today.
- Protected worksets, groups, borrowed elements and refused batches behave as they
  do for piping.
- Everything remains a single undo step.

## Out of scope

Mechanical equipment, fire protection, duct insulation, plumbing fixtures.
Plumbing vents are already handled as `PL_DR_`.

## Versions and quality

- Designed for Revit 2024 to 2027, on both IronPython engines.
- Real test on a copy in Revit 2026. In the course model: 40 elements (25 ducts and
  15 fittings), all Supply Air, go from `VE_` to `VE_SUPPLY_AIR`.
