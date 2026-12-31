# -*- coding: utf-8 -*-
"""Makes the supports of this tool follow their pipes and slabs, after a preview
of what is moved, added, removed and left alone. Nothing is changed before
confirmation."""
# Makes 1 / 2 give 0.5 on IronPython 2.7, as it does on Python 3
from __future__ import division

import os
import sys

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

from System import Int32, String
from System.Data import DataTable
from System.Windows import (Setter, Style, SystemParameters, TextWrapping,
                            Visibility)
from System.Windows.Controls import (DataGridLength, DataGridLengthUnitType,
                                     DataGridTextColumn, TextBlock)
from System.Windows.Data import Binding

from pyrevit import DB, forms, revit, script

import support_rules as rules
from support_ui import (check_document, link_list, safe, show_problems,
                        system_text)
# The writing part sits next to this script
sys.path.append(os.path.dirname(__file__))
import support_updating as updating

TITLE = u"BIM Tools - Update Supports"
MAX_ROWS = 200                 # longest table shown in the report
DELETED_PIPE = u"(deleted)"
NOT_CHANGED = u"The model was not modified."
MODIFIED = (u"The model was modified. The tool did not save or synchronise it. "
            u"One Ctrl+Z undoes everything.")
NOTHING = u"Nothing to change."

# Columns of the preview: name, header, type, width (0 takes the space left)
COLUMNS = [
    ("Id", u"Pipe", String, 70),
    ("System", u"System name (type)", String, 130),
    ("Size", u"Pipe size", String, 70),
    ("Insulation", u"Insulation (mm)", String, 70),
    ("Hanger", u"Hanger size", String, 60),
    ("Changed", u"Moved or changed", Int32, 70),
    ("Added", u"Added", Int32, 55), ("Removed", u"Removed", Int32, 65),
    ("Kept", u"Unchanged", Int32, 75),
    ("ByHand", u"Moved by hand", Int32, 65),
    ("Texts", u"New Mark or Comments", Int32, 80),
    ("KeptTexts", u"Texts kept (by hand)", Int32, 70),
    ("Status", u"Result", String, 90),
    ("Note", u"Reason or note", String, 0),
]
STATUS_LABELS = {rules.UPDATE: u"To update", rules.UNCHANGED: u"Unchanged",
                 rules.LISTED: u"Left alone"}


# ---------------------------------------------------------------------------
# WHAT IS SHOWN
# ---------------------------------------------------------------------------

def selected_pipes(doc, uidoc):
    """(UniqueIds of the selected pipes or None, number of other elements)."""
    chosen = [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]
    pipes = [e for e in chosen if isinstance(e, DB.Plumbing.Pipe)]
    ids = [pipe.UniqueId for pipe in pipes] if pipes else None
    return ids, len(chosen) - len(pipes)


def row_values(plan):
    """The values of one pipe, in the order of COLUMNS."""
    counts = rules.update_counts([plan])
    result = plan["result"] or {}
    size = insulation = hanger = u""
    if result.get("pipe_inches") is not None:
        size = u"{:g} in.".format(result["pipe_inches"])
    if result.get("insulation_mm"):
        insulation = u"{:g}".format(round(result["insulation_mm"], 1))
    if result.get("hanger_inches") is not None:
        hanger = u"{:g} in.".format(result["hanger_inches"])
    notes = [plan["reason"]] if plan["reason"] else []
    return [u"{}".format(plan["pipe_id"]) if plan["pipe_id"] is not None
            else DELETED_PIPE,
            system_text(plan["system_name"], plan["system_type"]), size,
            insulation, hanger, counts["changed"], counts["added"],
            counts["removed"], counts["unchanged"], counts["by_hand"],
            counts["texts"], counts["kept_texts"],
            STATUS_LABELS[plan["status"]],
            u"; ".join(notes + plan["notes"])]


def totals_text(plans):
    counts = rules.update_counts(plans)
    text = (u"Pipes: {0}   |   Moved or changed: {changed}   |   Added: {added}"
            u"   |   Removed: {removed}   |   New Mark or Comments: {texts}"
            u"   |   Unchanged: {unchanged}   |   "
            u"Pipes left alone: {listed}".format(len(plans), **counts))
    if not (counts["changed"] or counts["added"] or counts["removed"]
            or counts["texts"]):
        text = u"{}   {}".format(NOTHING, text)
    return text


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
    """The grid of the preview. 'wants_report' and 'wants_update' say which
    button was used."""

    def __init__(self, plan, ignored, read_only):
        forms.WPFWindow.__init__(self, script.get_bundle_file("ui.xaml"))
        self.plan = plan
        self.wants_report = False
        self.wants_update = False
        self.Width = min(1400, SystemParameters.WorkArea.Width)
        self.Height = min(640, SystemParameters.WorkArea.Height)

        self.totals_text.Text = totals_text(plan["pipes"])
        if ignored:
            self.totals_text.Text += u"   |   Ignored elements: {}".format(
                ignored)
        self.warning_text.Text = warnings_text(plan["floors"])
        if not self.warning_text.Text:
            self.warning_text.Visibility = Visibility.Collapsed
        self.fill_grid()
        counts = rules.update_counts(plan["pipes"])
        # Nothing to change, or nothing may be written: the button stays grey
        self.update_button.IsEnabled = bool(counts["pipes"]) and not read_only
        self.update_button.Click += self.update_clicked
        self.report_button.Click += self.report_clicked
        self.close_button.Click += self.close_clicked

    def fill_grid(self):
        table = DataTable()
        for name, header, kind, width in COLUMNS:
            table.Columns.Add(name, clr.GetClrType(kind))
            column = DataGridTextColumn()
            column.Header = header
            column.Binding = Binding(u"[{}]".format(name))
            column.Width = (DataGridLength(width) if width else DataGridLength(
                1, DataGridLengthUnitType.Star))
            if not width:
                column.MinWidth = 260
            # Long texts go on several lines instead of being cut
            style = Style(clr.GetClrType(TextBlock))
            style.Setters.Add(Setter(TextBlock.TextWrappingProperty,
                                     TextWrapping.Wrap))
            column.ElementStyle = style
            self.grid.Columns.Add(column)
        for plan in self.plan["pipes"]:
            row = table.NewRow()
            for column, value in zip(COLUMNS, row_values(plan)):
                row[column[0]] = value
            table.Rows.Add(row)
        self.table = table
        self.grid.ItemsSource = table.DefaultView

    def update_clicked(self, sender, args):
        """Ask first. No leaves the preview open and writes nothing."""
        counts = rules.update_counts(self.plan["pipes"])
        details = [
            u"Moved or changed: {}".format(counts["changed"]),
            u"Added: {}".format(counts["added"]),
            u"DELETED: {}".format(counts["removed"]),
            u"Moved by hand, going back: {}".format(counts["by_hand"]),
            u"New Mark or Comments on existing supports: {}".format(
                counts["texts"]),
            u"Mark or Comments changed by hand, kept: {} support(s)".format(
                counts["kept_texts"]),
            u"Pipes left alone: {}".format(counts["listed"]),
        ]
        if self.warning_text.Text:
            details.append(self.warning_text.Text)
        details.append(u"One Ctrl+Z undoes everything.")
        if forms.alert(
                u"Update the supports of {} pipe(s)?".format(counts["pipes"]),
                sub_msg=u"\n".join(details), title=TITLE, ok=False, yes=True,
                no=True):
            self.wants_update = True
            self.Close()

    def report_clicked(self, sender, args):
        self.wants_report = True
        self.Close()

    def close_clicked(self, sender, args):
        self.Close()


# ---------------------------------------------------------------------------
# REPORT
# ---------------------------------------------------------------------------

def show_marks(output, marks):
    """The range of Marks written on each pipe."""
    pipes, order = {}, []
    for entry in marks:
        if entry["pipe_id"] not in pipes:
            pipes[entry["pipe_id"]] = []
            order.append(entry["pipe_id"])
        pipes[entry["pipe_id"]].append(entry["mark"])
    if order:
        output.print_table(
            [[output.linkify(i), len(pipes[i]),
              safe(rules.mark_range(pipes[i]))] for i in order[:MAX_ROWS]],
            title=u"Marks written", columns=[u"Pipe", u"Supports", u"Mark"])


def show_outcome(output, outcome):
    """What was really written."""
    if not outcome["ok"]:
        output.print_md(u"## Update failed")
        output.print_md(u"**{}**".format(safe(outcome["message"])))
        for error in sorted(set(outcome["errors"])):
            output.print_md(u"- Revit error: {}".format(safe(error)))
    else:
        output.print_md(u"## Supports updated")
        output.print_md(u"**{}**".format(
            MODIFIED if outcome["written"] else NOT_CHANGED))
        for title, key in ((u"Moved or changed", "changed"),
                           (u"Added", "added")):
            output.print_md(u"**{}:** {}".format(title, len(outcome[key])))
            if outcome[key]:
                output.print_html(link_list([s["id"] for s in outcome[key]]))
        output.print_md(u"**Deleted:** {}".format(len(outcome["removed"])))
        output.print_md(u"**New Mark or Comments:** {}".format(
            len(outcome["texts"])))
        if outcome["texts"]:
            output.print_html(link_list(outcome["texts"]))
        show_marks(output, outcome["marks"])
        if outcome["refreshed"]:
            output.print_md(u"**Stored data brought up to date (nothing moved):"
                            u"** {}".format(len(outcome["refreshed"])))
        show_problems(output, u"Stored data not brought up to date",
                      outcome["refresh_failed"])
        show_problems(output, u"Mark or Comments not written",
                      outcome["text_failed"])
        show_problems(output, u"Workset not set", outcome["workset_failed"])
        show_problems(output, u"Phase not set", outcome["phase_failed"])
    if outcome["warnings"]:
        output.print_md(u"## Revit warnings: {}".format(
            sum(count for text, count in outcome["warnings"])))
        for text, count in outcome["warnings"]:
            output.print_md(u"- {} ({})".format(safe(text), count))


def show_report(doc, plan, ignored, outcome=None):
    output = script.get_output()
    output.set_title(TITLE)
    output.print_md(u"# Report - Update Supports")
    if outcome is None:
        output.print_md(u"**Preview only. {}**".format(NOT_CHANGED))
    else:
        show_outcome(output, outcome)
        output.print_md(u"---")
        output.print_md(u"## The preview that was used")
    plans = plan["pipes"]
    output.print_md(u"**Model:** {}".format(safe(doc.Title)))
    output.print_md(u"**{}**".format(totals_text(plans).replace(u"|", u"-")))
    output.print_md(u"**Ignored elements of the selection:** {}".format(ignored))

    rows = []
    for one in plans[:MAX_ROWS]:
        values = [safe(v) for v in row_values(one)]
        if one["pipe_id"] is not None:
            values[0] = output.linkify(one["pipe_id"])
        rows.append(values)
    output.print_table(rows, title=u"Pipes",
                       columns=[header for n, header, k, w in COLUMNS])
    if len(plans) > MAX_ROWS:
        output.print_md(u"**{} more pipe(s) are not listed**.".format(
            len(plans) - MAX_ROWS))

    # The supports that need a look, with links
    alone = [(i, one["reason"]) for one in plans
             if one["status"] == rules.LISTED for i in one["support_ids"]]
    show_problems(output, u"Supports left alone", alone)
    stays = [a["id"] for one in plans for a in one["actions"]
             if a["action"] == rules.STAYS]
    if stays:
        output.print_md(u"## Supports with no anchor any more, left as they "
                        u"are: {}".format(len(stays)))
        output.print_html(link_list(stays))
    by_hand = [a["id"] for one in plans for a in one["actions"] if a["by_hand"]]
    if by_hand:
        output.print_md(u"## Moved by hand: {}".format(len(by_hand)))
        output.print_html(link_list(by_hand))

    # Texts left as the user made them, and pipes without a system
    kept = [a["id"] for one in plans for a in one["actions"]
            if a.get("kept_texts")]
    if kept:
        output.print_md(u"## Mark or Comments changed by hand, kept: {}".format(
            len(kept)))
        output.print_html(link_list(kept))
    no_system = [one["pipe_id"] for one in plans
                 if rules.NOTE_NO_SYSTEM in one["notes"]]
    if no_system:
        output.print_md(u"## Pipes without a system: {}".format(len(no_system)))
        output.print_html(link_list(no_system))

    floors = plan["floors"]
    if floors.unloaded:
        output.print_md(u"## Unloaded links: their slabs were NOT read")
        for name in floors.unloaded:
            output.print_md(u"- {}".format(safe(name)))
    if floors.unreadable:
        output.print_md(u"**Floors that could not be read:** {}".format(
            len(floors.unreadable)))
    output.print_md(u"---")
    output.print_md(u"- This is a design aid, **not proof of code compliance**.")


# ---------------------------------------------------------------------------
# MAIN STEPS
# ---------------------------------------------------------------------------

def main():
    doc = revit.doc
    check_document(doc, TITLE)
    # 1. The selected pipes, or every pipe with supports
    pipe_ids, ignored = selected_pipes(doc, revit.uidoc)

    # 2. What would change
    try:
        plan = updating.read_plan(doc, pipe_ids)
    except Exception as error:
        forms.alert(u"The supports could not be read, so nothing was done.",
                    sub_msg=u"{}".format(error), title=TITLE, exitscript=True)
    if not plan["pipes"]:
        forms.alert(
            u"The selected pipe(s) have no supports of this tool."
            if pipe_ids else u"This model has no supports of this tool.",
            sub_msg=NOT_CHANGED, title=TITLE, exitscript=True)

    # 3. The preview
    preview = PreviewWindow(plan, ignored, doc.IsReadOnly)
    preview.ShowDialog()

    # 4. The update, only after the confirmation, then the report
    outcome = None
    if preview.wants_update:
        outcome = updating.run_update(doc, plan)
        if not outcome["ok"]:
            forms.alert(u"The supports were not updated.",
                        sub_msg=outcome["message"], title=TITLE)
    if preview.wants_update or preview.wants_report:
        show_report(doc, plan, ignored, outcome)


main()
