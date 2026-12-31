# -*- coding: utf-8 -*-
"""Reads the pipes, the levels and the slabs of the model. Changes nothing.

Shared by the Supports and Update supports buttons. It loads no window library,
so it can be imported in a fresh engine.
"""
# Makes 1 / 2 give 0.5 on IronPython 2.7, as it does on Python 3
from __future__ import division

from pyrevit import DB

import support_rules as rules

MM_PER_FOOT = 304.8            # Revit stores every length in feet
NO_SYSTEM = u"(no system)"
NO_MATERIAL = u"(no material)"
REASON_UNREADABLE = u"Revit could not read this pipe"


# ---------------------------------------------------------------------------
# THE PIPES AND THE LEVELS
# ---------------------------------------------------------------------------

def element_of(doc, element, parameter):
    """The element a parameter points to, or None."""
    value = element.get_Parameter(parameter)
    if value is None:
        return None
    element_id = value.AsElementId()
    if element_id is None or element_id == DB.ElementId.InvalidElementId:
        return None
    return doc.GetElement(element_id)


def material_name(doc, pipe):
    """The material of the pipe. Without one, the name of its segment."""
    material = element_of(doc, pipe, DB.BuiltInParameter.RBS_PIPE_MATERIAL_PARAM)
    if material is not None:
        return material.Name
    segment = pipe.get_Parameter(DB.BuiltInParameter.RBS_PIPE_SEGMENT_PARAM)
    return (segment.AsValueString() if segment else None) or NO_MATERIAL


def system_name(doc, pipe):
    system = element_of(doc, pipe,
                        DB.BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM)
    if system is None:
        return NO_SYSTEM
    name = system.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
    return (name.AsString() if name else None) or system.Name


def millimetres(point):
    return (point.X * MM_PER_FOOT, point.Y * MM_PER_FOOT,
            point.Z * MM_PER_FOOT)


def length_of(element, parameter):
    """A length of an element in mm, or None when it has no value."""
    value = element.get_Parameter(parameter)
    if value is None or not value.HasValue:
        return None
    return value.AsDouble() * MM_PER_FOOT


def read_pipe(doc, pipe):
    """What the calculation needs to know about one pipe."""
    info = {"id": pipe.Id, "unique_id": pipe.UniqueId, "system": u"",
            "material_name": NO_MATERIAL,
            "start": None, "end": None, "diameter_mm": None,
            "outside_diameter_mm": None, "insulation_mm": None, "reason": u"",
            "system_name": u"", "system_type": u""}
    # One faulty pipe must not stop the preview
    try:
        info["system"] = system_name(doc, pipe)
        # For Mark and Comments: empty when the pipe has no system
        value = pipe.get_Parameter(DB.BuiltInParameter.RBS_SYSTEM_NAME_PARAM)
        name = (value.AsString() if value is not None else None) or u""
        info["system_name"] = name if name.strip() else u""
        if info["system"] != NO_SYSTEM:
            info["system_type"] = info["system"]
        info["material_name"] = material_name(doc, pipe)
        diameter = pipe.get_Parameter(
            DB.BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
        if diameter is not None and diameter.HasValue:
            info["diameter_mm"] = diameter.AsDouble() * MM_PER_FOOT
        # Exact values, not the "Overall Size" text that Revit rounds
        info["outside_diameter_mm"] = length_of(
            pipe, DB.BuiltInParameter.RBS_PIPE_OUTER_DIAMETER)
        info["insulation_mm"] = length_of(
            pipe, DB.BuiltInParameter.RBS_REFERENCE_INSULATION_THICKNESS)
        curve = getattr(pipe.Location, "Curve", None)
        if curve is not None and isinstance(curve, DB.Line) and curve.IsBound:
            info["start"] = millimetres(curve.GetEndPoint(0))
            info["end"] = millimetres(curve.GetEndPoint(1))
    except Exception as error:
        info["reason"] = u"{}: {}".format(REASON_UNREADABLE, error)
    return info


def read_levels(doc):
    """(name, height in mm) of each level, from the same origin as the pipes."""
    return [(level.Name, level.ProjectElevation * MM_PER_FOOT)
            for level in DB.FilteredElementCollector(doc).OfClass(DB.Level)]


# ---------------------------------------------------------------------------
# THE REAL SLABS (no changes)
# ---------------------------------------------------------------------------

def solids_of(geometry):
    """Every solid of a geometry, also inside instances."""
    for item in geometry:
        if isinstance(item, DB.Solid):
            if item.Volume > 0:
                yield item
        elif isinstance(item, DB.GeometryInstance):
            for solid in solids_of(item.GetInstanceGeometry()):
                yield solid


def host_box(element, transform):
    """((min x, y, z), (max x, y, z)) in this model, in feet, or None."""
    box = element.get_BoundingBox(None)
    if box is None:
        return None
    corners = [DB.XYZ(x, y, z)
               for x in (box.Min.X, box.Max.X)
               for y in (box.Min.Y, box.Max.Y)
               for z in (box.Min.Z, box.Max.Z)]
    # A floor of a link is moved to where the link sits
    if transform is not None:
        corners = [transform.OfPoint(c) for c in corners]
    xs = [c.X for c in corners]
    ys = [c.Y for c in corners]
    zs = [c.Z for c in corners]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


class Floors(object):
    """The floors of the model and of the loaded links."""

    def __init__(self, doc):
        self.items = []       # [floor, link transform, box, solids, file]
        self.unloaded = []       # names of the links that were not read
        self.unreadable = set()  # floors that could not be read
        self.add(doc, None, rules.THIS_MODEL)
        for link in (DB.FilteredElementCollector(doc)
                     .OfClass(DB.RevitLinkInstance)):
            linked = link.GetLinkDocument()
            # The file name, without the number of this copy of the link
            name = rules.short_link_name(link.Name)
            if linked is None:
                if name not in self.unloaded:
                    self.unloaded.append(name)
            else:
                self.add(linked, link.GetTotalTransform(), name)

    def add(self, doc, transform, source):
        for floor in (DB.FilteredElementCollector(doc)
                      .OfCategory(DB.BuiltInCategory.OST_Floors)
                      .WhereElementIsNotElementType()):
            try:
                box = host_box(floor, transform)
            except Exception:
                self.unreadable.add((id(floor), u"{}".format(floor.Id)))
                continue
            if box is not None:
                self.items.append([floor, transform, box, None, source])

    def solids(self, item):
        """The solids of one floor, read once and kept."""
        floor, transform, box, solids = item[:4]
        if solids is None:
            item[3] = []      # a floor that fails is not tried again
            solids = list(solids_of(floor.get_Geometry(DB.Options())))
            if transform is not None:
                solids = [DB.SolidUtils.CreateTransformed(s, transform)
                          for s in solids]
            item[3] = solids
        return solids

    def underside(self, x_mm, y_mm, z_mm):
        """(underside in mm, file) of the slab above the point, or None."""
        x, y, z = x_mm / MM_PER_FOOT, y_mm / MM_PER_FOOT, z_mm / MM_PER_FOOT
        segments = []
        for item in self.items:
            low, high = item[2]
            # Quick test first: is the point under this floor at all?
            if not (low[0] <= x <= high[0] and low[1] <= y <= high[1]
                    and high[2] > z):
                continue
            try:
                # A vertical line through the whole floor, one foot beyond
                line = DB.Line.CreateBound(
                    DB.XYZ(x, y, min(low[2], z) - 1.0),
                    DB.XYZ(x, y, high[2] + 1.0))
                for solid in self.solids(item):
                    found = solid.IntersectWithCurve(
                        line, DB.SolidCurveIntersectionOptions())
                    for index in range(found.SegmentCount):
                        part = found.GetCurveSegment(index)
                        ends = [part.GetEndPoint(i).Z * MM_PER_FOOT
                                for i in (0, 1)]
                        segments.append((min(ends), max(ends), item[4]))
            except Exception:
                self.unreadable.add((id(item[0]), u"{}".format(item[0].Id)))
        return rules.pick_underside(segments, z_mm)
