# -*- coding: utf-8 -*-
"""Creates the PL_AL_, PL_DR_, PL_, CR_ and VE_ worksets from the piping and
duct system types, shows a preview, then sorts the elements after confirmation."""
import clr

# DataTable lives in a different library depending on the .NET version
for library in ("System.Data", "System.Data.Common"):
    try:
        clr.AddReference(library)
    except Exception:
        pass

from System import Boolean, Int32, String
from System.Data import DataTable

from pyrevit import DB, forms, revit, script

import workset_rules as rules

TITLE = u"BIM Tools - MEP Worksets"
NO_SYSTEM = u"(no system)"
PIPE_CATEGORIES = [
    DB.BuiltInCategory.OST_PipeCurves,        # pipes
    DB.BuiltInCategory.OST_PipeFitting,       # fittings
    DB.BuiltInCategory.OST_PipeAccessory,     # accessories
    DB.BuiltInCategory.OST_FlexPipeCurves,    # flex pipes
]
DUCT_CATEGORIES = [                           # no mechanical equipment
    DB.BuiltInCategory.OST_DuctCurves,        # ducts
    DB.BuiltInCategory.OST_DuctFitting,       # fittings
    DB.BuiltInCategory.OST_DuctAccessory,     # accessories
    DB.BuiltInCategory.OST_FlexDuctCurves,    # flex ducts
    DB.BuiltInCategory.OST_DuctTerminal,      # air terminals
]
ACCESSORY_CATEGORIES = [
    DB.BuiltInCategory.OST_PipeAccessory,
    DB.BuiltInCategory.OST_DuctAccessory,
]
# For each discipline: its categories and where Revit stores the system type
DISCIPLINES = [
    ("pipe", PIPE_CATEGORIES,
     DB.BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM),
    ("duct", DUCT_CATEGORIES,
     DB.BuiltInParameter.RBS_DUCT_SYSTEM_TYPE_PARAM),
]
output = script.get_output()


# ---------------------------------------------------------------------------
# READING THE MODEL (no changes)
# ---------------------------------------------------------------------------

def check_document(doc):
    """Stop the tool with a clear message if the model is not suitable."""
    message = None
    if doc is None or doc.IsFamilyDocument:
        message = u"Please open a Revit project model first."
    elif doc.IsReadOnly:
        message = u"This model is read-only."
    elif not doc.IsWorkshared:
        message = (u"Worksharing is not enabled: this model has no worksets.\n\n"
                   u"Enable it in the Collaborate tab, then run the tool again. "
                   u"Nothing has been changed.")
    if message:
        forms.alert(message, title=TITLE, exitscript=True)


def read_worksets(doc):
    """Dictionary {workset number: name}."""
    collector = DB.FilteredWorksetCollector(doc).OfKind(DB.WorksetKind.UserWorkset)
    return dict((w.Id.IntegerValue, w.Name) for w in collector)


def own_system_type(element, system_parameter):
    """Id of the system type stored on the element, or None.

    'system_parameter' is the piping one or the duct one.
    """
    parameter = element.get_Parameter(system_parameter)
    if parameter is None:
        return None
    type_id = parameter.AsElementId()
    if type_id is None or type_id == DB.ElementId.InvalidElementId:
        return None
    return type_id


def neighbour_system_type(element, system_parameter):
    """System of the connected elements, only if they all agree.

    Only systems of the element's own discipline are read, so a duct never
    takes a piping system, and a pipe never takes a duct system.
    """
    try:
        if isinstance(element, DB.FamilyInstance):
            manager = element.MEPModel.ConnectorManager
        else:
            manager = element.ConnectorManager
        found = {}
        for connector in manager.Connectors:
            for reference in connector.AllRefs:
                neighbour = reference.Owner
                if neighbour is None or neighbour.Id == element.Id:
                    continue
                type_id = own_system_type(neighbour, system_parameter)
                if type_id is not None:
                    found[type_id.ToString()] = type_id
        if len(found) == 1:
            return list(found.values())[0]
    except Exception:
        pass        # element without connectors: it goes to the "to check" list
    return None


def type_name(system_type):
    parameter = system_type.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
    return (parameter.AsString() if parameter else None) or system_type.Name


def read_elements(doc, workset_names):
    """Group the pipe and duct elements by system type.

    Returns {label: {"name": ..., "discipline": ..., "classification": ...,
    "elements": [...]}}. The label is the system name (see label_systems).
    """
    groups = {}
    cache = {}
    wanted = [(discipline, system_parameter, category)
              for discipline, categories, system_parameter in DISCIPLINES
              for category in categories]
    for discipline, system_parameter, category in wanted:
        collector = (DB.FilteredElementCollector(doc)
                     .OfCategory(category).WhereElementIsNotElementType())
        for element in collector:
            parameter = element.get_Parameter(DB.BuiltInParameter.ELEM_PARTITION_PARAM)
            if parameter is None:
                continue
            type_id = (own_system_type(element, system_parameter)
                       or neighbour_system_type(element, system_parameter))
            name, classification = NO_SYSTEM, ""
            if type_id is not None:
                key = type_id.ToString()
                if key not in cache:
                    system_type = doc.GetElement(type_id)
                    if system_type is None:
                        cache[key] = (NO_SYSTEM, "")
                    else:
                        cache[key] = (type_name(system_type),
                                      system_type.SystemClassification.ToString())
                name, classification = cache[key]
            # Elements without a system share one group for both disciplines
            key = ("" if name == NO_SYSTEM else discipline, name)
            group = groups.setdefault(
                key, {"classification": classification, "elements": []})
            group["elements"].append({
                "id": element.Id,
                "workset": workset_names.get(parameter.AsInteger(), u""),
                "accessory": category in ACCESSORY_CATEGORIES,
                "duct": discipline == "duct",
                # In a group or nested: the element follows its host
                "locked": (parameter.IsReadOnly
                           or element.GroupId != DB.ElementId.InvalidElementId),
            })
    return rules.label_systems(groups)


# ---------------------------------------------------------------------------
# PREVIEW WINDOW
# ---------------------------------------------------------------------------

class PreviewWindow(forms.WPFWindow):
    """Editable table. 'choices' stays None if the user cancels."""

    def __init__(self, systems, existing):
        forms.WPFWindow.__init__(self, script.get_bundle_file("ui.xaml"))
        self.systems = systems
        self.existing = existing
        self.choices = None
        self.is_updating = False
        self.table = self.create_table()
        self.grid.ItemsSource = self.table.DefaultView
        self.table.ColumnChanged += self.cell_changed
        self.apply_button.Click += self.apply_clicked
        self.update_summary()

    def create_table(self):
        table = DataTable()
        for name, kind in [("Include", Boolean), ("System", String),
                           ("Target", String), ("Status", String),
                           ("Move", Int32), ("Ok", Int32),
                           ("Left", Int32), ("Note", String)]:
            table.Columns.Add(name, clr.GetClrType(kind))
        for name in sorted(self.systems):
            if name == NO_SYSTEM:
                continue          # listed in the report, never sorted by guesswork
            system = self.systems[name]
            target, note = rules.propose(
                system["name"], system["classification"], self.existing,
                system["discipline"])
            row = table.NewRow()
            row["System"] = name
            row["Target"] = target
            row["Note"] = note
            row["Include"] = bool(target)
            self.update_row(row)
            table.Rows.Add(row)
        return table

    def update_row(self, row):
        """Refresh the status and the numbers of one row."""
        target = row["Target"]
        numbers = rules.count(self.systems[row["System"]]["elements"], target)
        if not target:
            row["Status"] = u"To decide"
        elif target in self.existing:
            row["Status"] = u"Existing"
        else:
            row["Status"] = u"To create"
        row["Move"] = numbers["move"]
        row["Ok"] = numbers["ok"]
        row["Left"] = numbers["protected"] + numbers["locked"]

    def cell_changed(self, sender, args):
        """Recalculate the row when the user edits a name or a tick box."""
        if self.is_updating or args.Column.ColumnName not in ("Target", "Include"):
            return
        self.is_updating = True
        try:
            if args.Column.ColumnName == "Target":
                args.Row["Target"] = rules.clean_target(
                    args.Row["Target"], self.existing)
                args.Row["Include"] = bool(args.Row["Target"])
            self.update_row(args.Row)
        finally:
            self.is_updating = False
        self.update_summary()

    def read_choices(self):
        """{system: workset} for the rows that are ticked and named."""
        return dict((row["System"], row["Target"]) for row in self.table.Rows
                    if row["Include"] and row["Target"])

    def update_summary(self):
        choices = self.read_choices()
        to_create = set(t for t in choices.values() if t not in self.existing)
        to_move = sum(rules.count(self.systems[s]["elements"], t)["move"]
                      for s, t in choices.items())
        no_system = len(self.systems.get(NO_SYSTEM, {"elements": []})["elements"])
        self.summary.Text = (
            u"{} workset(s) to create  |  {} element(s) to move  |  "
            u"{} element(s) without a system, left in place").format(
                len(to_create), to_move, no_system)

    def apply_clicked(self, sender, args):
        self.choices = self.read_choices()
        self.Close()


# ---------------------------------------------------------------------------
# CHANGING THE MODEL (only after confirmation)
# ---------------------------------------------------------------------------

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


def run_transaction(doc, name, work):
    """Run work() in its own transaction.

    Returns True if Revit kept the changes, False if it cancelled them. An
    unexpected error cancels the transaction and is passed on to the caller.
    """
    transaction = DB.Transaction(doc, name)
    transaction.Start()
    try:
        options = transaction.GetFailureHandlingOptions()
        options.SetFailuresPreprocessor(RollBackOnError())
        options.SetClearAfterRollback(True)     # forget the errors afterwards
        transaction.SetFailureHandlingOptions(options)
        work()
        return transaction.Commit() == DB.TransactionStatus.Committed
    except Exception:
        if transaction.HasStarted() and not transaction.HasEnded():
            transaction.RollBack()
        raise


def move_system(doc, elements, number, moved, failures):
    """Move the elements of one system to the workset 'number'.

    Adds (element id, number) to 'moved' and (element id, reason) to
    'failures'. Each element ends up in one of the two lists, only once.
    """
    # Set aside the elements borrowed by a colleague: they are never touched
    free = []
    for info in elements:
        try:
            status = DB.WorksharingUtils.GetCheckoutStatus(doc, info["id"])
            if status == DB.CheckoutStatus.OwnedByOtherUser:
                failures.append((info["id"], u"Borrowed by another user"))
            else:
                free.append(info)
        except Exception as error:
            failures.append((info["id"], u"{}".format(error)))

    def try_batch(batch):
        # What happens in this attempt is only noted here for now
        done, problems = [], []

        def set_workset():
            for info in batch:
                try:
                    element = doc.GetElement(info["id"])
                    if element is None:
                        problems.append((info["id"], u"Element no longer exists"))
                        continue
                    parameter = element.get_Parameter(
                        DB.BuiltInParameter.ELEM_PARTITION_PARAM)
                    if parameter.Set(number):
                        done.append((info["id"], number))
                    else:
                        problems.append((info["id"], u"Refused by Revit"))
                except Exception as error:
                    problems.append((info["id"], u"{}".format(error)))

        kept = run_transaction(doc, u"BIM Tools - Move elements", set_workset)
        # A cancelled attempt is forgotten: its elements will be tried again
        if kept:
            moved.extend(done)
            failures.extend(problems)
        return kept

    refused = rules.move_in_batches(free, try_batch)[1]
    for info in refused:
        failures.append((info["id"], u"Revit cannot recalculate its connections: "
                                     u"left in its original workset"))


def apply_changes(doc, systems, choices):
    """Create the missing worksets and move the elements.

    Revit can refuse a few elements, so they are moved in several small
    transactions. A transaction group joins them into a single undo step: if
    something unexpected happens, nothing is kept.
    Returns (created, moved, failures).
    """
    created, moved, failures = [], [], []
    numbers = dict((name.upper(), number)
                   for number, name in read_worksets(doc).items())

    def create_worksets():
        for system, target in sorted(choices.items()):
            if target.upper() not in numbers:
                workset = DB.Workset.Create(doc, target)
                numbers[target.upper()] = workset.Id.IntegerValue
                created.append(target)

    group = DB.TransactionGroup(doc, u"BIM Tools - Sort MEP worksets")
    group.Start()
    try:
        # 1. The missing worksets
        if not run_transaction(doc, u"BIM Tools - Create worksets", create_worksets):
            raise Exception(u"Revit refused to create the worksets.")
        # 2. The elements, one system after the other
        for system, target in sorted(choices.items()):
            elements = [e for e in systems[system]["elements"]
                        if rules.classify(e, target) == "move"]
            move_system(doc, elements, numbers[target.upper()], moved, failures)
        # 3. Keep everything, as one single step in the undo list
        if group.Assimilate() != DB.TransactionStatus.Committed:
            raise Exception(u"Revit cancelled the operation.")
    except Exception:
        if group.HasStarted() and not group.HasEnded():
            group.RollBack()
        raise

    # Check: read every element again to confirm its workset. The changes are
    # now saved in the model, so this part must never stop with an error.
    confirmed = []
    for element_id, number in moved:
        try:
            element = doc.GetElement(element_id)
            if element is None:
                failures.append((element_id, u"Element no longer exists"))
                continue
            parameter = element.get_Parameter(
                DB.BuiltInParameter.ELEM_PARTITION_PARAM)
            if parameter.AsInteger() == number:
                confirmed.append(element_id)
            else:
                failures.append(
                    (element_id, u"Workset unchanged after the operation"))
        except Exception:
            failures.append(
                (element_id, u"Could not be checked after the operation"))
    return created, confirmed, failures


def link_list(element_ids, maximum=50):
    """Clickable links to the elements, limited to stay readable."""
    text = u" ".join(output.linkify(i) for i in element_ids[:maximum])
    if len(element_ids) > maximum:
        text += u" ... and {} more".format(len(element_ids) - maximum)
    return text


def show_report(doc, systems, choices, created, moved, failures):
    output.set_title(TITLE)
    output.print_md(u"# Report - MEP Worksets")
    output.print_md(u"**Model:** {}".format(doc.Title))
    output.print_md(
        u"**{}** workset(s) created, **{}** element(s) moved, "
        u"**{}** failure(s).".format(len(created), len(moved), len(failures)))

    rows = []
    moved_ids = set(moved)
    for system, target in sorted(choices.items()):
        numbers = rules.count(systems[system]["elements"], target)
        # What really moved, which can be less than what was planned
        done = len([e for e in systems[system]["elements"] if e["id"] in moved_ids])
        rows.append([system, target, u"Created" if target in created else u"Existing",
                     numbers["move"], done, numbers["ok"],
                     numbers["protected"] + numbers["locked"]])
    output.print_table(rows, title=u"Sorted systems", columns=[
        u"System", u"Workset", u"Status", u"To move", u"Moved", u"Already OK",
        u"Left"])

    skipped = sorted(s for s in systems if s not in choices and s != NO_SYSTEM)
    if skipped:
        output.print_md(u"## Systems not processed")
        for system in skipped:
            output.print_md(u"- {} ({} elements)".format(
                system, len(systems[system]["elements"])))

    no_system = systems.get(NO_SYSTEM)
    if no_system:
        output.print_md(u"## To check: {} element(s) without a system".format(
            len(no_system["elements"])))
        output.print_html(link_list([e["id"] for e in no_system["elements"]]))

    if failures:
        output.print_md(u"## Failures")
        reasons = {}
        for element_id, reason in failures:
            reasons.setdefault(reason, []).append(element_id)
        for reason, element_ids in reasons.items():
            output.print_md(u"**{}**: {}".format(reason, len(element_ids)))
            output.print_html(link_list(element_ids))
    output.print_md(u"Remember to **synchronize** your model.")


# ---------------------------------------------------------------------------
# MAIN STEPS
# ---------------------------------------------------------------------------

def main():
    doc = revit.doc
    check_document(doc)
    names = read_worksets(doc)
    existing = set(names.values())
    systems = read_elements(doc, names)
    if not systems:
        forms.alert(u"No pipe or duct elements in this model.",
                    title=TITLE, exitscript=True)

    # 1. Preview
    window = PreviewWindow(systems, existing)
    window.ShowDialog()
    choices = window.choices
    if choices is None:
        return                          # cancelled: nothing was changed
    to_create = sorted(set(t for t in choices.values() if t not in existing))
    to_move = sum(rules.count(systems[s]["elements"], t)["move"]
                  for s, t in choices.items())
    if not to_create and not to_move:
        # Say why: nothing ticked, elements left in place, or all sorted
        forms.alert(rules.nothing_to_do_message(systems, choices),
                    title=TITLE, warn_icon=False)
        return

    # 2. Confirmation
    if not forms.alert(
            u"Create {} workset(s) and move {} element(s)?".format(
                len(to_create), to_move),
            sub_msg=u"\n".join(to_create), title=TITLE, ok=False, yes=True, no=True):
        return

    # 3. Apply, then report
    try:
        created, moved, failures = apply_changes(doc, systems, choices)
    except Exception as error:
        forms.alert(u"The operation failed and was cancelled.",
                    sub_msg=u"{}".format(error), title=TITLE)
        return
    show_report(doc, systems, choices, created, moved, failures)


main()
