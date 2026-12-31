# -*- coding: utf-8 -*-
"""Places hanger supports along the selected pipes, after a preview of where
they go and how high each rod reaches. Nothing is changed before confirmation."""
# Makes 1 / 2 give 0.5 on IronPython 2.7, as it does on Python 3
from __future__ import division

import clr
# The button starts in a fresh engine where the Windows display libraries are
# not loaded yet: without these lines the imports below fail
for library in ("PresentationCore", "PresentationFramework", "WindowsBase"):
    clr.AddReference(library)
# DataTable lives in a different library depending on the .NET version
for library in ("System.Data", "System.Data.Common"):
    try:
        clr.AddReference(library)
    except Exception:
        pass

import System
from System import Double, Int32, String
from System.Data import DataTable
from System.Windows import (GridLength, SizeToContent, SystemParameters,
                            TextWrapping, Thickness, VerticalAlignment,
                            Visibility)
from System.Windows.Controls import (ColumnDefinition, ComboBox,
                                     DataGridLength, DataGridTextColumn, Grid,
                                     TextBlock, TextBox)
from System.Windows.Data import Binding

from pyrevit import DB, UI, forms, revit, script
from Autodesk.Revit.Exceptions import OperationCanceledException

import support_rules as rules
import support_placing as placing
from support_model import (Floors, REASON_UNREADABLE, read_levels,
                           read_pipe)
from support_ui import (check_document, link_list, safe, show_problems,
                        system_text)

TITLE = u"BIM Tools - MEP Supports"
MAX_ROWS = 200                 # longest table shown in the report
NOT_CHANGED = u"The model was not modified."
MODIFIED = (u"The model was modified. The tool did not save or synchronise it. "
            u"One Ctrl+Z undoes everything.")
CHOOSE = u"Choose..."

# Boxes of the window: (setting, label), one list for each group
PLACING_FIELDS = [
    ("end_distance_mm", u"Distance from each pipe end (mm)"),
    ("minimum_gap_mm", u"Minimum gap between supports (mm)"),
    ("maximum_height_mm", u"Maximum height, pipe axis to anchor (mm)"),
]
SPACING_FIELDS = [
    ("steel_small_spacing_mm", u"Steel under 6 in. (DN150)"),
    ("steel_large_spacing_mm", u"Steel 6 in. and over"),
    ("copper_hard_small_spacing_mm", u"Hard copper, 1 in. or less"),
    ("copper_hard_large_spacing_mm", u"Hard copper, over 1 in."),
    ("copper_soft_spacing_mm", u"Soft copper"),
    ("cast_iron_spacing_mm", u"Cast iron"),
    ("cast_iron_short_spacing_mm", u"Cast iron, short pieces"),
    ("abs_pvc_spacing_mm", u"ABS or PVC"),
    ("cpvc_spacing_mm", u"CPVC"),
    ("pex_spacing_mm", u"PEX"),
]
# Rod sizes are picked in a list, not typed
ROD_FIELDS = [
    ("rod_small_mm", u"Pipes up to 2 in."),
    ("rod_medium_mm", u"Pipes up to 4 in."),
    ("rod_large_mm", u"Pipes above 4 in."),
]
# Columns of the preview: name, header, type, width
COLUMNS = [
    ("Id", u"Pipe", String, 55),
    ("System", u"System name (type)", String, 110),
    ("Material", u"Material", String, 85), ("Size", u"Pipe size", String, 90),
    ("Insulation", u"Insulation (mm)", String, 66),
    ("Hanger", u"Hanger size", String, 55),
    ("Rod", u"Rod", String, 45),
    ("Length", u"Length (mm)", Int32, 55),
    ("Max", u"Max. spacing (mm)", Int32, 62),
    ("Actual", u"Actual spacing (mm)", Int32, 62),
    ("With", u"Supports with anchor", Int32, 62),
    ("Without", u"Supports without", Int32, 62),
    ("Method", u"Anchor from", String, 85),
    ("From", u"Slab from", String, 95),
    # Shortest and longest in one column, to keep the grid readable
    ("Height", u"Height, shortest - longest (mm)", String, 85),
    ("Note", u"Reason or note", String, 0),       # takes the space left
]
REMINDERS = [
    u"Extra supports at joints, branch ends and changes of direction are **not "
    u"placed**.",
    u"Spacing does not continue through fittings.",
    u"Insulation shields and saddles are **not placed**.",
    u"Heights go from the pipe axis to the anchor point. The level method "
    u"assumes that the level is at the top of the slab.",
    u"This is a design aid, **not proof of code compliance**.",
]


# ---------------------------------------------------------------------------
# THE SELECTION (no changes)
# ---------------------------------------------------------------------------

class PipeFilter(UI.Selection.ISelectionFilter):
    """Only pipes can be clicked while picking."""

    def AllowElement(self, element):
        return isinstance(element, DB.Plumbing.Pipe)

    def AllowReference(self, reference, point):
        return False


def select_pipes(doc, uidoc):
    """(pipes, number of ignored elements), or None if the user pressed Esc."""
    chosen = [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]
    pipes = [e for e in chosen if isinstance(e, DB.Plumbing.Pipe)]
    ignored = len(chosen) - len(pipes)
    # Nothing suitable selected yet: let the user click the pipes
    if not pipes:
        try:
            picked = uidoc.Selection.PickObjects(
                UI.Selection.ObjectType.Element, PipeFilter(),
                u"Select the pipes, then press Finish")
        except OperationCanceledException:
            return None
        pipes = [doc.GetElement(reference) for reference in picked]
    return pipes, ignored


# ---------------------------------------------------------------------------
# READING THE MODEL (no changes)
# ---------------------------------------------------------------------------

def read_families(doc):
    """Names of every family loaded in the model."""
    return [family.Name for family in
            DB.FilteredElementCollector(doc).OfClass(DB.Family)]


def read_saved_thickness(doc):
    """(text of the slab thickness saved in the model, problem message)."""
    try:
        return placing.saved_thickness(doc), u""
    except Exception as error:
        return u"", u"The saved value could not be read: {}".format(error)


# ---------------------------------------------------------------------------
# QUESTIONS ABOUT MATERIALS
# ---------------------------------------------------------------------------

def is_candidate(info):
    """True when the pipe can receive supports, so its material matters."""
    if info["reason"] or info["start"] is None:
        return False
    return (rules.check_pipe(info["start"], info["end"])["status"] == rules.OK
            and rules.nominal_inch_size(info["diameter_mm"])["status"]
            == rules.OK)


def read_materials(infos):
    """{material name: key or None} for every name, recognised once each."""
    return dict((name, rules.recognise_material(name)["material"])
                for name in set(i["material_name"] for i in infos))


def copper_needed(infos, materials, settings):
    """True when the temper of a copper pipe changes its spacing."""
    for info in infos:
        if is_candidate(info) and materials[info["material_name"]] == rules.COPPER:
            size = rules.nominal_inch_size(info["diameter_mm"])["size_mm"]
            if rules.max_spacing(rules.COPPER, size, settings)["status"] == rules.ASK:
                return True
    return False


# ---------------------------------------------------------------------------
# THE WINDOW
# ---------------------------------------------------------------------------

def show(element, visible=True):
    element.Visibility = Visibility.Visible if visible else Visibility.Collapsed


def labelled_row(panel, label, control, width, hint=u""):
    """One line: label, control and a grey hint."""
    row = Grid()
    row.Margin = Thickness(0, 2, 0, 2)
    for size in (GridLength(1, System.Windows.GridUnitType.Star),
                 GridLength(width), GridLength(90)):
        column = ColumnDefinition()
        column.Width = size
        row.ColumnDefinitions.Add(column)
    text = TextBlock()
    text.Text = label
    text.TextWrapping = TextWrapping.Wrap
    text.VerticalAlignment = VerticalAlignment.Center
    note = TextBlock()
    note.Text = hint
    note.Foreground = System.Windows.Media.Brushes.Gray
    note.Margin = Thickness(8, 0, 0, 0)
    note.VerticalAlignment = VerticalAlignment.Center
    for number, child in enumerate((text, control, note)):
        Grid.SetColumn(child, number)
        row.Children.Add(child)
    panel.Children.Add(row)


def material_combo():
    """A list of the materials, starting on "Choose..."."""
    combo = ComboBox()
    combo.Items.Add(CHOOSE)
    for key in rules.MATERIAL_CHOICES:
        combo.Items.Add(rules.MATERIAL_LABELS[key])
    combo.SelectedIndex = 0
    return combo


def chosen_material(combo):
    index = combo.SelectedIndex
    return rules.MATERIAL_CHOICES[index - 1] if index > 0 else None


class SettingsWindow(forms.WPFWindow):
    """Editable settings. 'choices' stays None if the user cancels."""

    def __init__(self, infos, ignored, families, rejected, saved, problem):
        forms.WPFWindow.__init__(self, script.get_bundle_file("ui.xaml"))
        self.infos = infos
        self.families = families
        self.choices = None
        # Never taller than the screen: the middle part then scrolls
        self.SizeToContent = SizeToContent.Height
        self.MaxHeight = SystemParameters.WorkArea.Height

        self.selection_text.Text = (
            u"{} pipe(s) selected. {} other element(s) ignored.".format(
                len(infos), ignored))
        for name in families:
            self.family_box.Items.Add(name)
        self.family_box.SelectedIndex = 0
        self.rejected_text.Text = u"\n".join(
            u"Not usable: {} ({})".format(n, why) for n, why in rejected)
        show(self.rejected_text, bool(rejected))

        self.thickness_box.Text = saved
        self.thickness_text.Text = problem or (
            u"Saved in this model." if saved else
            u"Not saved yet. There is no default. It may stay empty: supports "
            u"without a real slab above are then listed, not anchored.")

        # The numbers, with their default next to them
        self.boxes = []
        defaults = rules.SupportSettings()
        for panel, fields in ((self.placing_panel, PLACING_FIELDS),
                              (self.spacing_panel, SPACING_FIELDS)):
            for name, label in fields:
                box = TextBox()
                box.Text = u"{:g}".format(getattr(defaults, name))
                box.Height = 23
                labelled_row(panel, label, box, 70, u"default " + box.Text)
                self.boxes.append((name, label, box))

        # The rod sizes: a list of the accepted inch sizes
        self.rod_boxes = []
        for name, label in ROD_FIELDS:
            combo = ComboBox()
            for inches, size in rules.ROD_SIZES:
                combo.Items.Add(u"{} ({:g} mm)".format(inches, size))
            default = rules.rod_label(getattr(defaults, name))
            combo.SelectedIndex = [i for i, s in rules.ROD_SIZES].index(default)
            combo.Height = 23
            combo.Padding = Thickness(6, 2, 4, 2)
            labelled_row(self.rod_panel, label, combo, 135,
                         u"default " + default)
            self.rod_boxes.append((name, combo))

        # One question for each material name that is not recognised
        self.materials = read_materials(infos)
        self.material_boxes = {}
        candidates = [i for i in infos if is_candidate(i)]
        for name in sorted(set(i["material_name"] for i in candidates)):
            if self.materials[name] is None:
                combo = material_combo()
                labelled = TextBlock()
                labelled.Text = name
                labelled.TextWrapping = TextWrapping.Wrap
                self.material_panel.Children.Add(labelled)
                self.material_panel.Children.Add(combo)
                self.material_boxes[name] = combo
        show(self.material_group, bool(self.material_boxes))

        for key in (CHOOSE, rules.MATERIAL_LABELS[rules.COPPER_HARD],
                    rules.MATERIAL_LABELS[rules.COPPER_SOFT]):
            self.copper_box.Items.Add(key)
        self.copper_box.SelectedIndex = 0
        show(self.copper_group, copper_needed(infos, self.materials, None))
        show(self.short_check, any(
            self.materials[i["material_name"]] == rules.CAST_IRON
            or i["material_name"] in self.material_boxes for i in candidates))

        self.preview_button.Click += self.preview_clicked
        self.cancel_button.Click += self.cancel_clicked

    def cancel_clicked(self, sender, args):
        self.Close()

    def preview_clicked(self, sender, args):
        """Keep the window open until every value and answer is there."""
        messages = []
        typed = {}
        for name, label, box in self.boxes:
            typed[name] = box.Text
            messages.append(rules.check_typed(label, box.Text))
        for name, combo in self.rod_boxes:
            typed[name] = rules.ROD_SIZES[combo.SelectedIndex][1]
        thickness = self.thickness_box.Text.strip()
        label = u"Slab thickness (mm)"
        messages.append(rules.check_typed(label, thickness))
        if thickness:
            messages.extend(rules.validate_slab_thickness(thickness))
        settings = rules.SupportSettings(**typed)
        invalid = rules.validate_settings(settings)
        messages = [m for m in messages if m] + invalid

        # The material questions
        answers = dict(self.materials)
        for name, combo in self.material_boxes.items():
            answers[name] = chosen_material(combo)
            if answers[name] is None:
                messages.append(u"Choose the material of: {}".format(name))
        # The copper question, only when a pipe needs it
        temper = {1: rules.COPPER_HARD, 2: rules.COPPER_SOFT}.get(
            self.copper_box.SelectedIndex)
        if not invalid and copper_needed(self.infos, self.materials, settings):
            show(self.copper_group)
            if temper is None:
                messages.append(u"Choose the temper of the copper pipes.")

        if messages:
            self.errors.Text = u"\n".join(messages)
            show(self.errors)
            return
        self.choices = {
            "family": self.families[self.family_box.SelectedIndex],
            "thickness": thickness or None,
            "settings": settings,
            "materials": answers,
            "temper": temper,
            "short_pieces": bool(self.short_check.IsChecked),
        }
        self.Close()


# ---------------------------------------------------------------------------
# THE CALCULATION (all the rules are in support_rules.py)
# ---------------------------------------------------------------------------

def mark_placed(infos, placed):
    """Set aside the pipes that already have supports of this tool."""
    for info in infos:
        count = placed.get(info["unique_id"])
        if count and not info["reason"]:
            info["reason"] = rules.already_placed_reason(count)


def calculate(infos, choices, levels, floors):
    """One result for every pipe."""
    results = []
    for info in infos:
        material = choices["materials"][info["material_name"]]
        # The copper answer is only used where the temper was not in the name
        if material == rules.COPPER and choices["temper"]:
            material = choices["temper"]
        pipe = dict(info, material=material)

        def work():
            return rules.calculate_pipe(
                pipe, choices["family"], levels, choices["thickness"],
                choices["settings"], floors.underside, choices["short_pieces"])

        try:
            result = work()
        except Exception as error:
            pipe["reason"] = u"{}: {}".format(REASON_UNREADABLE, error)
            pipe["start"] = pipe["end"] = None
            result = work()
        result.update({"id": info["id"], "system": info["system"],
                       "diameter_mm": info["diameter_mm"],
                       "material": (rules.MATERIAL_LABELS.get(material)
                                    or info["material_name"])})
        results.append(result)
    return results


# ---------------------------------------------------------------------------
# WHAT IS SHOWN, IN THE PREVIEW AND IN THE REPORT
# ---------------------------------------------------------------------------

def rounded(value):
    return None if value is None else int(round(value))


def size_text(result):
    if result["diameter_mm"] is None:
        return u""
    text = u"{:g} mm".format(round(result["diameter_mm"], 1))
    if result["pipe_inches"] is not None:
        text += u" ({:g} in.)".format(result["pipe_inches"])
    return text


def insulation_text(result):
    """Empty for a bare pipe."""
    value = result["insulation_mm"]
    return u"{:g}".format(round(value, 1)) if value else u""


def hanger_text(result):
    value = result["hanger_inches"]
    return u"" if value is None else u"{:g} in.".format(value)


def height_text(result):
    """The shortest and longest rod heights, or one value when equal."""
    low = rounded(result["shortest_mm"])
    high = rounded(result["longest_mm"])
    if low is None:
        return u""
    return u"{}".format(low) if low == high else u"{} - {}".format(low, high)


def method_text(result):
    parts = []
    if rules.METHOD_SLAB in result["methods"]:
        parts.append(u"slab")
    if rules.METHOD_LEVEL in result["methods"]:
        parts.append(u"level ({})".format(u", ".join(result["level_names"])))
    return u" + ".join(parts)


def note_text(result):
    """Why something is missing, then the reminders."""
    parts = [result["reason"]] if result["reason"] else []
    parts += [u"{} ({})".format(reason, count)
              for reason, count in sorted(result["reasons"].items())]
    return u"; ".join(parts + result["notes"])


def row_values(result):
    """The values of one pipe, in the order of COLUMNS."""
    done = result["status"] == rules.OK
    system = system_text(result["system_name"], result["system_type"],
                         result["system"])
    return [u"{}".format(result["id"]), system, result["material"],
            size_text(result), insulation_text(result), hanger_text(result),
            rules.rod_label(result["rod_mm"]),
            rounded(result["length_mm"]),
            rounded(result["max_spacing_mm"]),
            rounded(result["actual_spacing_mm"]),
            result["with_anchor"] if done else 0,
            result["without_anchor"] if done else 0, method_text(result),
            u", ".join(result["slab_sources"]),
            height_text(result),
            note_text(result)]


def totals_text(results):
    totals = rules.pipe_totals(results)
    return (u"Pipes: {pipes}   |   Supports with an anchor: {with_anchor}   |   "
            u"Supports without: {without_anchor}   |   Skipped pipes: "
            u"{skipped}".format(**totals))


def warnings_text(floors):
    lines = []
    if floors.unloaded:
        lines.append(u"Unloaded links, their slabs were NOT read: {}".format(
            u", ".join(floors.unloaded)))
    if floors.unreadable:
        lines.append(u"Floors that could not be read: {}".format(
            len(floors.unreadable)))
    return u"\n".join(lines)


class PreviewWindow(forms.WPFWindow):
    """The grid of the preview. 'wants_report' and 'wants_place' say which
    button was used. 'symbol' is the family type that would be placed."""

    def __init__(self, results, floors, ignored, choices, symbol, read_only):
        forms.WPFWindow.__init__(self, script.get_bundle_file("ui.xaml"))
        self.wants_report = False
        self.wants_place = False
        self.results = results
        self.choices = choices
        self.symbol = symbol
        show(self.settings_view, False)
        show(self.preview_view)
        self.Width = min(1400, SystemParameters.WorkArea.Width)
        self.Height = min(720, SystemParameters.WorkArea.Height)
        self.MinWidth = 900
        self.MinHeight = 400

        self.totals_text.Text = totals_text(results)
        if ignored:
            self.totals_text.Text += u"   |   Ignored elements: {}".format(ignored)
        self.warning_text.Text = warnings_text(floors)
        show(self.warning_text, bool(self.warning_text.Text))
        self.fill_grid(results)
        # Nothing to place, or nothing may be written: the button stays grey
        self.place_button.IsEnabled = bool(
            rules.placing_plan(results)["supports"]
            and symbol is not None and not read_only)
        self.place_button.Click += self.place_clicked
        self.report_button.Click += self.report_clicked
        self.close_button.Click += self.close_clicked
        # Esc closes the window, like Close
        self.close_button.IsCancel = True

    def fill_grid(self, results):
        table = DataTable()
        for name, header, kind, width in COLUMNS:
            table.Columns.Add(name, clr.GetClrType(kind))
            column = DataGridTextColumn()
            column.Header = header
            column.Binding = Binding(u"[{}]".format(name))
            column.Width = (DataGridLength(width) if width else DataGridLength(
                1, System.Windows.Controls.DataGridLengthUnitType.Star))
            if not width:
                column.MinWidth = 220
            # Long texts go on several lines instead of being cut
            style = System.Windows.Style(clr.GetClrType(TextBlock))
            style.Setters.Add(System.Windows.Setter(
                TextBlock.TextWrappingProperty, TextWrapping.Wrap))
            column.ElementStyle = style
            self.grid.Columns.Add(column)
        for result in results:
            row = table.NewRow()
            for (name, header, kind, width), value in zip(COLUMNS,
                                                          row_values(result)):
                # A missing number stays an empty cell
                if value is not None:
                    row[name] = value
            table.Rows.Add(row)
        self.table = table
        self.grid.ItemsSource = table.DefaultView

    def place_clicked(self, sender, args):
        """Ask first. No leaves the preview open and writes nothing."""
        plan = rules.placing_plan(self.results)
        details = [
            u"Family: {}".format(self.choices["family"]),
            u"Type: {}".format(placing.type_name(self.symbol)),
            u"Supports left out (no anchor): {}".format(plan["left_out"]),
            u"Pipes skipped: {}".format(plan["skipped"]),
        ]
        if self.choices["thickness"]:
            details.append(u"The slab thickness {} mm is saved in the "
                           u"model.".format(self.choices["thickness"]))
        details.append(u"One Ctrl+Z undoes everything.")
        if forms.alert(
                u"Place {} support(s) on {} pipe(s)?".format(
                    plan["supports"], plan["pipes"]),
                sub_msg=u"\n".join(details), title=TITLE, ok=False, yes=True,
                no=True):
            self.wants_place = True
            self.Close()

    def report_clicked(self, sender, args):
        self.wants_report = True
        self.Close()

    def close_clicked(self, sender, args):
        self.Close()


# ---------------------------------------------------------------------------
# REPORT
# ---------------------------------------------------------------------------

def show_placing(output, outcome):
    """What was really written."""
    if not outcome["ok"]:
        output.print_md(u"## Placing failed")
        output.print_md(u"**{}**".format(safe(outcome["message"])))
        for error in sorted(set(outcome["errors"])):
            output.print_md(u"- Revit error: {}".format(safe(error)))
    else:
        placed = outcome["placed"]
        output.print_md(u"## Supports placed: {}".format(len(placed)))
        output.print_md(u"**{}**".format(MODIFIED))
        output.print_html(link_list([p["id"] for p in placed]))

        # One line for each pipe: how many, the worst rod, Mark and Comments
        pipes, order = {}, []
        for support in placed:
            if support["pipe_id"] not in pipes:
                pipes[support["pipe_id"]] = []
                order.append(support["pipe_id"])
            pipes[support["pipe_id"]].append(support)
        rows = []
        for pipe_id in order[:MAX_ROWS]:
            found = pipes[pipe_id]
            errors = [abs(s["rod_error_mm"]) for s in found
                      if s["rod_error_mm"] is not None]
            comments = sorted(set(s["comments"] for s in found
                                  if s["comments"]))
            rows.append([output.linkify(pipe_id), len(found),
                         u"{:.1f}".format(max(errors)) if errors
                         else u"not measured",
                         safe(rules.mark_range([s["mark"] for s in found])),
                         safe(u", ".join(comments))])
        output.print_table(rows, title=u"Supports by pipe", columns=[
            u"Pipe", u"Supports", u"Largest rod error (mm)", u"Mark",
            u"Comments"])
        if len(order) > MAX_ROWS:
            output.print_md(u"**{} more pipe(s) are not listed**.".format(
                len(order) - MAX_ROWS))

        off = [p["id"] for p in placed if rules.rod_is_off(p["rod_error_mm"])]
        # Those inside the slab or not measured were removed: see "refused"
        output.print_md(u"**Rods too short by more than {:g} mm (kept):** "
                        u"{}".format(rules.ROD_TOLERANCE_MM, len(off)))
        if off:
            output.print_html(link_list(off))
        if outcome["thickness_saved"]:
            output.print_md(u"**Slab thickness saved in the model:** {} "
                            u"mm".format(outcome["thickness_saved"]))
        show_problems(output, u"Supports refused (the link is the pipe)",
                      outcome["refused"])
        show_problems(output, u"Rod diameter not set",
                      outcome["diameter_failed"])
        show_problems(output, u"Workset not set", outcome["workset_failed"])
        show_problems(output, u"Phase not set", outcome["phase_failed"])
        show_problems(output, u"Mark or Comments not written",
                      outcome["text_failed"])
        if outcome["no_system"]:
            output.print_md(u"## Pipes without a system, Mark and Comments left "
                            u"empty: {}".format(len(outcome["no_system"])))
            output.print_html(link_list(outcome["no_system"]))
    if outcome["warnings"]:
        output.print_md(u"## Revit warnings: {}".format(
            sum(count for text, count in outcome["warnings"])))
        for text, count in outcome["warnings"]:
            output.print_md(u"- {} ({})".format(safe(text), count))


def show_report(doc, results, floors, choices, rejected, ignored,
                outcome=None):
    output = script.get_output()
    output.set_title(TITLE)
    output.print_md(u"# Report - Supports")
    if outcome is None:
        output.print_md(u"**Preview only. {}**".format(NOT_CHANGED))
    else:
        show_placing(output, outcome)
        output.print_md(u"---")
        output.print_md(u"## The preview that was used")
    output.print_md(u"**Model:** {}".format(safe(doc.Title)))
    output.print_md(u"**Family:** {}".format(safe(choices["family"])))
    output.print_md(u"**Slab thickness:** {}".format(
        u"{} mm".format(choices["thickness"]) if choices["thickness"]
        else u"not given"))
    output.print_md(u"**Maximum height from the pipe axis to the anchor:** "
                    u"{} mm".format(choices["settings"].maximum_height_mm))
    output.print_md(u"**{}**".format(totals_text(results).replace(u"|", u"-")))
    used = [u"{}: {}".format(safe(name), count)
            for name, count in rules.slab_use(results)]
    output.print_md(u"**Anchored supports on real slabs, by file:** {}".format(
        u"; ".join(used) or u"none"))
    output.print_md(u"**Ignored elements of the selection:** {}".format(ignored))

    rows = []
    for result in results[:MAX_ROWS]:
        values = [u"" if v is None else safe(v) for v in row_values(result)]
        values[0] = output.linkify(result["id"])
        rows.append(values)
    output.print_table(rows, title=u"Pipes",
                       columns=[header for n, header, k, w in COLUMNS])
    if len(results) > MAX_ROWS:
        output.print_md(u"**{} more pipe(s) are not listed** (first {} "
                        u"shown).".format(len(results) - MAX_ROWS, MAX_ROWS))

    # Every reason, with the pipes concerned
    reasons = {}
    for result in results:
        found = [result["reason"]] if result["reason"] else list(result["reasons"])
        for reason in found + result["notes"]:
            reasons.setdefault(reason, []).append(result["id"])
    output.print_md(u"## Reasons and notes")
    for reason, ids in sorted(reasons.items()):
        output.print_md(u"**{}:** {} pipe(s)".format(safe(reason), len(ids)))
        output.print_html(link_list(ids))
    if not reasons:
        output.print_md(u"Nothing to report.")

    if floors.unloaded:
        output.print_md(u"## Unloaded links: their slabs were NOT read")
        for name in floors.unloaded:
            output.print_md(u"- {}".format(safe(name)))
    if floors.unreadable:
        output.print_md(u"**Floors that could not be read:** {}".format(
            len(floors.unreadable)))
    if rejected:
        output.print_md(u"## Families that cannot be used")
        for name, why in rejected:
            output.print_md(u"- {}: {}".format(safe(name), why))

    output.print_md(u"---")
    for reminder in REMINDERS:
        output.print_md(u"- " + reminder)
    written = outcome is not None and outcome["ok"]
    if outcome is None or written or u"nothing was written" in outcome["message"]:
        output.print_md(u"- " + (MODIFIED if written else NOT_CHANGED))


# ---------------------------------------------------------------------------
# MAIN STEPS
# ---------------------------------------------------------------------------

def main():
    doc = revit.doc
    check_document(doc, TITLE)
    # 1. The pipes
    selection = select_pipes(doc, revit.uidoc)
    if selection is None:
        return                          # Esc: nothing to say
    pipes, ignored = selection
    if not pipes:
        forms.alert(u"No pipe selected.", title=TITLE, exitscript=True)

    # 2. The families that can be used
    families, rejected = rules.sort_families(read_families(doc))
    if not families:
        details = [u"- {}: {}".format(name, why) for name, why in rejected]
        forms.alert(
            u"No usable support family is loaded in this model.",
            sub_msg=u"\n".join([u"Load one of these families:"]
                               + [u"- " + n for n, sizes in rules.FAMILIES]
                               + details),
            title=TITLE, exitscript=True)

    # 3. The settings
    infos = [read_pipe(doc, pipe) for pipe in pipes]
    # Pipes that already have supports are not processed again
    try:
        mark_placed(infos, placing.placed_supports(doc))
    except Exception as error:
        forms.alert(u"The supports already placed could not be read, so nothing "
                    u"was done.", sub_msg=u"{}".format(error), title=TITLE,
                    exitscript=True)
    saved, problem = read_saved_thickness(doc)
    window = SettingsWindow(infos, ignored, families, rejected, saved, problem)
    window.ShowDialog()
    choices = window.choices
    if choices is None:
        return                          # cancelled: nothing to do

    # 4. The preview
    floors = Floors(doc)
    results = calculate(infos, choices, read_levels(doc), floors)
    symbol = placing.family_symbol(doc, choices["family"])
    preview = PreviewWindow(results, floors, ignored, choices, symbol,
                            doc.IsReadOnly)
    preview.ShowDialog()

    # 5. Placing, only after the confirmation, then the report
    outcome = None
    if preview.wants_place:
        outcome = placing.run_placing(
            doc, results, symbol, choices["thickness"], choices["settings"],
            choices["short_pieces"])
        if not outcome["ok"]:
            forms.alert(u"The supports were not placed.",
                        sub_msg=outcome["message"], title=TITLE)
    if preview.wants_place or preview.wants_report:
        show_report(doc, results, floors, choices, rejected, ignored, outcome)


main()
