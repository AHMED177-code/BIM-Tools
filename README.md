# BIM Tools

A pyRevit extension for MEP coordination in Revit: one **BIM Tools** tab with
three panels.

| Panel | What it does | Changes the model? |
|---|---|---|
| [MEP Worksets](#mep-worksets) | Creates MEP worksets from the system types and sorts the elements into them | Yes, after confirmation |
| [MEP Supports](#mep-supports) | Places hangers along pipes, with rods up to the slab above, and updates them when the pipes change | Yes, after confirmation |
| [Pipe Slope](#pipe-slope) | Finds drainage pipes that are too flat and shows them in a coloured 3D view | Never the pipes; the 3D view only after confirmation |

Each tool shows its result or a preview before it changes anything. Use a copy of
your model.

## Status

Tested in **Revit 2026** on one model. **Revit 2024, 2025 and 2027:** designed for,
not tested yet.

| Tool | Tested in Revit 2026 | Not tested in Revit yet |
|---|---|---|
| MEP Worksets, piping | 2,605 of 2,609 elements sorted. Revit refused the other 4, which stayed in place and were reported | |
| MEP Worksets, ventilation | 40 of 40 ducts and fittings sorted | Air terminals, duct accessories and flex ducts: simulated only |
| MEP Supports, placing | 4 supports placed and kept on two insulated pipes. The whole model, more than 100 supports, in test runs that were cancelled | |
| MEP Supports, updating | Supports followed a pipe moved up, down and sideways. Turned, longer, shorter and resized pipes in test runs that were cancelled | Supports in a group or borrowed by a colleague |
| MEP Supports, Mark and Comments | Filled on 2 supports from the system of their pipe. Text changed by hand is kept, in test runs that were cancelled | Pipes without a system |
| Pipe Slope | 535 pipes checked: 201 compliant, 334 too flat (189 of them shorter than 300 mm). 3D view created and refreshed | |

## Installation

Requirements: Revit and pyRevit. MEP Worksets also needs a model with worksharing enabled.

**With the pyRevit Extension Manager**

1. In Revit, open the **pyRevit** tab, then **Extensions**.
2. In **Git URL**, paste `https://github.com/AHMED177-code/BIM-Tools.git`. No token is needed.
3. Click **Add and install**. The **BIM Tools** tab appears after pyRevit reloads.

**By hand**

1. Download this repository as a ZIP file and extract it.
2. Rename the folder that contains `BIM Tools.tab` to `BIM-Tools.extension`.
3. In the pyRevit settings, add the folder that contains `BIM-Tools.extension` to the custom
   extension folders, then reload.

Hold the pointer over a button to see its animation.

## MEP Worksets

![MEP Worksets sorting the elements by system](docs/images/worksets-animation.gif)

1. Reads the pipes and ducts with their fittings, accessories and flexible
   parts, and the air terminals.
2. Shows an editable preview: proposed workset, elements to move, cases to decide.
3. Asks for confirmation, then creates the worksets and moves the elements.
4. Shows a report with the failures and the elements without a system.

### Naming convention

| Prefix | Content | Example |
|---|---|---|
| `PL_AL_` | Plumbing, water supply (*alimentation*) | `PL_AL_EAU_POTABLE_CHAUDE` |
| `PL_DR_` | Plumbing, drainage | `PL_DR_SANITAIRE` |
| `PL_` | Gas and compressed air | `PL_GAZ` |
| `CR_` | Heating and cooling (*chauffage / refroidissement*) | `CR_CHAUFFAGE_RETOUR` |
| `VE_` | Ventilation: every duct system | `VE_SUPPLY_AIR` |

Workset names follow the language of the system types in the model: a French
model gives French names, an English model gives `PL_AL_DOMESTIC_COLD_WATER`.

An equivalent workset already in the model (e.g. `PL_EAU_POTABLE_CHAUDE`) is
reused. The rules can be edited at the top of `lib/workset_rules.py`.

### Elements left in place

- Elements without a system, grouped, nested or borrowed by a colleague
- Piping elements outside the `PL_` and `CR_` worksets or the default workset
- Duct elements outside the `VE_` worksets or the default workset
- Protected worksets: supports, openings, sleeves, access panels, etc.

### Limits

- No fire protection
- Mechanical equipment, plumbing fixtures and duct insulation are not sorted

## MEP Supports

The panel has two buttons: **MEP Supports** and **Update Supports**.

![MEP Supports placing hangers up to the slab](docs/images/supports-animation.gif)

### Before the first run

Load at least one of these hanger families in the model. They are not supplied with
the extension.

| Family | Largest hanger |
|---|---|
| Anvil Fig. 260 | 12 in. |
| Cooper B-Line B3100 | 12 in. |
| Anvil Fig. 69 | 8 in. |
| Bibby steel support hanger | 6 in. |
| Anvil Fig. 65 | 4 in. |
| ASC CT-65 | 4 in. |

The family names must stay as supplied by the manufacturer. Load the slabs too: they
can be in the model or in a loaded Revit link.

### Placing supports

1. Select the pipes, then click **MEP Supports**.
2. Choose the family, check the settings and enter the slab thickness. It is kept in the
   model for the next run.
3. Check the preview: spacing, number of supports, hanger size, and height up to the slab.
4. Click **Place supports** and confirm. A report lists the supports placed, the pipes
   skipped and the reasons.

How each support is calculated:

- **Spacing:** supports are evenly spaced, 300 mm from each pipe end, and never further
  apart than the maximum for the material.
- **Hanger:** the size of the pipe. An insulated pipe gets a hanger that goes around its
  insulation.
- **Rod:** up to the underside of the first slab found above. Without a slab, up to the next
  level minus the slab thickness.
- **Mark:** the system name of the pipe and a unique number, e.g. `Sanitary 1-001`.
- **Comments:** the system type of the pipe, e.g. `Sanitary`.
- **Workset:** the one of the pipe.

### Default values

All of them can be edited before each run. **They are starting values: check them
against the code and the manufacturer's data for your project.**

| Material | Maximum spacing |
|---|---|
| Steel, under 6 in. | 2,500 mm |
| Steel, 6 in. and over | 3,750 mm |
| Hard copper, up to 1 in. | 2,500 mm |
| Hard copper, over 1 in. | 3,000 mm |
| Soft copper | 2,500 mm |
| Cast iron | 3,000 mm (1,000 mm for short pieces) |
| ABS or PVC | 1,200 mm |
| CPVC | 1,000 mm |
| PEX | 800 mm |

| Pipe size | Rod |
|---|---|
| Up to 2 in. | 1/4 in. |
| Over 2 in., up to 4 in. | 3/8 in. |
| Over 4 in. | 1/2 in. |

### Pipes that are skipped

The preview and the report give the reason:

- Shorter than 300 mm, or steeper than 10%
- Already equipped by this tool
- No hanger of the family is large enough
- No slab or level above, or a slab too close to the pipe
- A slab more than 1,500 mm above the pipe

### Updating supports

![Update Supports following a moved pipe](docs/images/update-supports-animation.gif)

Nothing follows a pipe automatically. After a change, click **Update Supports**: it works
on the selected pipes, or on every pipe with supports when none is selected.

| Change | What happens |
|---|---|
| Pipe moved, raised or turned, or slab changed | Supports follow and rods are recalculated |
| Pipe size or insulation changed | The hanger, and the rod if needed, are changed |
| Pipe longer or shorter | Supports are added or removed |
| Pipe in another system | Mark and Comments are changed |
| Support moved by hand | It goes back to its calculated position; the preview says so |
| Support deleted by hand | It is not put back |
| Mark or Comments changed by hand | Your text is kept |
| Pipe deleted, or no slab reachable any more | Supports are listed and left as they are |
| Support pinned, in a group or borrowed by a colleague | The whole pipe is listed and left as it is |

### Limits

- Pipes only: no ducts, cable trays, trapeze or seismic supports
- No extra supports at joints, branch ends and changes of direction
- Spacing does not continue through fittings
- No insulation shields or saddles, and no anchor hardware
- Loads and strength are not calculated

## Pipe Slope

![Pipe Slope comparing each pipe with its minimum](docs/images/slope-animation.gif)

1. Click **Pipe Slope** and check the minimum slopes: 2% up to 80 mm and 1% above, by default.
2. Read the report: every Sanitary and Storm pipe that is too flat, with its measured slope
   and a link that selects it. Pipes shorter than 300 mm are in a second table.
3. If you agree, a 3D view named `BIM Tools - Slope Check` is created or refreshed.

| Colour | Meaning |
|---|---|
| Green | Compliant |
| Red | Too flat |
| Orange | Too flat, but shorter than 300 mm |
| Light grey | Everything else |

Vents and the direction of flow are not checked.

## Design aid only

MEP Supports and Pipe Slope help to prepare and check a model. They are **not proof of code
compliance** and do not replace the judgement of a qualified professional.

## Tests

The rules are tested without Revit, on Python 3 and on both pyRevit engines
(IronPython 2.7 and 3.4):

- `tests/test_rules.py`: workset names and sorting
- `tests/test_supports.py`: spacing, anchors, hangers, updates and Marks
- `tests/test_slope.py`: slopes

The specifications are in the `specs` folder.

## Documentation

[BIM Tools documentation (PDF)](docs/BIM-Tools-documentation.pdf): the idea, the tools, the
technical choices and the results.

## License

[MIT](LICENSE). Not affiliated with Autodesk or with the hanger manufacturers. Product names
belong to their owners.
