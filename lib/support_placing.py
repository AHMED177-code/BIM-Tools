# -*- coding: utf-8 -*-
"""Writes the supports in the model, and reads back the ones already placed.

No window here: every function takes what it needs as arguments.
  place_supports  does the work and needs an OPEN transaction
  run_placing     opens that transaction, runs the work and keeps all or nothing
The numbers to place come from support_rules.calculate_pipe: they are never
calculated again here.
"""
# Makes 1 / 2 give 0.5 on IronPython 2.7, as it does on Python 3
from __future__ import division

import System

from pyrevit import DB

import support_rules as rules

MM_PER_FOOT = 304.8            # Revit stores every length in feet
TRANSACTION_NAME = u"BIM Tools - Place supports"

# Names of the instance parameters of the support families
SIZE_PARAMETER = "Nom Radius"
ROD_PARAMETER = "Rod Extn Above"
DIAMETER_PARAMETER = "Rod Diameter"
RADIUS_PARAMETER = "Rod Radius"

REASON_PIPE_GONE = u"The pipe no longer exists"
REASON_SIZE_REFUSED = u"The family does not accept the pipe size"
REASON_ROD_REFUSED = u"The family does not accept the rod length"
REASON_ROD_SIZE = u"Rod diameter is not one of the accepted inch sizes"
REASON_NOT_MEASURED = u"The rod could not be measured: support removed"
REASON_IN_SLAB = (u"The rod went more than 5 mm above the anchor, into the "
                  u"slab: support removed")


class NothingPlaced(Exception):
    """Not one support could be placed: nothing at all must be written."""


# ---------------------------------------------------------------------------
# THE MEMORY KEPT IN THE MODEL (Extensible Storage)
# ---------------------------------------------------------------------------

def _lookup(guid):
    """The schema with this identifier, or None if the model has none."""
    return DB.ExtensibleStorage.Schema.Lookup(System.Guid(guid))


def _schema(guid, name, field):
    """The schema, created with its one text field the first time."""
    schema = _lookup(guid)
    if schema is None:
        builder = DB.ExtensibleStorage.SchemaBuilder(System.Guid(guid))
        builder.SetSchemaName(name)
        builder.SetReadAccessLevel(DB.ExtensibleStorage.AccessLevel.Public)
        builder.SetWriteAccessLevel(DB.ExtensibleStorage.AccessLevel.Public)
        builder.AddSimpleField(field, System.String)
        schema = builder.Finish()
    return schema


def _store(element, schema, field, text):
    entity = DB.ExtensibleStorage.Entity(schema)
    entity.Set[System.String](field, text)
    element.SetEntity(entity)


def _read(element, schema, field):
    """The stored text, or None when the element holds nothing."""
    entity = element.GetEntity(schema)
    if not entity.IsValid():
        return None
    return entity.Get[System.String](field)


def saved_thickness(doc):
    """Text of the slab thickness saved in the model, or an empty text."""
    schema = _lookup(rules.STORAGE_GUID)
    if schema is None:
        return u""
    return _read(doc.ProjectInformation, schema,
                 rules.STORAGE_THICKNESS_FIELD) or u""


def _our_supports(doc):
    """Every element that carries the pipe identifier of this tool."""
    return DB.FilteredElementCollector(doc).WherePasses(
        DB.ExtensibleStorage.ExtensibleStorageFilter(
            System.Guid(rules.SUPPORT_GUID)))


def read_supports(doc):
    """What every support of this tool remembers.

    Returns a list of dictionaries: id, pipe (UniqueId of its pipe), ok, reason
    and data (see support_rules.read_support_state). One support that cannot be
    read does not stop the others.
    """
    supports = []
    schema = _lookup(rules.SUPPORT_GUID)
    if schema is None:
        return supports
    state_schema = _lookup(rules.STATE_GUID)
    for element in _our_supports(doc):
        pipe = u""
        try:
            pipe = _read(element, schema, rules.SUPPORT_PIPE_FIELD) or u""
            text = None
            if state_schema is not None:
                text = _read(element, state_schema, rules.STATE_FIELD)
            found = rules.read_support_state(text)
        except Exception as error:
            found = {"ok": False, "data": None, "reason": u"{}: {}".format(
                rules.REASON_STATE_DAMAGED, error)}
        found.update({"id": element.Id, "pipe": pipe})
        supports.append(found)
    return supports


def placed_supports(doc):
    """{UniqueId of a pipe: number of supports this tool placed for it}.

    A support whose pipe was deleted is simply counted under an identifier
    that no pipe has any more.
    """
    counts = {}
    schema = _lookup(rules.SUPPORT_GUID)
    if schema is None:
        return counts
    for element in _our_supports(doc):
        pipe = _read(element, schema, rules.SUPPORT_PIPE_FIELD)
        if pipe:
            counts[pipe] = counts.get(pipe, 0) + 1
    return counts


# ---------------------------------------------------------------------------
# MARK AND COMMENTS
# ---------------------------------------------------------------------------

def _field(element, field):
    """The parameter of "mark" or "comments", or None."""
    built_in = (DB.BuiltInParameter.ALL_MODEL_MARK if field == "mark"
                else DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    return element.get_Parameter(built_in)


def read_text(element, field):
    """The present text of the field, or None when it cannot be read."""
    try:
        parameter = _field(element, field)
        return None if parameter is None else (parameter.AsString() or u"")
    except Exception:
        return None


def write_texts(element, wanted):
    """Write Mark and Comments. A refusal never stops the work.

    wanted: {"mark": text or None, "comments": text or None}.
    Returns (written, problems): written holds, for each field that was set, the
    text Revit now shows; problems lists (element id, reason).
    """
    written, problems = {}, []
    for field, label in (("mark", u"Mark"), ("comments", u"Comments")):
        value = wanted.get(field)
        if not value:
            continue
        try:
            if _set(_field(element, field), value):
                written[field] = read_text(element, field)
                continue
            reason = u"{} is missing or read-only".format(label)
        except Exception as error:
            reason = u"{} refused: {}".format(label, error)
        problems.append((element.Id, reason))
    return written, problems


def model_marks(doc):
    """Every Mark of the model, of any element. Read once per run."""
    marks = []
    for element in (DB.FilteredElementCollector(doc)
                    .WhereElementIsNotElementType()):
        mark = read_text(element, "mark")
        if mark:
            marks.append(mark)
    return marks


# ---------------------------------------------------------------------------
# THE FAMILY
# ---------------------------------------------------------------------------

def type_name(symbol):
    parameter = symbol.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
    return (parameter.AsString() if parameter else None) or u""


def family_symbol(doc, family_name):
    """The first type, by name, of the loaded family. None if there is none."""
    for family in DB.FilteredElementCollector(doc).OfClass(DB.Family):
        if family.Name == family_name:
            symbols = [doc.GetElement(i) for i in family.GetFamilySymbolIds()]
            return sorted(symbols, key=type_name)[0] if symbols else None
    return None


# ---------------------------------------------------------------------------
# SMALL STEPS ON ONE SUPPORT
# ---------------------------------------------------------------------------

def _xyz(point_mm):
    return DB.XYZ(*[value / MM_PER_FOOT for value in point_mm])


def _set(parameter, value):
    """True when Revit accepted the value."""
    if parameter is None or parameter.IsReadOnly:
        return False
    return bool(parameter.Set(value))


def _set_rod(instance, rod_mm):
    return _set(instance.LookupParameter(ROD_PARAMETER), rod_mm / MM_PER_FOOT)


def _set_diameter(instance, diameter_mm):
    """The rod diameter, or its radius when the family works out the diameter."""
    parameter = instance.LookupParameter(DIAMETER_PARAMETER)
    if parameter is not None and not parameter.IsReadOnly:
        return _set(parameter, diameter_mm / MM_PER_FOOT)
    return _set(instance.LookupParameter(RADIUS_PARAMETER),
                diameter_mm / 2 / MM_PER_FOOT)


def _solids(geometry):
    for item in geometry:
        if isinstance(item, DB.Solid):
            if item.Volume > 0:
                yield item
        elif isinstance(item, DB.GeometryInstance):
            for solid in _solids(item.GetInstanceGeometry()):
                yield solid


def top_height(element):
    """Height in mm of the highest point of the solids, or None."""
    options = DB.Options()
    options.DetailLevel = DB.ViewDetailLevel.Fine
    heights = [point.Z
               for solid in _solids(element.get_Geometry(options))
               for edge in solid.Edges
               for point in edge.Tessellate()]
    return max(heights) * MM_PER_FOOT if heights else None


def _level_of(doc, pipe):
    """The level of the pipe. Any level will do: the support is moved after."""
    level = getattr(pipe, "ReferenceLevel", None)
    if level is None:
        level = list(DB.FilteredElementCollector(doc).OfClass(DB.Level))[0]
    return level


def _copy_workset(pipe, instance):
    """Put the support in the workset of its pipe. Returns a problem or empty."""
    try:
        number = pipe.get_Parameter(
            DB.BuiltInParameter.ELEM_PARTITION_PARAM).AsInteger()
        parameter = instance.get_Parameter(
            DB.BuiltInParameter.ELEM_PARTITION_PARAM)
        return u"" if _set(parameter, number) else u"Refused by Revit"
    except Exception as error:
        return u"{}".format(error)


def _copy_phase(pipe, instance):
    """Give the support the phase of its pipe. Returns a problem or empty."""
    try:
        wanted = pipe.CreatedPhaseId
        if (wanted != DB.ElementId.InvalidElementId
                and instance.CreatedPhaseId != wanted):
            instance.CreatedPhaseId = wanted
        return u""
    except Exception as error:
        return u"{}".format(error)


# ---------------------------------------------------------------------------
# THE WORK (needs an open transaction)
# ---------------------------------------------------------------------------

def _store_state(job, schema, symbol, thickness, settings, short_pieces,
                 empty):
    """Keep on one new support what it was calculated with."""
    result, support = job["result"], job["support"]
    _store(job["instance"], schema, rules.STATE_FIELD,
           rules.support_state_text(
               symbol.Family.Name, settings, thickness,
               result["material_key"], short_pieces, job["number"],
               support["point"], support["anchor_mm"], result["start"],
               result["end"], result["pipe_inches"], result["hanger_inches"],
               result["insulation_mm"], result["outside_diameter_mm"],
               material_name=result["material_name"],
               empty_positions=empty, positions=len(result["supports"]),
               mark=job["texts"].get("mark"),
               comments=job["texts"].get("comments")))


def place_supports(doc, results, symbol, thickness, settings, short_pieces):
    """Place every anchored support of 'results'. Needs an open transaction.

    results: the dictionaries of calculate_pipe, each with the pipe "id".
    symbol: the family type to place.
    thickness: slab thickness to save (text or number), or None.
    settings, short_pieces: the ones the results were calculated with. They are
    kept on each support for the update tool.

    Returns a dictionary:
    placed: list of {id, pipe_id, rod_error_mm (None if not measured)}
    refused: list of (pipe id, reason), one for each support not placed
    (each placed one also has its mark, empty when none was written)
    text_failed: list of (support id, reason), Mark or Comments not written
    no_system: ids of the pipes without a system: both fields left empty
    workset_failed, phase_failed, diameter_failed: lists of (support id, reason)
    thickness_saved: the text now kept in the model, or empty
    """
    outcome = {"placed": [], "refused": [], "workset_failed": [],
               "phase_failed": [], "diameter_failed": [],
               "thickness_saved": u"", "text_failed": [], "no_system": []}

    # 1. What can be placed, checked against the family BEFORE creating any
    jobs = []
    empty = {}       # pipe id: numbers of the positions left without a support
    for result in results:
        supports = [s for s in result["supports"] if s["status"] == rules.OK]
        if not supports:
            continue
        pipe = doc.GetElement(result["id"])
        # The hanger size, larger than the pipe size when it is insulated
        minimum = rules.smallest_height(symbol.Family.Name,
                                        result["hanger_size_mm"])
        rod_known = bool(rules.rod_label(result["rod_mm"]))
        if pipe is None or minimum is None or not rod_known:
            reason = (REASON_PIPE_GONE if pipe is None
                      else rules.REASON_SIZE_NOT_IN_FAMILY if minimum is None
                      else REASON_ROD_SIZE)
            outcome["refused"] += [(result["id"], reason)] * len(supports)
            continue
        # The number of each position along the pipe, anchored or not
        empty[result["id"]] = set(
            n for n, s in enumerate(result["supports"], 1)
            if s["status"] != rules.OK)
        for number, support in enumerate(result["supports"], 1):
            if support["status"] != rules.OK:
                continue
            jobs.append({
                "number": number,
                "result": result, "support": support, "pipe": pipe,
                "rod": rules.first_rod(support["above_axis_mm"], minimum)})
    if not jobs:
        return outcome
    if not symbol.IsActive:
        symbol.Activate()
        doc.Regenerate()

    # 2. Create them all
    for job in jobs:
        job["instance"] = doc.Create.NewFamilyInstance(
            _xyz(job["support"]["point"]), symbol, _level_of(doc, job["pipe"]),
            DB.Structure.StructuralType.NonStructural)
    doc.Regenerate()

    # 3. Move, turn and set them all
    schema = _schema(rules.SUPPORT_GUID, rules.SUPPORT_SCHEMA_NAME,
                     rules.SUPPORT_PIPE_FIELD)
    kept = []
    for job in jobs:
        instance, result = job["instance"], job["result"]
        wanted = _xyz(job["support"]["point"])
        # Revit read the height as an offset from the level: correct it
        DB.ElementTransformUtils.MoveElement(
            doc, instance.Id, wanted - instance.Location.Point)
        angle = rules.pipe_angle(result["start"], result["end"])
        if angle:
            axis = DB.Line.CreateBound(
                wanted, DB.XYZ(wanted.X, wanted.Y, wanted.Z + 1.0))
            DB.ElementTransformUtils.RotateElement(doc, instance.Id, axis,
                                                   angle)
        # A support with a wrong size or rod is removed, not kept.
        # Pipe size and rod diameter come BEFORE the rod length: the family
        # looks its dimensions up from them
        problem = u""
        if not _set(instance.LookupParameter(SIZE_PARAMETER),
                    result["hanger_inches"] / 24):      # radius, in feet
            problem = REASON_SIZE_REFUSED
        diameter_set = _set_diameter(instance, result["rod_mm"])
        if not problem and not _set_rod(instance, job["rod"]):
            problem = REASON_ROD_REFUSED
        if problem:
            outcome["refused"].append((result["id"], problem))
            empty[result["id"]].add(job["number"])
            doc.Delete(instance.Id)
            continue
        if not diameter_set:
            outcome["diameter_failed"].append(
                (instance.Id, u"Refused by Revit"))
        if doc.IsWorkshared:
            refusal = _copy_workset(job["pipe"], instance)
            if refusal:
                outcome["workset_failed"].append((instance.Id, refusal))
        refusal = _copy_phase(job["pipe"], instance)
        if refusal:
            outcome["phase_failed"].append((instance.Id, refusal))
        _store(instance, schema, rules.SUPPORT_PIPE_FIELD,
               job["pipe"].UniqueId)
        kept.append(job)
    doc.Regenerate()

    # 4. Measure every rod, then correct it once by the difference
    for job in kept:
        top = top_height(job["instance"])
        if top is not None:
            job["rod"] = rules.corrected_rod(
                job["rod"], job["support"]["anchor_mm"] - top)
            _set_rod(job["instance"], job["rod"])
    doc.Regenerate()

    # 5. Measure again: this is what gets reported
    removed = []
    for job in kept:
        top = top_height(job["instance"])
        error = None if top is None else top - job["support"]["anchor_mm"]
        # A rod in the slab, or unknown, must never stay in the model
        if rules.rod_must_go(error):
            outcome["refused"].append((
                job["result"]["id"],
                REASON_NOT_MEASURED if error is None else REASON_IN_SLAB))
            empty[job["result"]["id"]].add(job["number"])
            removed.append(job["instance"].Id)
            doc.Delete(job["instance"].Id)
            continue
        outcome["placed"].append({
            "id": job["instance"].Id, "pipe_id": job["result"]["id"],
            "rod_error_mm": error})
    # 6. Mark and Comments, numbered in the order of the pipes and positions,
    # then the settings used and the state when placed. An error while storing
    # cancels everything, like any other
    placed = [job for job in kept if job["instance"].Id not in removed]
    if placed:
        state_schema = _schema(rules.STATE_GUID, rules.STATE_SCHEMA_NAME,
                               rules.STATE_FIELD)
        numbers = rules.MarkNumbers(model_marks(doc))
    for entry, job in zip(outcome["placed"], placed):
        result = job["result"]
        name = result["system_name"]
        wanted = {}
        if name:
            wanted = {"mark": numbers.take(name),
                      "comments": result["system_type"]}
        elif result["id"] not in outcome["no_system"]:
            outcome["no_system"].append(result["id"])
        job["texts"], problems = write_texts(job["instance"], wanted)
        outcome["text_failed"] += problems
        entry["mark"] = job["texts"].get("mark") or u""
        entry["comments"] = job["texts"].get("comments") or u""
        _store_state(job, state_schema, symbol, thickness, settings,
                     short_pieces, empty[result["id"]])
    # A removed support is not listed anywhere else
    for name in ("workset_failed", "phase_failed", "diameter_failed"):
        outcome[name] = [(i, why) for i, why in outcome[name]
                         if i not in removed]

    # 7. The slab thickness of the project, only if one was given
    if thickness is not None and outcome["placed"]:
        text = rules.stored_thickness(thickness)
        # Not rewritten when unchanged: nobody then has to borrow it
        if saved_thickness(doc) != text:
            _store(doc.ProjectInformation,
                   _schema(rules.STORAGE_GUID, rules.STORAGE_SCHEMA_NAME,
                           rules.STORAGE_THICKNESS_FIELD),
                   rules.STORAGE_THICKNESS_FIELD, text)
        outcome["thickness_saved"] = text
    return outcome


# ---------------------------------------------------------------------------
# THE TRANSACTION (all or nothing)
# ---------------------------------------------------------------------------

class PlacingFailures(DB.IFailuresPreprocessor):
    """Answers Revit's errors in place of the user, and notes the warnings.

    On any error the whole transaction is cancelled, without a dialog. Warnings
    are left to Revit, and listed in the report.
    """

    def __init__(self):
        self.errors = []
        self.warnings = set()      # (text, elements): each one counted once

    def PreprocessFailures(self, accessor):
        serious = (DB.FailureSeverity.Error,
                   DB.FailureSeverity.DocumentCorruption)
        failed = False
        for message in accessor.GetFailureMessages():
            text = message.GetDescriptionText()
            if message.GetSeverity() in serious:
                failed = True
                self.errors.append(text)
            else:
                elements = tuple(sorted(
                    u"{}".format(i) for i in message.GetFailingElementIds()))
                self.warnings.add((text, elements))
        if failed:
            return DB.FailureProcessingResult.ProceedWithRollBack
        return DB.FailureProcessingResult.Continue


def run_in_transaction(doc, name, work):
    """Run work() in one transaction: all of it, or nothing.

    Returns (what work returned or None, ok, message, failures). ok is True only
    when Revit confirms that the changes are kept.
    """
    failures = PlacingFailures()
    done, problem = None, u""
    transaction = DB.Transaction(doc, name)
    try:
        transaction.Start()
        options = transaction.GetFailureHandlingOptions()
        options.SetFailuresPreprocessor(failures)
        options.SetClearAfterRollback(True)     # forget the errors afterwards
        transaction.SetFailureHandlingOptions(options)
        done = work()
        transaction.Commit()
    except Exception as error:
        problem = u"{}".format(error)
        if transaction.HasStarted() and not transaction.HasEnded():
            transaction.RollBack()

    status = transaction.GetStatus()
    ok = not problem and status == DB.TransactionStatus.Committed
    message = u""
    if not ok:
        # Only promise that nothing was written when Revit confirms it
        if status in (DB.TransactionStatus.RolledBack,
                      DB.TransactionStatus.Uninitialized):
            message = u"The operation was cancelled: nothing was written."
        else:
            message = (u"Revit did not confirm the result. Check the model, or "
                       u"use Undo.")
        message = u"{} {}".format(
            message, problem or u"Revit refused the change.")
    return done, ok, message, failures


def warning_counts(failures):
    """Revit's warnings as a list of (description, number)."""
    texts = [text for text, elements in failures.warnings]
    return [(text, texts.count(text)) for text in sorted(set(texts))]


def run_placing(doc, results, symbol, thickness, settings, short_pieces):
    """Place the supports in one transaction: all of them, or nothing.

    Returns the dictionary of place_supports, with in addition:
    ok: True only when Revit confirms that the changes are kept
    message: why it failed (empty when ok)
    errors: the descriptions of Revit's errors
    warnings: list of (description, number)
    When ok is False, the lists of placed supports are empty.
    """
    def work():
        outcome = place_supports(doc, results, symbol, thickness, settings,
                                 short_pieces)
        if not outcome["placed"]:
            reasons = sorted(set(why for pipe, why in outcome["refused"]))
            raise NothingPlaced(u"No support could be placed. "
                                + u"; ".join(reasons))
        return outcome

    outcome, ok, message, failures = run_in_transaction(
        doc, TRANSACTION_NAME, work)
    if not ok:
        outcome = {"placed": [], "refused": [], "workset_failed": [],
                   "phase_failed": [], "diameter_failed": [],
                   "thickness_saved": u"", "text_failed": [], "no_system": []}
    outcome.update({
        "ok": ok, "message": message, "errors": failures.errors,
        "warnings": warning_counts(failures)})
    return outcome
