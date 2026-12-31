# -*- coding: utf-8 -*-
"""Reads the supports of this tool and changes them to follow their pipes.

No window here: every function takes what it needs as arguments.
  read_plan        reads the model and says what would change (no transaction)
  update_supports  does the changes and needs an OPEN transaction
  run_update       opens that transaction and keeps all or nothing
What to change is decided in support_rules.plan_update: never here.
"""
# Makes 1 / 2 give 0.5 on IronPython 2.7, as it does on Python 3
from __future__ import division

from pyrevit import DB

import support_model as model
import support_placing as placing
import support_rules as rules

MM_PER_FOOT = 304.8            # Revit stores every length in feet
TRANSACTION_NAME = u"BIM Tools - Update supports"

LOCKED_PINNED = u"A support is pinned"
LOCKED_GROUP = u"A support is in a group"
LOCKED_OWNER = u"A support is owned by another user"
LOCKED_UNKNOWN = u"Revit did not say whether a support may be changed"


class UpdateRefused(Exception):
    """Something is wrong: the whole update must be cancelled."""


# ---------------------------------------------------------------------------
# READING (no changes)
# ---------------------------------------------------------------------------

def actual_state(instance):
    """The real values of one support, or None when they cannot be read."""
    try:
        point = instance.Location.Point
        size = instance.LookupParameter(placing.SIZE_PARAMETER)
        diameter = instance.LookupParameter(placing.DIAMETER_PARAMETER)
        if diameter is not None:
            rod = diameter.AsDouble()
        else:
            rod = 2 * instance.LookupParameter(
                placing.RADIUS_PARAMETER).AsDouble()
        return {
            "family": instance.Symbol.Family.Name,
            "point": model.millimetres(point),
            "angle": instance.Location.Rotation,
            "hanger_inches": size.AsDouble() * 24,     # it is a radius, in feet
            "rod_mm": rod * MM_PER_FOOT,
            "top_mm": placing.top_height(instance),
            "mark": placing.read_text(instance, "mark"),
            "comments": placing.read_text(instance, "comments")}
    except Exception:
        return None


def locked_reason(doc, element):
    """Why this support may not be changed, or an empty text."""
    try:
        if element.Pinned:
            return LOCKED_PINNED
        group = element.GroupId
        if group is not None and group != DB.ElementId.InvalidElementId:
            return LOCKED_GROUP
        if (doc.IsWorkshared and DB.WorksharingUtils.GetCheckoutStatus(
                doc, element.Id) == DB.CheckoutStatus.OwnedByOtherUser):
            return LOCKED_OWNER
        return u""
    except Exception as error:
        return u"{}: {}".format(LOCKED_UNKNOWN, error)


def read_pipe(doc, unique_id):
    """What the calculation needs about one pipe, or None if it is gone."""
    pipe = doc.GetElement(unique_id) if unique_id else None
    if pipe is None or not isinstance(pipe, DB.Plumbing.Pipe):
        return None
    return model.read_pipe(doc, pipe)


def read_plan(doc, pipe_ids=None):
    """What an update would do. Changes nothing.

    pipe_ids: UniqueIds of the selected pipes, or None for every pipe that has
    supports of this tool.
    Returns a dictionary: pipes (see support_rules.plan_update) and floors.
    """
    supports = placing.read_supports(doc)
    if pipe_ids is not None:
        supports = [s for s in supports if s["pipe"] in pipe_ids]
    pipes = {}
    for support in supports:
        element = doc.GetElement(support["id"])
        support["actual"] = actual_state(element)
        support["locked"] = locked_reason(doc, element)
        if support["pipe"] not in pipes:
            pipes[support["pipe"]] = read_pipe(doc, support["pipe"])
    floors = model.Floors(doc)
    families = [f.Name for f in
                DB.FilteredElementCollector(doc).OfClass(DB.Family)]
    plans = rules.plan_update(
        supports, pipes, families, model.read_levels(doc), floors.underside,
        lambda: bool(floors.unloaded or floors.unreadable))
    return {"pipes": plans, "floors": floors}


# ---------------------------------------------------------------------------
# THE WORK (needs an open transaction)
# ---------------------------------------------------------------------------

def _turn(doc, instance, point, turn):
    """Turn one support about the vertical through 'point'."""
    axis = DB.Line.CreateBound(
        point, DB.XYZ(point.X, point.Y, point.Z + 1.0))
    DB.ElementTransformUtils.RotateElement(doc, instance.Id, axis, turn)


def _set_up(doc, job):
    """Move, turn and set one support, changed or new."""
    instance, target = job["instance"], job["target"]
    new = job["new"]
    differences = job["differences"]
    wanted = placing._xyz(target["point"])
    if new or "position" in differences:
        DB.ElementTransformUtils.MoveElement(
            doc, instance.Id, wanted - instance.Location.Point)
    if new or "angle" in differences:
        turn = rules.angle_difference(target["angle"],
                                      instance.Location.Rotation)
        if turn:
            _turn(doc, instance, wanted, turn)
    # Pipe size and rod diameter come BEFORE the rod length: the family looks
    # its dimensions up from them
    if new or "hanger" in differences:
        if not placing._set(
                instance.LookupParameter(placing.SIZE_PARAMETER),
                target["hanger_inches"] / 24):         # radius, in feet
            raise UpdateRefused(placing.REASON_SIZE_REFUSED)
    if new or "rod diameter" in differences:
        if not placing._set_diameter(instance, target["rod_mm"]):
            raise UpdateRefused(u"The family does not accept the rod diameter")
    if not placing._set_rod(instance, job["rod"]):
        raise UpdateRefused(placing.REASON_ROD_REFUSED)


def _corners(instance):
    """(x, y) in mm of every corner of the solids of a support."""
    options = DB.Options()
    options.DetailLevel = DB.ViewDetailLevel.Fine
    return [(point.X * MM_PER_FOOT, point.Y * MM_PER_FOOT)
            for solid in placing._solids(instance.get_Geometry(options))
            for edge in solid.Edges
            for point in edge.Tessellate()]


def _check(job):
    """The rod reaches its anchor and the hanger straddles the pipe."""
    top = placing.top_height(job["instance"])
    error = None if top is None else top - job["target"]["anchor_mm"]
    if rules.rod_is_off(error):
        raise UpdateRefused(
            u"Support {}: the rod {}.".format(
                job["instance"].Id,
                u"could not be measured" if error is None else
                u"misses the anchor by {:.1f} mm".format(abs(error))))
    state = job["state"]
    needed = state["pipe_inches"] * rules.INCH_MM
    if state["outside_diameter_mm"]:
        needed = (state["outside_diameter_mm"]
                  + 2 * state["insulation_mm"])
    if not rules.straddles(_corners(job["instance"]), state["pipe_start"],
                           state["pipe_end"], needed):
        raise UpdateRefused(u"Support {}: the hanger does not straddle the "
                            u"pipe.".format(job["instance"].Id))
    return error


def _gather(doc, plan):
    """The work of a plan: (items in pipe then position order, ids to delete).

    One item for each support to move, change, add, give new texts, or only
    bring up to date in storage. Checks that nothing moved since the plan.
    """
    items, doomed = [], []
    for one in plan["pipes"]:
        if one["status"] == rules.LISTED:
            continue
        changing = one["status"] == rules.UPDATE
        pipe = doc.GetElement(one["pipe"])
        if pipe is None:
            raise UpdateRefused(placing.REASON_PIPE_GONE)
        existing = {}
        for support_id in one["support_ids"]:
            element = doc.GetElement(support_id)
            if element is None:
                raise UpdateRefused(u"A support no longer exists.")
            refusal = locked_reason(doc, element) if changing else u""
            if refusal:
                raise UpdateRefused(refusal)
            existing[support_id] = element
        # New supports use the family type already on this pipe
        symbol = existing[one["support_ids"][0]].Symbol
        for action in one["actions"]:
            kind = action["action"]
            if kind == rules.REMOVE:
                doomed.append(existing[action["id"]].Id)
                continue
            geometry = kind in (rules.CHANGE, rules.ADD)
            if not (geometry or action["texts"] or action["refresh"]):
                continue
            item = {
                "one": one, "action": action, "kind": kind, "pipe": pipe,
                "pipe_id": one["pipe_id"], "symbol": symbol,
                "new": kind == rules.ADD, "geometry": geometry,
                # Only its stored data is out of date
                "only_storage": not (geometry or action["texts"]),
                "instance": existing.get(action["id"]),
                "target": action["target"],
                "differences": action["differences"],
                "position": action["position"], "state": one["state"]}
            if geometry:
                minimum = rules.smallest_height(
                    one["state"]["family_name"],
                    action["target"]["hanger_size_mm"])
                item["rod"] = rules.first_rod(
                    action["target"]["above_axis_mm"], minimum)
            items.append(item)
    return items, doomed


def _write_texts(item, numbers, outcome):
    """New Mark and Comments where the plan asks for them. Returns what the
    support must now remember: what was just written, else what it had."""
    one, data = item["one"], item["action"]["data"] or {}
    stored = {"mark": data.get("mark"), "comments": data.get("comments")}
    name = one["system_name"]
    fields = (["mark", "comments"] if item["new"] else item["action"]["texts"])
    wanted = {}
    if name and "mark" in fields:
        wanted["mark"] = numbers.take(name)
    if name and "comments" in fields:
        wanted["comments"] = one["system_type"]
    if wanted:
        written, problems = placing.write_texts(item["instance"], wanted)
        outcome["text_failed"] += problems
        stored.update(written)
        if written.get("mark"):
            outcome["marks"].append({
                "id": item["instance"].Id, "pipe_id": item["pipe_id"],
                "mark": written["mark"]})
        if written and not item["new"]:
            outcome["texts"].append(item["instance"].Id)
    return stored


def _stored_text(item, texts):
    """The text to keep on the support of one item."""
    state, data = item["state"], item["action"]["data"]
    if item["kind"] == rules.STAYS:
        # It does not move: only what counts the positions is brought up to
        # date. It keeps its own revision, its pipe ends being the old ones
        values = rules.stored_values(data)
        for name in ("empty_positions", "positions"):
            values[name] = state[name]
    else:
        values = dict(state, position=item["position"],
                      point=item["target"]["point"],
                      anchor_mm=item["target"]["anchor_mm"])
    values.update(texts)
    return rules.support_state_text(**values)


def _refresh(doc, item, schema, outcome):
    """Storage only. A refusal is listed: it does not cancel the update."""
    element = item["instance"]
    refusal = locked_reason(doc, element)
    # Writing into a group or another user's element could cancel everything.
    # A pinned support accepts it
    if refusal and refusal != LOCKED_PINNED:
        outcome["refresh_failed"].append((element.Id, refusal))
        return
    data = item["action"]["data"]
    try:
        placing._store(element, schema, rules.STATE_FIELD, _stored_text(
            item, {"mark": data["mark"], "comments": data["comments"]}))
        outcome["refreshed"].append(element.Id)
    except Exception as error:
        outcome["refresh_failed"].append((element.Id, u"{}".format(error)))


def update_supports(doc, plan):
    """Do what the plan of read_plan says. Needs an open transaction.

    Any problem raises an error: the caller must then cancel the transaction.
    Returns a dictionary:
    changed, added: lists of {id, pipe_id, rod_error_mm}
    removed: list of element ids
    marks: list of {id, pipe_id, mark}, every Mark written
    texts: ids of existing supports given new Mark or Comments
    refreshed: ids of supports whose stored data only was brought up to date
    workset_failed, phase_failed, text_failed, refresh_failed: lists of
    (support id, reason)
    """
    outcome = _nothing()

    # 1. Gather the work. The Marks are read before anything is deleted, so a
    # number freed by this run is not given again
    items, doomed = _gather(doc, plan)
    numbers = rules.MarkNumbers(placing.model_marks(doc))
    jobs = [item for item in items if item["geometry"]]

    # 2. Remove, then create the new ones
    for support_id in doomed:
        doc.Delete(support_id)
        outcome["removed"].append(support_id)
    for job in jobs:
        if job["new"]:
            if not job["symbol"].IsActive:
                job["symbol"].Activate()
                doc.Regenerate()
            job["instance"] = doc.Create.NewFamilyInstance(
                placing._xyz(job["target"]["point"]), job["symbol"],
                placing._level_of(doc, job["pipe"]),
                DB.Structure.StructuralType.NonStructural)
    doc.Regenerate()

    # 3. Move, turn and set
    for job in jobs:
        _set_up(doc, job)
        if job["new"]:
            instance = job["instance"]
            if doc.IsWorkshared:
                refusal = placing._copy_workset(job["pipe"], instance)
                if refusal:
                    outcome["workset_failed"].append((instance.Id, refusal))
            refusal = placing._copy_phase(job["pipe"], instance)
            if refusal:
                outcome["phase_failed"].append((instance.Id, refusal))
            placing._store(
                instance, placing._schema(
                    rules.SUPPORT_GUID, rules.SUPPORT_SCHEMA_NAME,
                    rules.SUPPORT_PIPE_FIELD),
                rules.SUPPORT_PIPE_FIELD, job["pipe"].UniqueId)
    doc.Regenerate()

    # 4. Measure every rod, correct it once, then check
    for job in jobs:
        top = placing.top_height(job["instance"])
        if top is not None:
            job["rod"] = rules.corrected_rod(
                job["rod"], job["target"]["anchor_mm"] - top)
            placing._set_rod(job["instance"], job["rod"])
    doc.Regenerate()
    for job in jobs:
        error = _check(job)
        outcome["added" if job["new"] else "changed"].append({
            "id": job["instance"].Id, "pipe_id": job["pipe_id"],
            "rod_error_mm": error})

    # 5. Mark and Comments, then remember the new state
    if items:
        schema = placing._schema(rules.STATE_GUID, rules.STATE_SCHEMA_NAME,
                                 rules.STATE_FIELD)
    for item in items:
        if item["only_storage"]:
            _refresh(doc, item, schema, outcome)
        else:
            texts = _write_texts(item, numbers, outcome)
            placing._store(item["instance"], schema, rules.STATE_FIELD,
                           _stored_text(item, texts))
    return outcome


# ---------------------------------------------------------------------------
# THE TRANSACTION (all or nothing)
# ---------------------------------------------------------------------------

def _nothing():
    return {"changed": [], "added": [], "removed": [], "marks": [],
            "texts": [], "refreshed": [], "workset_failed": [],
            "phase_failed": [], "text_failed": [], "refresh_failed": []}


def run_update(doc, plan):
    """Update in one transaction: everything, or nothing.

    Returns the dictionary of update_supports, with in addition: ok, message,
    errors, warnings (as for placing) and written (False when there was nothing
    to change: no transaction is then opened).
    """
    if not any(p["status"] == rules.UPDATE for p in plan["pipes"]):
        outcome = _nothing()
        outcome.update({"ok": True, "written": False, "message": u"",
                        "errors": [], "warnings": []})
        return outcome
    done, ok, message, failures = placing.run_in_transaction(
        doc, TRANSACTION_NAME, lambda: update_supports(doc, plan))
    outcome = done if ok else _nothing()
    outcome.update({
        "ok": ok, "written": ok, "message": message, "errors": failures.errors,
        "warnings": placing.warning_counts(failures)})
    return outcome
