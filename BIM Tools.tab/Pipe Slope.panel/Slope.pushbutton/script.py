# -*- coding: utf-8 -*-
"""Checks the slope of the sanitary and storm drainage pipes and reports the
pipes that are too flat. After confirmation, it colours them in one 3D view.
No pipe is ever modified."""
# Makes 1 / 2 give 0.5 on IronPython 2.7, as it does on Python 3
from __future__ import division

import clr
# The button starts in a fresh engine where the Windows display library is not
# loaded yet: without this line, "System.Windows" cannot be imported
clr.AddReference("PresentationCore")
from System.Windows import Visibility

from pyrevit import DB, forms, revit, script

import slope_rules as rules

TITLE = u"BIM Tools - Pipe Slope"
MM_PER_FOOT = 304.8            # Revit stores every length in feet
MAX_ROWS = 200                 # longest table shown in the report
MAX_LINKS = 50                 # most links listed for one skip reason
VIEW_NAME = u"BIM Tools - Slope Check"      # the only thing ever written
# Things Revit counts as model elements but that are never greyed: helpers, and
# the logical systems, which have no geometry of their own
IGNORED_CATEGORIES = ["OST_Cameras", "OST_SectionBox", "OST_ProjectBasePoint",
                      "OST_SharedBasePoint", "OST_PipingSystem",
                      "OST_DuctSystem"]

REASON_NO_LINE = u"No usable straight centre line"
REASON_UNREADABLE = u"Revit could not read this pipe"

# Window boxes: name in ui.xaml, setting it fills, default value, unit
FIELDS = [
    ("size", "size_limit_mm", rules.SIZE_LIMIT_MM, u"mm"),
    ("small", "small_minimum_percent", rules.SMALL_MINIMUM_PERCENT, u"%"),
    ("large", "large_minimum_percent", rules.LARGE_MINIMUM_PERCENT, u"%"),
    ("tolerance", "tolerance_percent", rules.TOLERANCE_PERCENT, u"%"),
    ("short", "short_limit_mm", rules.SHORT_LIMIT_MM, u"mm"),
]
output = script.get_output()


# ---------------------------------------------------------------------------
# READING THE MODEL (no changes)
# ---------------------------------------------------------------------------

def check_document(doc):
    """Stop the tool with a clear message if there is no project model."""
    message = None
    if doc is None:
        message = u"Please open a Revit project model first."
    elif doc.IsFamilyDocument:
        message = (u"This is a family. Please open a Revit project model, "
                   u"then run the tool again.")
    if message:
        forms.alert(message, title=TITLE, exitscript=True)


def read_system_type(doc, pipe):
    """(name, Revit classification) of the pipe's system, or None."""
    parameter = pipe.get_Parameter(
        DB.BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM)
    if parameter is None:
        return None
    type_id = parameter.AsElementId()
    if type_id is None or type_id == DB.ElementId.InvalidElementId:
        return None
    system_type = doc.GetElement(type_id)
    if system_type is None:
        return None
    name_parameter = system_type.get_Parameter(
        DB.BuiltInParameter.SYMBOL_NAME_PARAM)
    name = ((name_parameter.AsString() if name_parameter else None)
            or system_type.Name)
    return name, system_type.SystemClassification.ToString()


def read_pipes(doc):
    """Sort every pipe of the model by system type.

    Returns a dictionary:
    drainage: list of (system name, pipe) to check
    systems: {(name, classification): [decision, reason, number of pipes]}
    no_system: number of pipes without a system
    unreadable: list of (pipe id, reason) for pipes whose system cannot be read
    """
    found = {"drainage": [], "systems": {}, "no_system": 0, "unreadable": []}
    collector = (DB.FilteredElementCollector(doc)
                 .OfCategory(DB.BuiltInCategory.OST_PipeCurves)
                 .WhereElementIsNotElementType())
    for pipe in collector:
        # One faulty pipe must not stop the check
        try:
            system = read_system_type(doc, pipe)
            if system is None:
                found["no_system"] += 1
                continue
            name, classification = system
            if system not in found["systems"]:
                decision, reason = rules.system_decision(name, classification)
                found["systems"][system] = [decision, reason, 0]
            entry = found["systems"][system]
            entry[2] += 1
            if entry[0] == rules.CHECKED:
                found["drainage"].append((name, pipe))
        except Exception as error:
            found["unreadable"].append(
                (pipe.Id, u"{}: {}".format(REASON_UNREADABLE, error)))
    return found


def skipped(reason):
    """Result of a pipe that could not be checked."""
    return {"status": rules.SKIPPED, "reason": reason}


def check_one(name, pipe, settings):
    """Result of one drainage pipe, ready for the report."""
    # 1. The two ends of the pipe, from its straight centre line
    curve = getattr(pipe.Location, "Curve", None)
    if curve is None or not isinstance(curve, DB.Line) or not curve.IsBound:
        result = skipped(REASON_NO_LINE)
    else:
        first, last = curve.GetEndPoint(0), curve.GetEndPoint(1)
        # 2. The diameter, when the pipe has one
        parameter = pipe.get_Parameter(
            DB.BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
        diameter = None
        if parameter is not None and parameter.HasValue:
            diameter = parameter.AsDouble() * MM_PER_FOOT
        # 3. The verdict. The slope is a ratio, so feet can be used as they are
        result = rules.check_pipe(
            (first.X, first.Y, first.Z), (last.X, last.Y, last.Z),
            diameter, settings)
        result["diameter_mm"] = diameter
        result["length_mm"] = curve.Length * MM_PER_FOOT
    result["system"] = name
    result["id"] = pipe.Id
    return result


def check_pipes(found, settings):
    """One result for every drainage pipe, plus the unreadable ones."""
    results = []
    for name, pipe in found["drainage"]:
        try:
            results.append(check_one(name, pipe, settings))
        except Exception as error:
            result = skipped(u"{}: {}".format(REASON_UNREADABLE, error))
            result.update({"system": name, "id": pipe.Id})
            results.append(result)
    for pipe_id, reason in found["unreadable"]:
        result = skipped(reason)
        result["id"] = pipe_id
        results.append(result)
    return results


# ---------------------------------------------------------------------------
# SETTINGS WINDOW
# ---------------------------------------------------------------------------

class SettingsWindow(forms.WPFWindow):
    """Editable settings. 'settings' stays None if the user cancels."""

    def __init__(self):
        forms.WPFWindow.__init__(self, script.get_bundle_file("ui.xaml"))
        self.settings = None
        # Show the default in each box and next to it
        for field, attribute, default, unit in FIELDS:
            text = u"{:g}".format(default)
            getattr(self, field + "_box").Text = text
            getattr(self, field + "_default").Text = u"default {} {}".format(
                text, unit)
        self.check_button.Click += self.check_clicked

    def check_clicked(self, sender, args):
        """Keep the window open until every value is valid."""
        typed = dict((attribute, getattr(self, field + "_box").Text)
                     for field, attribute, default, unit in FIELDS)
        settings = rules.SlopeSettings(**typed)
        messages = rules.validate_settings(settings)
        if messages:
            self.errors.Text = u"\n".join(messages)
            self.errors.Visibility = Visibility.Visible
            return
        self.settings = settings
        self.Close()


# ---------------------------------------------------------------------------
# REPORT
# ---------------------------------------------------------------------------

def safe(text):
    """A name that cannot break a table or be read as a web tag."""
    return u"{}".format(text).replace(u"|", u"/").replace(u"<", u"&lt;")


def system_rows(found, decision):
    """Table rows of the system types with this decision, by name."""
    rows = []
    for (name, classification), entry in sorted(found["systems"].items()):
        if entry[0] == decision:
            rows.append([safe(name), classification, entry[2], entry[1]])
    return rows


def show_systems(found):
    """Which system types were checked and which were not."""
    output.print_md(u"## System types")
    checked = system_rows(found, rules.CHECKED)
    output.print_table([row[:3] for row in checked],
                       title=u"Checked (drainage)",
                       columns=[u"System type", u"Revit classification",
                                u"Pipes"])
    left_out = system_rows(found, rules.LEFT_OUT)
    if left_out:
        output.print_table(left_out,
                           title=u"Drainage-like, NOT checked",
                           columns=[u"System type", u"Revit classification",
                                    u"Pipes", u"Why"])
    else:
        output.print_md(u"No drainage-like system type was left out.")
    others = system_rows(found, rules.NOT_DRAINAGE)
    if others:
        output.print_table([row[:3] for row in others],
                           title=u"Other services, not checked",
                           columns=[u"System type", u"Revit classification",
                                    u"Pipes"])
    output.print_md(u"**Pipes without a system, not checked:** {}".format(
        found["no_system"]))


def show_totals(results, long_pipes, short_pipes, numbers):
    """The counts, then what "too flat" means in one line."""
    counts = rules.totals(results)
    output.print_md(u"## Totals")
    output.print_table(
        [[u"Compliant", counts[rules.COMPLIANT]],
         [u"Too flat", counts[rules.TOO_FLAT]],
         [u"of which long", len(long_pipes)],
         [u"of which short", len(short_pipes)],
         [u"Skipped", counts[rules.SKIPPED]],
         [u"All drainage pipes", len(results)]],
        columns=[u"Result", u"Pipes"])
    output.print_md(
        u"**Minimum slope:** {:g} % up to and including {:g} mm, {:g} % above. "
        u"**Tolerance:** {:g} %.".format(
            numbers["small_minimum_percent"], numbers["size_limit_mm"],
            numbers["large_minimum_percent"], numbers["tolerance_percent"]))


def link_list(element_ids):
    """Clickable links to the elements, limited to stay readable."""
    text = u" ".join(output.linkify(i) for i in element_ids[:MAX_LINKS])
    if len(element_ids) > MAX_LINKS:
        text += u" ... {} more not listed".format(len(element_ids) - MAX_LINKS)
    return text


def show_skipped(results):
    """The skipped pipes, grouped by reason, with links to find them."""
    output.print_md(u"## Skipped pipes: {}".format(
        rules.totals(results)[rules.SKIPPED]))
    reasons = {}
    for result in results:
        if result["status"] == rules.SKIPPED:
            reasons.setdefault(result["reason"], []).append(result["id"])
    for reason, ids in sorted(reasons.items()):
        output.print_md(u"**Skipped - {}:** {}".format(safe(reason), len(ids)))
        output.print_html(link_list(ids))
    if not reasons:
        output.print_md(u"No pipe was skipped.")


def show_table(heading, pipes):
    """One table of too-flat pipes, cut after MAX_ROWS rows."""
    output.print_md(u"## {}: {}".format(heading, len(pipes)))
    if not pipes:
        output.print_md(u"No pipe in this table.")
        return
    rows = [[safe(p["system"]),
             u"{:g}".format(round(p["diameter_mm"], 1)),
             u"{:.0f}".format(p["length_mm"]),
             rules.format_slope(p["slope"]),
             rules.format_slope(p["required"]),
             output.linkify(p["id"])]
            for p in pipes[:MAX_ROWS]]
    output.print_table(rows, columns=[
        u"System", u"Diameter (mm)", u"Length (mm)", u"Measured slope (%)",
        u"Required slope (%)", u"Pipe"])
    if len(pipes) > MAX_ROWS:
        output.print_md(u"**{} more pipe(s) are not listed** (first {} "
                        u"shown).".format(len(pipes) - MAX_ROWS, MAX_ROWS))


def show_settings(numbers):
    """Every setting of this check."""
    output.print_table(
        [[u"Size limit (up to and including)",
          u"{:g} mm".format(numbers["size_limit_mm"])],
         [u"Minimum slope up to the size limit",
          u"{:g} %".format(numbers["small_minimum_percent"])],
         [u"Minimum slope above the size limit",
          u"{:g} %".format(numbers["large_minimum_percent"])],
         [u"Tolerance", u"{:g} %".format(numbers["tolerance_percent"])],
         [u"Short-pipe limit (display choice)",
          u"{:g} mm".format(numbers["short_limit_mm"])]],
        title=u"Settings used", columns=[u"Setting", u"Value"])


def show_report(doc, found, settings, results):
    """The results first, then the details of how they were obtained."""
    numbers = rules.checked_numbers(settings)
    long_pipes, short_pipes = rules.split_too_flat(results, settings)
    limit = u"{:g}".format(numbers["short_limit_mm"])

    output.set_title(TITLE)
    output.print_md(u"# Report - Pipe Slope")
    output.print_md(u"**Model:** {}".format(safe(doc.Title)))
    show_totals(results, long_pipes, short_pipes, numbers)
    show_table(u"Too flat, {} mm or longer".format(limit), long_pipes)
    show_table(u"Too flat, shorter than {} mm".format(limit), short_pipes)
    show_skipped(results)
    show_systems(found)
    show_settings(numbers)

    output.print_md(u"---")
    output.print_md(u"- The direction of flow is **not checked**.")
    output.print_md(u"- This is a checking aid, **not proof of code "
                    u"compliance**. The 1% minimum and the Quebec requirements "
                    u"are to be confirmed.")
    # True whatever happens next: no view, new view, refresh or failure
    output.print_md(u"- No pipe is modified. The only thing this tool can write "
                    u"is the 3D view \"{}\", and only if you answer "
                    u"Yes.".format(VIEW_NAME))


# ---------------------------------------------------------------------------
# THE COLOURED 3D VIEW (the only part that writes, after confirmation)
# ---------------------------------------------------------------------------

class ViewProblem(Exception):
    """A reason, in plain words, why the view cannot be written."""


class RollBackOnError(DB.IFailuresPreprocessor):
    """Answers Revit's error messages in place of the user.

    On any error the whole transaction is cancelled. No dialog is shown, so
    Revit never gets the chance to delete or disconnect elements.
    """

    def PreprocessFailures(self, accessor):
        # The two levels that are more severe than a simple warning
        serious = (DB.FailureSeverity.Error,
                   DB.FailureSeverity.DocumentCorruption)
        for message in accessor.GetFailureMessages():
            if message.GetSeverity() in serious:
                return DB.FailureProcessingResult.ProceedWithRollBack
        return DB.FailureProcessingResult.Continue


def find_view(doc):
    """The 3D view to refresh, or None if it has to be created.

    Stops with a ViewProblem when the view must not be created or touched.
    """
    named = [view for view in
             DB.FilteredElementCollector(doc).OfClass(DB.View)
             if view.Name == VIEW_NAME]
    usable = [view for view in named
              if isinstance(view, DB.View3D) and not view.IsTemplate]
    if not usable:
        if not named:
            return None
        if any(view.IsTemplate for view in named):
            kind = u"a view template"
        else:
            kind = u"a view that is not a 3D view"
        raise ViewProblem(
            u"The name \"{}\" already belongs to {}. Rename it, then run the "
            u"tool again.".format(VIEW_NAME, kind))
    view = usable[0]
    # In a shared model, a view borrowed by a colleague is never touched
    if doc.IsWorkshared:
        status = DB.WorksharingUtils.GetCheckoutStatus(doc, view.Id)
        if status == DB.CheckoutStatus.OwnedByOtherUser:
            raise ViewProblem(
                u"The view \"{}\" is borrowed by another user. Ask them to "
                u"synchronize and release it, then run the tool "
                u"again.".format(VIEW_NAME))
    return view


def create_view(doc):
    """A new 3D view in which the colours can be seen."""
    types_3d = [kind for kind in
                DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType)
                if kind.ViewFamily == DB.ViewFamily.ThreeDimensional]
    if not types_3d:
        raise ViewProblem(u"This model has no 3D view type.")
    view = DB.View3D.CreateIsometric(doc, types_3d[0].Id)
    # A default view template could block the display settings
    view.ViewTemplateId = DB.ElementId.InvalidElementId
    view.Name = VIEW_NAME
    view.DetailLevel = DB.ViewDetailLevel.Fine
    view.DisplayStyle = DB.DisplayStyle.ShadingWithEdges
    return view


def solid_fill_id(doc):
    """Id of the solid fill pattern, or None. Its name is translated."""
    for element in (DB.FilteredElementCollector(doc)
                    .OfClass(DB.FillPatternElement)):
        if element.GetFillPattern().IsSolidFill:
            return element.Id
    return None


def colour_settings(line, surface, fill_id):
    """The graphic overrides for a line colour and a surface colour."""
    overrides = DB.OverrideGraphicSettings()
    overrides.SetProjectionLineColor(DB.Color(*line))
    if fill_id is not None:
        overrides.SetSurfaceForegroundPatternId(fill_id)
        overrides.SetSurfaceForegroundPatternColor(DB.Color(*surface))
    return overrides


def grey_targets(doc, view, result_ids):
    """(elements to grey, number of elements that cannot be read).

    These are the model elements shown in the view, except the results. Each
    one comes as (id, counted): centre lines are greyed but not counted.
    """
    ignored = [getattr(DB.BuiltInCategory, name)
               for name in IGNORED_CATEGORIES]
    targets, unreadable = [], 0
    for element in (DB.FilteredElementCollector(doc, view.Id)
                    .WhereElementIsNotElementType()):
        try:
            # A result is never greyed: it only gets its own colour
            if element.Id in result_ids:
                continue
            category = element.Category
            # No annotations, no internal elements, no helpers, no systems
            if (category is None
                    or category.CategoryType != DB.CategoryType.Model
                    or category.BuiltInCategory in ignored):
                continue
            # A centre line is in a sub-category of its pipe, fitting or duct.
            # It is greyed in case the user shows it, but it is not an element
            # of its own for the reader
            targets.append((element.Id, category.Parent is None))
        except Exception:
            unreadable += 1
    return targets, unreadable


def paint(doc, view, wanted, fill_id, refresh):
    """Grey the view, then colour the pipes of 'wanted' [(pipe id, colour)].

    Returns (refused, greyed, not_greyed): {pipe id: reason} for the pipes
    Revit refused, the ids that were greyed, and how many could not be. Centre
    lines are left out of both of the last two.
    """
    refused = {}
    # On refresh, first remove the colours of every pipe from earlier checks
    if refresh:
        pipes = (DB.FilteredElementCollector(doc)
                 .OfCategory(DB.BuiltInCategory.OST_PipeCurves)
                 .WhereElementIsNotElementType())
        for pipe in pipes:
            try:
                view.SetElementOverrides(pipe.Id, DB.OverrideGraphicSettings())
            except Exception as error:
                refused[pipe.Id] = (u"Earlier colour not cleared: "
                                    u"{}".format(error))
    # Everything that is not a result becomes light grey. The list of results
    # is made first, so no element gets grey and then a colour by accident
    result_ids = set(pipe_id for pipe_id, group in wanted)
    targets, not_greyed = grey_targets(doc, view, result_ids)
    grey = colour_settings(rules.GREY_LINE, rules.GREY_SURFACE, fill_id)
    greyed = []
    for element_id, counted in targets:
        try:
            view.SetElementOverrides(element_id, grey)
            if counted:
                greyed.append(element_id)
        except Exception:
            if counted:             # it must not stop the others
                not_greyed += 1
    # The results, in green, red or orange
    for pipe_id, group in wanted:
        try:
            colour = rules.COLOURS[group]
            view.SetElementOverrides(
                pipe_id, colour_settings(colour, colour, fill_id))
        except Exception as error:
            refused[pipe_id] = u"Colour refused: {}".format(error)
    return refused, greyed, not_greyed


def write_view(doc, wanted):
    """Create or refresh the view in one transaction.

    Returns a dictionary with the view, whether it was refreshed, the solid
    fill used, the refused pipes and the greyed elements. Raises ViewProblem
    with a true message about what was, or was not, written.
    """
    view = find_view(doc)
    refresh = view is not None
    fill_id = solid_fill_id(doc)
    transaction = DB.Transaction(doc, u"BIM Tools - Slope check view")
    error_text = u""                    # the details of an unexpected error
    try:
        transaction.Start()
        options = transaction.GetFailureHandlingOptions()
        options.SetFailuresPreprocessor(RollBackOnError())
        options.SetClearAfterRollback(True)     # forget the errors afterwards
        transaction.SetFailureHandlingOptions(options)
        if view is None:
            view = create_view(doc)
            # Revit must update a new view before it can list what it shows
            doc.Regenerate()
        refused, greyed, not_greyed = paint(doc, view, wanted, fill_id,
                                            refresh)
        if transaction.Commit() == DB.TransactionStatus.Committed:
            return {"view": view, "refresh": refresh, "fill_id": fill_id,
                    "refused": refused, "greyed": greyed,
                    "not_greyed": not_greyed}
    except Exception as error:
        error_text = u"{}".format(error)
        if transaction.HasStarted() and not transaction.HasEnded():
            transaction.RollBack()
    # Only promise that nothing was written when Revit confirms it
    if transaction.GetStatus() in (DB.TransactionStatus.RolledBack,
                                   DB.TransactionStatus.Uninitialized):
        outcome = u"The operation was cancelled: nothing was written."
        error_text = error_text or u"Revit refused the change."
    else:
        outcome = (u"Revit did not confirm the result. Check the view, or use "
                   u"Undo.")
    raise ViewProblem(u"{} {}".format(outcome, error_text).strip())


def same_colour(colour, expected):
    return (colour.IsValid and
            (int(colour.Red), int(colour.Green), int(colour.Blue)) == expected)


def has_colour(view, element_id, line, surface, fill_id):
    """Read the overrides back: does the element really have these colours?"""
    overrides = view.GetElementOverrides(element_id)
    if not same_colour(overrides.ProjectionLineColor, line):
        return False
    if fill_id is None:
        return True
    return (overrides.SurfaceForegroundPatternId == fill_id and
            same_colour(overrides.SurfaceForegroundPatternColor, surface))


def show_no_view(reason):
    """Say in the report why there is no new or refreshed view."""
    output.print_md(u"## 3D view")
    output.print_md(safe(reason))


def show_view(doc, written, wanted, settings):
    """What was really written, read back from the view."""
    view = written["view"]
    counts = {rules.GREEN: 0, rules.RED: 0, rules.ORANGE: 0}
    failures = dict(written["refused"])
    # The change is saved: reading it back must never stop with an error
    for pipe_id, group in wanted:
        if pipe_id in failures:
            continue
        try:
            colour = rules.COLOURS[group]
            if has_colour(view, pipe_id, colour, colour, written["fill_id"]):
                counts[group] += 1
            else:
                failures[pipe_id] = u"Colour not found after writing"
        except Exception as error:
            failures[pipe_id] = u"Colour could not be checked: {}".format(error)
    # The grey elements are read back too, and counted apart from the pipes
    grey_count, not_greyed = 0, written["not_greyed"]
    for element_id in written["greyed"]:
        try:
            if has_colour(view, element_id, rules.GREY_LINE,
                          rules.GREY_SURFACE, written["fill_id"]):
                grey_count += 1
            else:
                not_greyed += 1
        except Exception:
            not_greyed += 1

    output.print_md(u"## 3D view")
    output.print_md(u"The view **{}** was **{}**.".format(
        VIEW_NAME, u"refreshed" if written["refresh"] else u"created"))
    output.print_html(output.linkify(view.Id, title=VIEW_NAME))
    limit = u"{:g}".format(rules.checked_numbers(settings)["short_limit_mm"])
    output.print_table(
        [[u"Green", u"Compliant", counts[rules.GREEN]],
         [u"Red", u"Too flat, {} mm or longer".format(limit),
          counts[rules.RED]],
         [u"Orange", u"Too flat, shorter than {} mm".format(limit),
          counts[rules.ORANGE]],
         [u"Light grey", u"Not a result: other systems, fittings, vertical "
                         u"pipes, equipment", grey_count]],
        title=u"Colours", columns=[u"Colour", u"Meaning", u"Elements"])
    output.print_md(u"Skipped and unchecked pipes are grey, like the other "
                    u"model elements shown in the view.")
    if not_greyed:
        output.print_md(u"**Elements that could not be greyed:** {}. They may "
                        u"still look coloured.".format(not_greyed))
    if written["fill_id"] is None:
        output.print_md(u"This model has no solid fill pattern: only the lines "
                        u"are coloured.")

    # Every pipe that could not be coloured or cleared, grouped by reason
    reasons = {}
    for pipe_id, reason in failures.items():
        reasons.setdefault(reason, []).append(pipe_id)
    for reason, pipe_ids in sorted(reasons.items()):
        output.print_md(u"**Failure - {}:** {}".format(safe(reason),
                                                       len(pipe_ids)))
        output.print_html(link_list(pipe_ids))
    output.print_md(u"**Written to the model:** this 3D view only. No pipe was "
                    u"modified.")


def offer_view(doc, results, settings):
    """Ask, then create or refresh the coloured view."""
    if doc.IsReadOnly:
        show_no_view(u"This model is read-only, so no 3D view was created or "
                     u"refreshed. Nothing was written.")
        return
    if not forms.alert(
            u"Create the 3D view \"{}\", or refresh it if it "
            u"exists?".format(VIEW_NAME),
            sub_msg=u"In that view only: compliant pipes green, too-flat red, "
                    u"short too-flat orange, everything else light grey. A "
                    u"refresh replaces all earlier element colours in that "
                    u"view.\n\nNo pipe is modified.",
            title=TITLE, ok=False, yes=True, no=True):
        return                          # the report stays, nothing is written

    wanted = []
    for result in results:
        group = rules.colour_group(result, settings)
        if group is not None:
            wanted.append((result["id"], group))
    try:
        written = write_view(doc, wanted)
    except Exception as error:
        # A ViewProblem is already a full sentence. Anything else happened
        # before the transaction started, so nothing can have been written
        if isinstance(error, ViewProblem):
            message = u"{}".format(error)
        else:
            message = u"Nothing was written. {}".format(error)
        show_no_view(message)
        forms.alert(u"The 3D view was not written.", sub_msg=message,
                    title=TITLE)
        return
    show_view(doc, written, wanted, settings)


# ---------------------------------------------------------------------------
# MAIN STEPS
# ---------------------------------------------------------------------------

def main():
    doc = revit.doc
    check_document(doc)
    found = read_pipes(doc)
    # Nothing to check: say so, and say what was set aside
    if not found["drainage"]:
        details = [u"- {}, pipes: {}. {}".format(row[0], row[2], row[3])
                   for row in system_rows(found, rules.LEFT_OUT)]
        details.append(u"Pipes without a system: {}".format(found["no_system"]))
        if found["unreadable"]:
            details.append(u"Pipes Revit could not read: {}".format(
                len(found["unreadable"])))
        forms.alert(u"No sanitary or storm drainage pipe in this model.",
                    sub_msg=u"\n".join(details), title=TITLE, exitscript=True)

    # 1. The settings
    window = SettingsWindow()
    window.ShowDialog()
    if window.settings is None:
        return                          # cancelled: nothing to do
    # 2. The check and the report
    results = check_pipes(found, window.settings)
    show_report(doc, found, window.settings, results)
    # 3. The coloured view, only if the user says Yes
    offer_view(doc, results, window.settings)


main()
