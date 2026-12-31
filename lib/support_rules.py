# -*- coding: utf-8 -*-
"""Support rules for pipe hangers: spacing, rods, positions and anchors.

This module never touches Revit: it only handles numbers and names, so it can
be tested without opening a model. All lengths are in millimetres.

The default values are the project owner's decision, taken from the
Vancouver Building By-law 2019, article 2.3.4.5. TO BE CONFIRMED: the Quebec
values. This is a design aid, not proof of code compliance. Extra supports at
joints, branch ends and changes of direction are not placed.

Pipe sizes are NOMINAL diameters, not outside diameters. A 6 in. pipe is 152.4
in an imperial model and 150 (DN150) in a metric one, so large steel starts at
150 to cover both.
"""
# Makes 1 / 2 give 0.5 on IronPython 2.7, as it does on Python 3
from __future__ import division

import json
import math
import re
import unicodedata

# ---------------------------------------------------------------------------
# SETTINGS: default values, which the user may change
# ---------------------------------------------------------------------------

INCH_MM = 25.4

# Maximum spacing between two supports
# This size and over is "large" steel. 150 is DN150, the metric 6 in. pipe
STEEL_LARGE_FROM_MM = 150.0
STEEL_SMALL_SPACING_MM = 2500.0
STEEL_LARGE_SPACING_MM = 3750.0
COPPER_HARD_SMALL_UP_TO_MM = 1 * INCH_MM  # this size and under is "small"
COPPER_HARD_SMALL_SPACING_MM = 2500.0
COPPER_HARD_LARGE_SPACING_MM = 3000.0
COPPER_SOFT_SPACING_MM = 2500.0
CAST_IRON_SPACING_MM = 3000.0
CAST_IRON_SHORT_SPACING_MM = 1000.0     # short pieces with mechanical joints
ABS_PVC_SPACING_MM = 1200.0
CPVC_SPACING_MM = 1000.0
PEX_SPACING_MM = 800.0

# Hanger rod diameter. The families build a wrong shape with any other size
# than these exact inch ones (issue 21). Label and exact millimetres.
ROD_SIZES = [
    (u"1/4 in.", 6.35),
    (u"3/8 in.", 9.525),
    (u"1/2 in.", 12.7),
    (u"5/8 in.", 15.875),
]
ROD_SMALL_UP_TO_MM = 2 * INCH_MM
ROD_MEDIUM_UP_TO_MM = 4 * INCH_MM
# Defaults of the project owner. TO BE CONFIRMED for Quebec: that 1/2 in.
# (12.7 mm) satisfies the 13 mm of the code.
ROD_SMALL_MM = 6.35
ROD_MEDIUM_MM = 9.525
ROD_LARGE_MM = 12.7
# The three settings that must be one of the sizes above
_ROD_SETTINGS = ["rod_small_mm", "rod_medium_mm", "rod_large_mm"]

# Placing
END_DISTANCE_MM = 300.0     # from each pipe end to the nearest support
# Supports closer than this are replaced by one in the middle. A choice of the
# project owner, not a code value. 0 means no minimum.
MINIMUM_GAP_MM = 300.0
MINIMUM_LENGTH_MM = 300.0   # shorter pipes are skipped
MAXIMUM_SLOPE_PERCENT = 10.0  # steeper pipes are skipped
# Highest anchor above the pipe axis. A choice of the project owner, not a code
# value: such a pipe is usually fixed to a wall or to the floor instead.
MAXIMUM_HEIGHT_MM = 1500.0

# Very small margins that absorb computer rounding (unit conversions). They are
# far too small to change anything on a real pipe.
LENGTH_MARGIN_MM = 0.001    # 9000.0000001 mm is the same as 9000 mm
SLOPE_NOISE_PERCENT = 0.000001

# Results
OK = "ok"
ASK = "ask"          # the tool must ask the user: nothing is guessed
SKIPPED = "skipped"

REASON_TOO_SHORT = u"Pipe shorter than the minimum length"
REASON_TOO_STEEP = u"Pipe steeper than the maximum slope"

# Why a support has no anchor point
REASON_NO_LEVEL_ABOVE = u"No level above the pipe"
REASON_NO_THICKNESS = u"Slab thickness missing or invalid"
REASON_IN_SLAB = u"Pipe inside or above the slab"
REASON_TOO_CLOSE = u"Anchor too close to the pipe for the smallest rod"
REASON_TOO_FAR = u"Anchor too far above the pipe: fix it to a wall or the floor?"
# The whole pipe: the limit leaves no room for the smallest support
REASON_LIMIT_TOO_LOW = (u"Maximum height is lower than this family needs for "
                        u"this size")

# File of a slab that belongs to the open model
THIS_MODEL = u"this model"

# How the anchor was found
METHOD_SLAB = "slab"      # underside of a real slab found above
METHOD_LEVEL = "level"    # first level above, minus the slab thickness

REASON_SIZE_NOT_LISTED = u"Pipe size not in the table of nominal sizes"

# Metric nominal size (DN, in mm) and the same nominal size in inches. The
# support families only know the exact inch sizes.
NOMINAL_SIZES = [
    (15, 0.5), (20, 0.75), (25, 1.0), (32, 1.25), (40, 1.5), (50, 2.0),
    (65, 2.5), (80, 3.0), (100, 4.0), (125, 5.0), (150, 6.0), (200, 8.0),
]

# Materials of the table
STEEL = "steel"
COPPER = "copper"              # copper whose temper is not known
COPPER_HARD = "copper_hard"
COPPER_SOFT = "copper_soft"
CAST_IRON = "cast_iron"
ABS_PVC = "abs_pvc"
CPVC = "cpvc"
PEX = "pex"

MATERIAL_LABELS = {
    STEEL: u"Steel", COPPER: u"Copper, temper unknown",
    COPPER_HARD: u"Copper, hard temper", COPPER_SOFT: u"Copper, soft temper",
    CAST_IRON: u"Cast iron", ABS_PVC: u"ABS or PVC", CPVC: u"CPVC",
    PEX: u"PEX",
}
# What the user can choose from when the tool asks
MATERIAL_CHOICES = [STEEL, COPPER_HARD, COPPER_SOFT, CAST_IRON, ABS_PVC, CPVC,
                    PEX]

# Setting name, default, name shown to the user, and whether 0 is allowed
_SETTINGS = [
    ("steel_large_from_mm", STEEL_LARGE_FROM_MM,
     u"Steel: large from size (mm)", False),
    ("steel_small_spacing_mm", STEEL_SMALL_SPACING_MM,
     u"Steel, small: maximum spacing (mm)", False),
    ("steel_large_spacing_mm", STEEL_LARGE_SPACING_MM,
     u"Steel, large: maximum spacing (mm)", False),
    ("copper_hard_small_up_to_mm", COPPER_HARD_SMALL_UP_TO_MM,
     u"Hard copper: small up to size (mm)", False),
    ("copper_hard_small_spacing_mm", COPPER_HARD_SMALL_SPACING_MM,
     u"Hard copper, small: maximum spacing (mm)", False),
    ("copper_hard_large_spacing_mm", COPPER_HARD_LARGE_SPACING_MM,
     u"Hard copper, large: maximum spacing (mm)", False),
    ("copper_soft_spacing_mm", COPPER_SOFT_SPACING_MM,
     u"Soft copper: maximum spacing (mm)", False),
    ("cast_iron_spacing_mm", CAST_IRON_SPACING_MM,
     u"Cast iron: maximum spacing (mm)", False),
    ("cast_iron_short_spacing_mm", CAST_IRON_SHORT_SPACING_MM,
     u"Cast iron, short pieces: maximum spacing (mm)", False),
    ("abs_pvc_spacing_mm", ABS_PVC_SPACING_MM,
     u"ABS or PVC: maximum spacing (mm)", False),
    ("cpvc_spacing_mm", CPVC_SPACING_MM, u"CPVC: maximum spacing (mm)", False),
    ("pex_spacing_mm", PEX_SPACING_MM, u"PEX: maximum spacing (mm)", False),
    ("rod_small_up_to_mm", ROD_SMALL_UP_TO_MM,
     u"Small rod up to pipe size (mm)", False),
    ("rod_medium_up_to_mm", ROD_MEDIUM_UP_TO_MM,
     u"Medium rod up to pipe size (mm)", False),
    ("rod_small_mm", ROD_SMALL_MM, u"Small rod diameter (mm)", False),
    ("rod_medium_mm", ROD_MEDIUM_MM, u"Medium rod diameter (mm)", False),
    ("rod_large_mm", ROD_LARGE_MM, u"Large rod diameter (mm)", False),
    ("end_distance_mm", END_DISTANCE_MM,
     u"Distance from each pipe end (mm)", True),
    ("minimum_gap_mm", MINIMUM_GAP_MM,
     u"Minimum gap between supports (mm)", True),
    ("minimum_length_mm", MINIMUM_LENGTH_MM, u"Minimum pipe length (mm)",
     True),
    ("maximum_slope_percent", MAXIMUM_SLOPE_PERCENT, u"Maximum slope (%)",
     True),
    ("maximum_height_mm", MAXIMUM_HEIGHT_MM,
     u"Maximum height from pipe axis to anchor (mm)", False),
]


class SupportSettings(object):
    """The editable settings.

    Every SupportSettings() is a new object: changing it never changes the
    defaults above. A value may be a number or typed text such as u"1,5".
    """

    def __init__(self, **changes):
        for name, default, label, zero_allowed in _SETTINGS:
            setattr(self, name, changes.pop(name, default))
        # A misspelt setting must not be ignored silently
        if changes:
            raise TypeError("Unknown setting: " + ", ".join(sorted(changes)))


# ---------------------------------------------------------------------------
# SETTINGS CHECK
# ---------------------------------------------------------------------------

def _to_number(value):
    """The value as a number, or None when it is not a usable number."""
    if value is None or isinstance(value, bool):
        return None
    # Typed text may use a comma as the decimal separator
    if hasattr(value, "replace"):
        value = value.replace(u",", u".")
    try:
        number = float(value)
    # AttributeError: what IronPython 2.7 raises for a list, for example
    except (TypeError, ValueError, OverflowError, AttributeError):
        return None
    # "nan" and "inf" are accepted by float() but mean nothing here
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _rod_size(value):
    """(label, exact mm) of an accepted rod size, or None."""
    number = _to_number(value)
    if number is not None:
        for label, size in ROD_SIZES:
            if abs(number - size) <= LENGTH_MARGIN_MM:
                return label, size
    return None


def rod_label(value_mm):
    """The inch label of a rod diameter, empty when it is not accepted."""
    found = _rod_size(value_mm)
    return found[0] if found else u""


def _read_settings(settings):
    """Return (numbers, messages). 'messages' is empty when all is well."""
    numbers = {}
    messages = []
    for name, default, label, zero_allowed in _SETTINGS:
        value = getattr(settings, name)
        number = _to_number(value)
        if number is None:
            messages.append(u"{}: '{}' is not a number.".format(label, value))
        elif number < 0:
            messages.append(u"{}: the value cannot be negative.".format(label))
        elif number == 0 and not zero_allowed:
            messages.append(u"{}: the value must be above zero.".format(label))
        elif name in _ROD_SETTINGS:
            found = _rod_size(number)
            if found is None:
                # {:g}: IronPython 3.4 would show 6.35 as 6.3499999999999996
                sizes = u", ".join(u"{} ({:g} mm)".format(*size)
                                   for size in ROD_SIZES)
                messages.append(u"{}: {:g} mm is not an accepted rod size. "
                                u"Choose one of: {}.".format(label, number,
                                                             sizes))
            else:
                numbers[name] = found[1]      # the exact value
        else:
            numbers[name] = number
    # The two rod size limits must be in order
    small = numbers.get("rod_small_up_to_mm")
    medium = numbers.get("rod_medium_up_to_mm")
    if small is not None and medium is not None and small > medium:
        messages.append(u"Small rod up to pipe size (mm) cannot be larger "
                        u"than: Medium rod up to pipe size (mm).")
    return numbers, messages


def validate_settings(settings):
    """List of messages in English. An empty list means the settings are valid."""
    return _read_settings(settings)[1]


def checked_numbers(settings=None):
    """The settings as numbers. Stops with the messages if one is wrong."""
    if settings is None:
        settings = SupportSettings()
    numbers, messages = _read_settings(settings)
    if messages:
        raise ValueError(u"\n".join(messages))
    return numbers


# ---------------------------------------------------------------------------
# MATERIAL FROM A REVIT NAME
# ---------------------------------------------------------------------------

# Spellings of several words, rewritten as one word (capitals, no accents)
_PHRASES = [
    (u"PE X", u"PEX"), (u"POLYETHYLENE RETICULE", u"PEX"),
    (u"PVC C", u"CPVC"), (u"C PVC", u"CPVC"), (u"CHLORINATED PVC", u"CPVC"),
    (u"PVC CHLORE", u"CPVC"), (u"PVC SURCHLORE", u"CPVC"),
    (u"CAST IRON", u"FONTE"),
]
# Whole words that name a material of the table, in English and French
_MATERIAL_WORDS = {
    u"STEEL": STEEL, u"ACIER": STEEL,
    u"COPPER": COPPER, u"CUIVRE": COPPER,
    u"FONTE": CAST_IRON,
    u"ABS": ABS_PVC, u"PVC": ABS_PVC, u"UPVC": ABS_PVC,
    u"CPVC": CPVC, u"PVCC": CPVC,
    u"PEX": PEX,
}
# Words showing another or a mixed material: the tool asks
_DOUBT_WORDS = [
    u"STAINLESS", u"INOX", u"INOXYDABLE", u"DUCTILE", u"NICKEL", u"AL", u"ALU",
    u"ALUMINIUM", u"ALUMINUM", u"COMPOSITE", u"MULTICOUCHE", u"MULTILAYER",
    u"PE", u"HDPE", u"PEHD", u"PP", u"PPR", u"GLASS", u"VERRE", u"CONCRETE",
    u"BETON",
]
_HARD_WORDS = [u"HARD", u"RIGID", u"RIGIDE", u"DRAWN", u"DUR", u"ECROUI"]
_SOFT_WORDS = [u"SOFT", u"ANNEALED", u"SOUPLE", u"MOU", u"RECUIT"]


def _words(name):
    """The words of a name, in capitals and without accents."""
    # Splits an accented letter into the letter and its accent, then drops it
    text = unicodedata.normalize("NFKD", u"" + (name or u""))
    text = u"".join(c for c in text if not unicodedata.combining(c)).upper()
    text = u" " + u" ".join(w for w in re.split(u"[^A-Z0-9]+", text) if w) + u" "
    for phrase, word in _PHRASES:
        text = text.replace(u" " + phrase + u" ", u" " + word + u" ")
    return text.split()


def _choices(keys):
    """(key, label) pairs shown to the user."""
    return [(key, MATERIAL_LABELS[key]) for key in keys]


def recognise_material(name):
    """The material named in a Revit name.

    Returns a dictionary: status (OK or ASK), material (a key, or None),
    question and choices (empty when status is OK).
    COPPER means copper whose temper the name does not say.
    """
    words = _words(name)
    found = set(_MATERIAL_WORDS[w] for w in words if w in _MATERIAL_WORDS)
    doubt = any(w in _DOUBT_WORDS for w in words)

    # Only one material and nothing that contradicts it
    if len(found) == 1 and not doubt:
        material = found.pop()
        if material == COPPER:
            hard = any(w in _HARD_WORDS for w in words)
            soft = any(w in _SOFT_WORDS for w in words)
            # Both or neither: the temper stays unknown
            if hard and not soft:
                material = COPPER_HARD
            elif soft and not hard:
                material = COPPER_SOFT
        return {"status": OK, "material": material, "question": u"",
                "choices": []}
    return {"status": ASK, "material": None,
            "question": u"The material '{}' is not clearly recognised. "
                        u"Which material is it?".format(name or u""),
            "choices": _choices(MATERIAL_CHOICES)}


# ---------------------------------------------------------------------------
# MAXIMUM SPACING AND ROD DIAMETER
# ---------------------------------------------------------------------------

def _known_size(size_mm):
    """The size as a number above zero, or None."""
    size = _to_number(size_mm)
    return size if size is not None and size > 0 else None


def _spacing(material, size, numbers, short_pieces):
    """Spacing for a material of the table. None when the size is needed."""
    if material == STEEL:
        if size is None:
            return None
        if size >= numbers["steel_large_from_mm"] - LENGTH_MARGIN_MM:
            return numbers["steel_large_spacing_mm"]
        return numbers["steel_small_spacing_mm"]
    if material == COPPER_HARD:
        if size is None:
            return None
        if size <= numbers["copper_hard_small_up_to_mm"] + LENGTH_MARGIN_MM:
            return numbers["copper_hard_small_spacing_mm"]
        return numbers["copper_hard_large_spacing_mm"]
    if material == CAST_IRON and short_pieces:
        return numbers["cast_iron_short_spacing_mm"]
    # The other materials have one value whatever the size
    return numbers[{COPPER_SOFT: "copper_soft_spacing_mm",
                    CAST_IRON: "cast_iron_spacing_mm",
                    ABS_PVC: "abs_pvc_spacing_mm",
                    CPVC: "cpvc_spacing_mm",
                    PEX: "pex_spacing_mm"}[material]]


def max_spacing(material, size_mm, settings=None, short_pieces=False):
    """Maximum spacing between supports for a material key and nominal size.

    short_pieces: True for short cast iron pieces with mechanical joints. The
    tool cannot tell this from a size, so the user says it.

    Returns a dictionary: status (OK or ASK), spacing_mm (None when ASK),
    question, choices, and note (a reminder to show, often empty).
    """
    numbers = checked_numbers(settings)
    size = _known_size(size_mm)

    def answer(spacing, question=u"", choices=(), note=u""):
        return {"status": ASK if spacing is None else OK,
                "spacing_mm": spacing, "question": question,
                "choices": _choices(choices), "note": note}

    if material not in MATERIAL_LABELS:
        return answer(None, u"Which material is this pipe?", MATERIAL_CHOICES)

    if material == COPPER:
        # Answered only when the temper makes no difference
        hard = _spacing(COPPER_HARD, size, numbers, short_pieces)
        soft = _spacing(COPPER_SOFT, size, numbers, short_pieces)
        if hard == soft:
            return answer(soft)
        return answer(None, u"Is this copper hard or soft temper?",
                      [COPPER_HARD, COPPER_SOFT])

    spacing = _spacing(material, size, numbers, short_pieces)
    if spacing is None:
        return answer(None, u"What is the nominal diameter of this pipe?")
    note = u""
    if material == CAST_IRON and not short_pieces:
        note = (u"Short cast iron pieces with mechanical joints need a closer "
                u"spacing: check them.")
    return answer(spacing, note=note)


def rod_diameter(size_mm, settings=None):
    """Minimum hanger rod diameter for a nominal pipe size.

    Returns a dictionary: status (OK or ASK), rod_mm (None when ASK), question.
    """
    numbers = checked_numbers(settings)
    size = _known_size(size_mm)
    if size is None:
        return {"status": ASK, "rod_mm": None,
                "question": u"What is the nominal diameter of this pipe?"}
    # A size exactly at a limit takes the smaller row ("up to")
    if size <= numbers["rod_small_up_to_mm"] + LENGTH_MARGIN_MM:
        rod = numbers["rod_small_mm"]
    elif size <= numbers["rod_medium_up_to_mm"] + LENGTH_MARGIN_MM:
        rod = numbers["rod_medium_mm"]
    else:
        rod = numbers["rod_large_mm"]
    return {"status": OK, "rod_mm": rod, "question": u""}


# ---------------------------------------------------------------------------
# WHICH PIPES ARE SKIPPED, AND WHERE THE SUPPORTS GO
# ---------------------------------------------------------------------------

def check_pipe(start, end, settings=None):
    """Can this pipe receive supports? start and end are (x, y, z) in mm.

    Returns a dictionary: status (OK or SKIPPED), length_mm, slope_percent
    (None for a vertical pipe) and reason (empty when OK).
    """
    numbers = checked_numbers(settings)
    horizontal = math.hypot(end[0] - start[0], end[1] - start[1])
    vertical = abs(end[2] - start[2])
    length = math.hypot(horizontal, vertical)
    # No division when the pipe is vertical
    slope = None
    if horizontal > LENGTH_MARGIN_MM:
        slope = 100.0 * vertical / horizontal

    reason = u""
    if length < numbers["minimum_length_mm"] - LENGTH_MARGIN_MM:
        reason = REASON_TOO_SHORT
    elif (slope is None
          or slope > numbers["maximum_slope_percent"] + SLOPE_NOISE_PERCENT):
        reason = REASON_TOO_STEEP
    return {"status": SKIPPED if reason else OK, "length_mm": length,
            "slope_percent": slope, "reason": reason}


def support_positions(length_mm, max_spacing_mm, settings=None):
    """Distances of the supports from the start of the pipe, sorted.

    The supports are evenly spaced, never further apart than the maximum, and
    never further than the maximum from a pipe end. Supports closer than the
    minimum gap become one in the middle, unless that breaks the maximum.
    """
    numbers = checked_numbers(settings)
    length = _to_number(length_mm)
    maximum = _to_number(max_spacing_mm)
    if length is None or length <= 0:
        raise ValueError(u"The pipe length must be a number above zero.")
    if maximum is None or maximum <= 0:
        raise ValueError(u"The maximum spacing must be a number above zero.")

    # An end distance longer than the maximum spacing would leave a gap
    end = min(numbers["end_distance_mm"], maximum)

    # Short pipe: one support in the middle
    if length <= 2 * end + LENGTH_MARGIN_MM:
        return [length / 2]

    # Smallest number of equal intervals that respects the maximum. The margin
    # stops a rounding leftover from adding one more support.
    usable = length - 2 * end
    intervals = max(1, int(math.ceil((usable - LENGTH_MARGIN_MM) / maximum)))
    step = usable / intervals

    # Supports too close together: one in the middle is enough, but only if it
    # is within the maximum spacing of both ends. The maximum always wins.
    too_close = step < numbers["minimum_gap_mm"] - LENGTH_MARGIN_MM
    if too_close and length / 2 <= maximum + LENGTH_MARGIN_MM:
        return [length / 2]

    positions = [end + index * step for index in range(intervals)]
    # The last one is computed from the far end, so it is exact
    positions.append(length - end)
    return positions


# ---------------------------------------------------------------------------
# NOMINAL SIZE IN INCHES, FOR THE SUPPORT FAMILIES
# ---------------------------------------------------------------------------

def nominal_inch_size(size_mm):
    """The exact inch size of a metric or inch nominal pipe size.

    Returns a dictionary: status (OK or SKIPPED), size_mm (inches x 25.4),
    inches, and reason (empty when OK). Never takes the nearest size.
    """
    size = _to_number(size_mm)
    if size is not None:
        for metric, inches in NOMINAL_SIZES:
            exact = inches * INCH_MM
            # Either the metric name or the inch size, within rounding noise
            if (abs(size - metric) <= LENGTH_MARGIN_MM
                    or abs(size - exact) <= LENGTH_MARGIN_MM):
                return {"status": OK, "size_mm": exact, "inches": inches,
                        "reason": u""}
    return {"status": SKIPPED, "size_mm": None, "inches": None,
            "reason": REASON_SIZE_NOT_LISTED}


# ---------------------------------------------------------------------------
# ANCHOR HEIGHT UNDER THE SLAB
# ---------------------------------------------------------------------------

def validate_slab_thickness(value):
    """List of messages in English. An empty list means the value is valid.

    There is no default thickness: the tool never guesses it.
    """
    label = u"Slab thickness (mm)"
    # Nothing typed, or only spaces
    if value is None or (hasattr(value, "strip") and not value.strip()):
        return [label + u": enter a value. There is no default."]
    number = _to_number(value)
    if number is None:
        return [u"{}: '{}' is not a number.".format(label, value)]
    if number <= 0:
        return [label + u": the value must be above zero."]
    return []


def _height(value, what):
    """A height as a number. Stops when it is not one: that is a tool error."""
    number = _to_number(value)
    if number is None:
        raise ValueError(u"{}: '{}' is not a number.".format(what, value))
    return number


def anchor_height(axis_mm, levels, slab_thickness_mm, minimum_above_mm,
                  slab_underside_mm=None,
                  maximum_above_mm=MAXIMUM_HEIGHT_MM):
    """Where the rod of ONE support is anchored.

    All heights are absolute, in mm, from the same reference. A sloped pipe has
    a different axis height at each support, so call this once per support.

    axis_mm: height of the pipe axis at the support
    levels: list of (name, elevation), in any order
    slab_thickness_mm: thickness set for the project, only used with levels
    minimum_above_mm: smallest height above the axis that the family and pipe
        size accept
    slab_underside_mm: underside of a real slab found above, or None
    maximum_above_mm: highest anchor accepted above the axis

    Returns a dictionary: status (OK or SKIPPED), anchor_mm and above_axis_mm
    (None when SKIPPED), method (METHOD_SLAB, METHOD_LEVEL or empty),
    level_name (empty when no level was used) and reason (empty when OK).
    """
    axis = _height(axis_mm, u"Pipe axis height")
    minimum = _height(minimum_above_mm, u"Smallest height above the axis")
    if minimum < 0:
        raise ValueError(u"Smallest height above the axis: the value cannot "
                         u"be negative.")
    maximum = _height(maximum_above_mm, u"Maximum height above the axis")
    if maximum <= 0:
        raise ValueError(u"Maximum height above the axis: the value must be "
                         u"above zero.")

    def skipped(reason, method="", level_name=u""):
        return {"status": SKIPPED, "anchor_mm": None, "above_axis_mm": None,
                "method": method, "level_name": level_name, "reason": reason}

    # 1. A real slab always wins: levels and thickness are then not used
    level_name = u""
    if slab_underside_mm is not None:
        method = METHOD_SLAB
        anchor = _height(slab_underside_mm, u"Slab underside height")
    else:
        # 2. The first level above the pipe. A level at the height of the
        # pipe, or a rounding leftover above it, is not "above".
        above = []
        for name, elevation in levels:
            height = _height(elevation, u"Level elevation")
            if height > axis + LENGTH_MARGIN_MM:
                above.append((height, name))
        if not above:
            return skipped(REASON_NO_LEVEL_ABOVE)
        height, level_name = min(above)
        method = METHOD_LEVEL
        if validate_slab_thickness(slab_thickness_mm):
            return skipped(REASON_NO_THICKNESS, method, level_name)
        anchor = height - _to_number(slab_thickness_mm)

    # The pipe reaches the slab: never move on to a higher level instead
    if anchor <= axis + LENGTH_MARGIN_MM:
        return skipped(REASON_IN_SLAB, method, level_name)
    if anchor - axis < minimum - LENGTH_MARGIN_MM:
        return skipped(REASON_TOO_CLOSE, method, level_name)
    if anchor - axis > maximum + LENGTH_MARGIN_MM:
        return skipped(REASON_TOO_FAR, method, level_name)
    return {"status": OK, "anchor_mm": anchor, "above_axis_mm": anchor - axis,
            "method": method, "level_name": level_name, "reason": u""}


# ---------------------------------------------------------------------------
# VALUES TYPED IN THE WINDOW
# ---------------------------------------------------------------------------

def check_typed(label, text):
    """Message when a typed number could be read two ways, else empty.

    u"1,200" is twelve hundred for one reader and 1.2 for another.
    """
    if re.search(u",\\d{3}(?!\\d)", u"" + text):
        return (u"{}: '{}' is ambiguous. Type it without a thousands "
                u"separator, or use a point for decimals.".format(label, text))
    return u""


# ---------------------------------------------------------------------------
# THE SAVED SLAB THICKNESS
# ---------------------------------------------------------------------------

# Where the thickness is kept in the model (Extensible Storage on the Project
# Information). The same constants must be used to write it: never change them.
STORAGE_GUID = "7b0e6c1a-3f52-4d8b-9a64-2c5e81d4f3a7"
# The KYN_ names must never change: models already hold data stored under them
STORAGE_SCHEMA_NAME = "KYN_Supports"
# Kept as text, in mm, so no unit setting of the model can change it
STORAGE_THICKNESS_FIELD = "SlabThicknessMm"

# What each placed support remembers: the UniqueId of its pipe, as text. It is
# how a second run knows that a pipe already has supports. Never change these.
SUPPORT_GUID = "c41a9d27-6e58-4b13-8f0c-7a92e5b3d164"
SUPPORT_SCHEMA_NAME = "KYN_SupportPipe"
SUPPORT_PIPE_FIELD = "PipeUniqueId"


def stored_thickness(value):
    """The slab thickness as it is kept in the model, for example u"200.5"."""
    return u"{:.10g}".format(_to_number(value))


def already_placed_reason(count):
    return u"Already has {} support(s) placed by this tool".format(count)


# ---------------------------------------------------------------------------
# PLACING: NUMBERS USED WHEN THE SUPPORTS ARE CREATED
# ---------------------------------------------------------------------------

# The rod parameter of the families is reliable from this length (issue 25)
SHORTEST_ROD_MM = 25.0
# A rod whose top is further than this from the anchor is reported
ROD_TOLERANCE_MM = 5.0


def first_rod(above_axis_mm, smallest_height_mm):
    """First rod length to try. The smallest height is the one of a 25 mm rod,
    and the top then moves exactly with the rod."""
    return max(SHORTEST_ROD_MM,
               above_axis_mm - smallest_height_mm + SHORTEST_ROD_MM)


def corrected_rod(rod_mm, missing_mm):
    """The rod after adding what was missing below the anchor."""
    return max(SHORTEST_ROD_MM, rod_mm + missing_mm)


def rod_is_off(error_mm):
    """True when the rod was not measured, or misses the anchor."""
    return error_mm is None or abs(error_mm) > ROD_TOLERANCE_MM + LENGTH_MARGIN_MM


def rod_must_go(error_mm):
    """True when a placed support may not stay: its rod could not be measured,
    or its top is above the anchor, which means inside the slab. error_mm is
    the height of the top minus the height of the anchor."""
    return error_mm is None or error_mm > ROD_TOLERANCE_MM + LENGTH_MARGIN_MM


def pipe_angle(start, end):
    """Turn (radians) about the vertical axis so the support straddles the pipe.

    At 0 the wide side of the families lies along X, so such a support suits a
    pipe along Y (measured in Revit 2026). The wide side must be across the
    pipe: the pipe direction minus a quarter turn. Only the direction in plan
    counts, so a slope changes nothing.
    """
    angle = math.atan2(end[1] - start[1], end[0] - start[0]) - math.pi / 2
    # A support is symmetrical: stay in (-90, 90] degrees, no needless half turn
    while angle <= -math.pi / 2:
        angle += math.pi
    while angle > math.pi / 2:
        angle -= math.pi
    return angle


def placing_plan(results):
    """What the confirmation says: supports to place, pipes concerned, supports
    left out for lack of an anchor, and pipes skipped entirely."""
    totals = pipe_totals(results)
    return {"supports": totals["with_anchor"],
            "pipes": len([r for r in results if r["with_anchor"]]),
            "left_out": totals["without_anchor"],
            "skipped": totals["skipped"]}


# ---------------------------------------------------------------------------
# THE KNOWN SUPPORT FAMILIES
# ---------------------------------------------------------------------------

# Hanger sizes of the families: metric name (DN), inches, and the opening of
# the hanger in mm (the largest outside diameter it goes around). Measured in
# issue 29. These are NOT the pipe sizes: see NOMINAL_SIZES.
HANGER_SIZES = [
    (15, 0.5, 21.3), (20, 0.75, 26.7), (25, 1.0, 33.4), (32, 1.25, 42.2),
    (40, 1.5, 48.3), (50, 2.0, 60.3), (65, 2.5, 73.0), (80, 3.0, 88.9),
    (90, 3.5, 101.6), (100, 4.0, 114.3), (125, 5.0, 141.3), (150, 6.0, 168.3),
    (200, 8.0, 219.1), (250, 10.0, 273.1), (300, 12.0, 323.9),
]

# Family name, then for each HANGER size (DN) the family has: the smallest
# height of the top of the support above the pipe axis, in mm, with a 25 mm rod
# (measured in issues 25 and 29, rounded up to the next mm).
FAMILIES = [
    (u"Anvil CS Fig-260 Adj Clevis Hanger Galv Finish",
     {15: 81, 20: 76, 25: 84, 32: 85, 40: 96, 50: 109, 65: 129, 80: 146,
      90: 154, 100: 167, 125: 192, 150: 202, 200: 238, 250: 276, 300: 319}),
    (u"cooper b_line fig b3100 std clevis hanger",
     {15: 70, 20: 76, 25: 82, 32: 93, 40: 103, 50: 109, 65: 125, 80: 146,
      90: 159, 100: 165, 125: 181, 150: 202, 200: 240, 250: 273, 300: 308}),
    (u"anvil cs fig 69 adj swivel ring galv finish",
     {15: 79, 20: 77, 25: 73, 32: 76, 40: 79, 50: 93, 65: 105, 80: 111,
      100: 135, 125: 152, 150: 186, 200: 227}),
    (u"asc cs ct-65 light duty adjustable clevis hanger",
     {15: 63, 20: 68, 25: 73, 32: 80, 40: 89, 50: 110, 65: 123, 80: 139,
      100: 152}),
    (u"Anvil CS Fig 65 Light Duty Adj Clevis Hanger Plain Finish",
     {15: 68, 20: 73, 25: 80, 32: 89, 40: 96, 50: 110, 65: 123, 80: 139,
      90: 152, 100: 166}),
    (u"bibby cs steel support hanger",
     {50: 119, 80: 133, 100: 133, 125: 183, 150: 221}),
]

# Words that show a loaded family is some kind of support
_SUPPORT_WORDS = [u"hanger", u"support", u"clevis"]
_STRUT_WORDS = [u"strut", u"unistrut"]
REASON_FAMILY_STRUT = u"Double-rod strut hanger: not in this version"
REASON_FAMILY_UNKNOWN = u"Not one of the tested families"


def _plain_name(name):
    """A family name without capitals, double spaces or a copy number."""
    text = u" ".join((u"" + name).lower().split())
    # Copies are called "name 2", "name2" or "name (2)"
    return re.sub(u"\\s*(\\(\\d+\\)|\\d+)$", u"", text)


def family_sizes(name):
    """{hanger DN: smallest height above the axis} of a known family, else
    None."""
    wanted = _plain_name(name)
    for known, sizes in FAMILIES:
        if _plain_name(known) == wanted:
            return sizes
    return None


def sort_families(names):
    """(usable, rejected) among the names of the loaded families.

    usable: sorted names. rejected: sorted (name, reason) of the families that
    look like supports but cannot be driven. Other families are ignored.
    """
    usable, rejected = [], []
    for name in sorted(names):
        lower = name.lower()
        if family_sizes(name) is not None:
            usable.append(name)
        elif any(word in lower for word in _SUPPORT_WORDS):
            strut = any(word in lower for word in _STRUT_WORDS)
            rejected.append((name, REASON_FAMILY_STRUT if strut
                             else REASON_FAMILY_UNKNOWN))
    return usable, rejected


def smallest_height(family_name, hanger_size_mm):
    """Smallest height above the axis for this family and HANGER size (DN or
    exact inches in mm), or None when the family does not have the size."""
    size = _to_number(hanger_size_mm)
    sizes = family_sizes(family_name)
    if size is None or sizes is None:
        return None
    for metric, inches, opening in HANGER_SIZES:
        # Either the metric name or the inch size, within rounding noise
        if (abs(size - metric) <= LENGTH_MARGIN_MM
                or abs(size - inches * INCH_MM) <= LENGTH_MARGIN_MM):
            return sizes.get(metric)
    return None


def hanger_size(family_name, pipe_inches, outside_diameter_mm, insulation_mm):
    """The size of the hanger for one pipe.

    A bare pipe takes its own nominal size. An insulated pipe takes the smallest
    size of the family whose opening goes around the insulation, and never
    smaller than its nominal size.

    Returns a dictionary: status (OK or SKIPPED), inches (None when skipped),
    needed_mm (outside diameter plus twice the insulation, None when bare) and
    reason (empty when OK).
    """
    def answer(inches, needed=None, reason=u""):
        return {"status": SKIPPED if inches is None else OK, "inches": inches,
                "needed_mm": needed, "reason": reason}

    sizes = family_sizes(family_name) or {}
    insulation = _insulation(insulation_mm)
    if not insulation:
        # Bare: the nominal size, even if a smaller opening would fit
        for metric, inches, opening in HANGER_SIZES:
            if inches == pipe_inches and metric in sizes:
                return answer(inches)
        return answer(None, reason=REASON_SIZE_NOT_IN_FAMILY)

    outside = _known_size(outside_diameter_mm)
    if outside is None:
        return answer(None, reason=REASON_NO_OUTSIDE_DIAMETER)
    needed = outside + 2 * insulation
    # HANGER_SIZES goes from small to large: the first that fits is the smallest
    for metric, inches, opening in HANGER_SIZES:
        if (metric in sizes and inches >= pipe_inches
                and opening >= needed - LENGTH_MARGIN_MM):
            return answer(inches, needed)
    return answer(None, needed, REASON_NO_HANGER.format(needed))


def _insulation(value):
    """Insulation thickness in mm; 0 when there is none."""
    number = _to_number(value)
    return number if number is not None and number > LENGTH_MARGIN_MM else 0.0


# ---------------------------------------------------------------------------
# ONE PIPE: POSITIONS, ANCHORS AND TOTALS
# ---------------------------------------------------------------------------

REASON_NO_LINE = u"No usable straight centre line"
REASON_NO_DIAMETER = u"Unknown or zero diameter"
REASON_NO_MATERIAL = u"Material not chosen"
REASON_SIZE_NOT_IN_FAMILY = u"Size not available in the chosen family"
REASON_NO_OUTSIDE_DIAMETER = u"Insulated pipe without an outside diameter"
# {} receives the diameter the hanger would have to go around
REASON_NO_HANGER = (u"No hanger of this family is large enough: {:.1f} mm "
                    u"needed around the insulation")
NOTE_OPENING = u"Slab found above the next level: opening?"


def short_link_name(name):
    """A link name without its instance part, such as " : 3 : location ..."."""
    return re.sub(u"\\s+:\\s+\\d+(\\s+:.*)?$", u"", u"" + name)


def _file_order(source):
    """Sort key of files: this model first, then the links by name."""
    return (source != THIS_MODEL, source)


def pick_underside(segments, axis_mm):
    """(underside, file) of the slab straight above a point, or None.

    segments: (bottom, top, file) where a vertical line runs inside a floor.
    The lowest one that reaches above the pipe axis counts, even when its
    bottom is below the axis: the pipe is then inside that slab. Slabs with the
    same underside are told apart by file, never by the order they were read.
    """
    above = [(bottom, source) for bottom, top, source in segments
             if top > axis_mm + LENGTH_MARGIN_MM]
    if not above:
        return None
    lowest = min(bottom for bottom, source in above)
    same = [item for item in above if item[0] <= lowest + LENGTH_MARGIN_MM]
    return min(same, key=lambda item: (_file_order(item[1]), item[0]))


def slab_use(results):
    """[(file, number of anchored supports on its slabs)], this model first."""
    counts = {}
    for result in results:
        for support in result["supports"]:
            if support["status"] == OK and support["slab_source"]:
                source = support["slab_source"]
                counts[source] = counts.get(source, 0) + 1
    return [(source, counts[source])
            for source in sorted(counts, key=_file_order)]


def calculate_pipe(pipe, family_name, levels, slab_thickness_mm,
                   settings=None, slab_above=None, short_pieces=False):
    """Every support of one pipe. Used by the preview and, later, by placing.

    pipe: dictionary with start and end ((x, y, z) in mm, or None),
    diameter_mm (nominal), material (a key) and optionally
    outside_diameter_mm, insulation_mm (none means bare) and reason (why it was
    already set aside).
    levels, slab_thickness_mm: see anchor_height.
    slab_above: function (x, y, z) giving (underside, file) of a real slab
    above this point of the pipe axis, or None.

    Returns a dictionary. status is SKIPPED when the pipe gets no support at
    all. supports lists every position, with or without an anchor.
    """
    result = {
        "status": SKIPPED, "reason": pipe.get("reason", u""),
        "length_mm": None,
        # The pipe (spacing and rod) and the hanger (family and height) have
        # separate sizes: they differ on an insulated pipe
        "pipe_size_mm": None, "pipe_inches": None,
        "hanger_size_mm": None, "hanger_inches": None,
        "insulation_mm": _insulation(pipe.get("insulation_mm")),
        "outside_diameter_mm": _known_size(pipe.get("outside_diameter_mm")),
        "needed_opening_mm": None,
        "max_spacing_mm": None, "actual_spacing_mm": None, "rod_mm": None,
        "supports": [], "with_anchor": 0, "without_anchor": 0,
        "methods": [], "level_names": [], "shortest_mm": None,
        "longest_mm": None, "reasons": {}, "notes": [], "slab_sources": [],
        "start": pipe.get("start"), "end": pipe.get("end"),
        "material_key": pipe.get("material"),
        "material_name": pipe.get("material_name"),
        "system_name": pipe.get("system_name") or u"",
        "system_type": pipe.get("system_type") or u"",
    }

    def skipped(reason):
        result["reason"] = reason
        return result

    size = nominal_inch_size(pipe.get("diameter_mm"))
    result["pipe_size_mm"] = size["size_mm"]
    result["pipe_inches"] = size["inches"]

    # 1. Can the pipe be supported at all?
    start, end = pipe.get("start"), pipe.get("end")
    check = None
    if start is not None and end is not None:
        check = check_pipe(start, end, settings)
        result["length_mm"] = check["length_mm"]
    if result["reason"]:
        return result
    if check is None:
        return skipped(REASON_NO_LINE)
    if check["status"] != OK:
        return skipped(check["reason"])
    if _known_size(pipe.get("diameter_mm")) is None:
        return skipped(REASON_NO_DIAMETER)
    if size["status"] != OK:
        return skipped(size["reason"])
    hanger = hanger_size(family_name, size["inches"],
                         result["outside_diameter_mm"],
                         result["insulation_mm"])
    result["needed_opening_mm"] = hanger["needed_mm"]
    if hanger["status"] != OK:
        return skipped(hanger["reason"])
    result["hanger_inches"] = hanger["inches"]
    result["hanger_size_mm"] = hanger["inches"] * INCH_MM
    minimum = smallest_height(family_name, result["hanger_size_mm"])
    maximum = checked_numbers(settings)["maximum_height_mm"]
    # Said once for the pipe, not as "too close" or "too far" on each support
    if maximum < minimum - LENGTH_MARGIN_MM:
        return skipped(REASON_LIMIT_TOO_LOW)
    spacing = max_spacing(pipe.get("material"), size["size_mm"], settings,
                          short_pieces)
    if spacing["status"] != OK:
        return skipped(REASON_NO_MATERIAL)

    # 2. The positions along the pipe
    result["status"] = OK
    result["max_spacing_mm"] = spacing["spacing_mm"]
    result["rod_mm"] = rod_diameter(size["size_mm"], settings)["rod_mm"]
    if spacing["note"]:
        result["notes"].append(spacing["note"])
    length = check["length_mm"]
    positions = support_positions(length, spacing["spacing_mm"], settings)
    if len(positions) > 1:
        result["actual_spacing_mm"] = positions[1] - positions[0]

    # 3. One anchor for each position: a sloped pipe changes height
    for position in positions:
        share = position / length
        point = tuple(a + (b - a) * share for a, b in zip(start, end))
        slab = slab_above(*point) if slab_above else None
        underside, source = slab if slab else (None, u"")
        anchor = anchor_height(point[2], levels, slab_thickness_mm, minimum,
                               underside, maximum)
        support = dict(anchor, position_mm=position, point=point,
                       axis_mm=point[2], slab_source=source)
        result["supports"].append(support)

        if underside is not None:
            over = [_to_number(height) for name, height in levels
                    if _to_number(height) > point[2] + LENGTH_MARGIN_MM]
            if (over and underside > min(over) + LENGTH_MARGIN_MM
                    and NOTE_OPENING not in result["notes"]):
                result["notes"].append(NOTE_OPENING)
        if anchor["method"] and anchor["method"] not in result["methods"]:
            result["methods"].append(anchor["method"])
        if (anchor["level_name"]
                and anchor["level_name"] not in result["level_names"]):
            result["level_names"].append(anchor["level_name"])
        if anchor["status"] != OK:
            result["without_anchor"] += 1
            reason = anchor["reason"]
            result["reasons"][reason] = result["reasons"].get(reason, 0) + 1

    # 4. The totals of the pipe
    result["slab_sources"] = sorted(
        set(s["slab_source"] for s in result["supports"] if s["slab_source"]),
        key=_file_order)
    heights = [s["above_axis_mm"] for s in result["supports"]
               if s["status"] == OK]
    result["with_anchor"] = len(heights)
    if heights:
        result["shortest_mm"], result["longest_mm"] = min(heights), max(heights)
    return result


def pipe_totals(results):
    """Totals of the preview, from the results of calculate_pipe."""
    return {
        "pipes": len(results),
        "with_anchor": sum(r["with_anchor"] for r in results),
        "without_anchor": sum(r["without_anchor"] for r in results),
        "skipped": len([r for r in results if r["status"] == SKIPPED]),
    }


# ---------------------------------------------------------------------------
# WHAT EACH PLACED SUPPORT REMEMBERS (for the update tool)
# ---------------------------------------------------------------------------

# A second storage, next to the pipe identifier. A schema can never change its
# fields, so these three constants must never be modified.
STATE_GUID = "2f8b61d5-94ac-4e07-b3c9-1a5d7e60f482"
STATE_SCHEMA_NAME = "KYN_SupportSettings"
STATE_FIELD = "SettingsJson"
# Version of the text. Change it when the content changes.
STATE_VERSION = 1

REASON_NO_STATE = u"No stored settings: placed before they were kept"
REASON_STATE_DAMAGED = u"The stored settings are damaged"
REASON_STATE_VERSION = u"The stored settings have an unknown version"
REASON_STATE_VALUE = u"A stored value is missing or invalid"
REASON_STATE_FAMILY = u"The stored family or size is no longer accepted"
REASON_STATE_SETTING = u"A stored setting is no longer accepted"

_TEMPERS = {COPPER_HARD: u"hard", COPPER_SOFT: u"soft"}
# A real text is about 1,500 characters and has a handful of brackets. Anything
# far beyond is refused before being decoded.
_STATE_LONGEST = 20000
_STATE_MOST_BRACKETS = 50


def _ascii(text):
    """Replace every non-ASCII character by its \\u code.

    Done here because json itself fails on accents on IronPython 2.7.
    """
    pieces = []
    for character in text:
        code = ord(character)
        if code < 128:
            pieces.append(character)
        elif code < 0x10000:
            pieces.append(u"\\u%04x" % code)
        else:                       # two halves, as JSON expects
            code -= 0x10000
            pieces.append(u"\\u%04x\\u%04x" % (0xD800 + (code >> 10),
                                               0xDC00 + (code & 0x3FF)))
    return u"".join(pieces)


def support_state_text(family_name, settings, slab_thickness_mm, material,
                       short_pieces, position, point, anchor_mm, pipe_start,
                       pipe_end, pipe_inches, hanger_inches, insulation_mm,
                       outside_diameter_mm, material_name=None,
                       empty_positions=None, revision=0, mark=None,
                       comments=None, positions=None):
    """The text kept on one support: plain data only, no Revit identifier.

    settings: the SupportSettings used (or None for the defaults).
    material: the material key really used for the pipe.
    position: number of the support along the pipe, from 1.
    point, anchor_mm, pipe_start, pipe_end, pipe_inches, hanger_inches,
    insulation_mm (0 when bare), outside_diameter_mm (None only if unknown on a
    bare pipe): the state when placed, so that a later change can be told from a
    support moved by hand.
    material_name: the material name of the pipe in Revit, or None.
    empty_positions: numbers of the positions the tool left without a support
    (no anchor, or refused). None when this is not known.
    revision: 0 when placed; each update writes a higher number, so that the
    most recent state of a pipe can be told.
    mark, comments: what the tool wrote in these fields, to recognise a later
    change by hand. None when it wrote nothing.
    positions: how many positions the pipe has. None: worked out from the ends.
    Stops with a ValueError if the text could not be read back.
    """
    thickness = None
    if slab_thickness_mm is not None:
        thickness = _to_number(slab_thickness_mm)
        # Never stored as "no thickness" by mistake
        if thickness is None:
            raise ValueError(u"The slab thickness is not a number.")
    data = {
        "version": STATE_VERSION,
        "family": u"" + family_name,
        "settings": checked_numbers(settings),
        "slab_thickness_mm": thickness,
        "material": material,
        "temper": _TEMPERS.get(material),
        "short_pieces": bool(short_pieces),
        "position": position,
        "point_mm": [float(value) for value in point],
        "anchor_mm": float(anchor_mm),
        "pipe_start_mm": [float(value) for value in pipe_start],
        "pipe_end_mm": [float(value) for value in pipe_end],
        "pipe_inches": float(pipe_inches),
        "hanger_inches": float(hanger_inches),
        "insulation_mm": float(insulation_mm),
        "outside_diameter_mm": (None if outside_diameter_mm is None
                                else float(outside_diameter_mm)),
        "revision": revision,
    }
    # Left out when unknown, never guessed
    if material_name is not None:
        data["material_name"] = u"" + material_name
    if empty_positions is not None:
        data["empty_positions"] = sorted(set(empty_positions))
    for name, value in ((u"mark", mark), (u"comments", comments)):
        if value is not None:
            data[name] = u"" + value
    if positions is not None:
        data["positions"] = positions
    text = _ascii(json.dumps(data, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")))
    # Never store something that cannot be read again
    check = read_support_state(text)
    if not check["ok"]:
        raise ValueError(u"The settings of a support cannot be stored. "
                         + check["reason"])
    return text


def _is_count(value, lowest):
    """A whole number of at least 'lowest'."""
    number = _plain_number(value)
    return number is not None and number >= lowest and number == int(number)


def _plain_number(value):
    """A real number of the text, not a text and not true/false."""
    return None if hasattr(value, "replace") else _to_number(value)


def read_support_state(text):
    """Read the text kept on a support. Never raises.

    Returns a dictionary: ok, reason (empty when ok) and data (None when not
    ok). data has the keys of the stored text, with "settings" given back as a
    SupportSettings.
    """
    def failed(reason, detail=u""):
        return {"ok": False, "data": None,
                "reason": u"{}: {}".format(reason, detail) if detail
                else reason}

    if not text:
        return failed(REASON_NO_STATE)
    try:
        if (len(text) > _STATE_LONGEST
                or text.count(u"{") + text.count(u"[") > _STATE_MOST_BRACKETS):
            return failed(REASON_STATE_DAMAGED)
        data = json.loads(text)
        if not isinstance(data, dict):
            return failed(REASON_STATE_DAMAGED)
    except Exception:
        return failed(REASON_STATE_DAMAGED)
    try:
        return _check_state(data, failed)
    except Exception as error:
        return failed(REASON_STATE_VALUE, u"{}".format(error))


def _check_state(data, failed):
    """Every value of the stored text, one by one."""
    version = _plain_number(data.get("version"))
    if version is None:
        return failed(REASON_STATE_DAMAGED)
    if version != STATE_VERSION:
        return failed(REASON_STATE_VERSION, u"{:g}".format(version))

    # The settings: exactly the ones of this version, all numbers
    stored = data.get("settings")
    names = [item[0] for item in _SETTINGS]
    if not isinstance(stored, dict):
        return failed(REASON_STATE_VALUE, u"settings")
    for name in sorted(set(names) | set(stored)):
        if name not in names or _plain_number(stored.get(name)) is None:
            return failed(REASON_STATE_VALUE, u"{}".format(name))
    settings = SupportSettings(**dict(
        (str(name), float(stored[name])) for name in names))
    messages = validate_settings(settings)
    if messages:
        return failed(REASON_STATE_SETTING, messages[0])

    family = data.get("family")
    if not hasattr(family, "replace") or not family:
        return failed(REASON_STATE_VALUE, u"family")
    # The sizes. A text without them was not written by this version
    for name in ("pipe_inches", "hanger_inches", "insulation_mm",
                 "outside_diameter_mm"):
        if name not in data:
            return failed(REASON_STATE_DAMAGED, name)
    inches = _plain_number(data["pipe_inches"])
    if inches not in [item[1] for item in NOMINAL_SIZES]:
        return failed(REASON_STATE_VALUE, u"pipe_inches")
    hanger = _plain_number(data["hanger_inches"])
    if hanger is None:
        return failed(REASON_STATE_VALUE, u"hanger_inches")
    if smallest_height(family, hanger * INCH_MM) is None:
        return failed(REASON_STATE_FAMILY,
                      u"{}, {:g} in.".format(family, hanger))
    insulation = _plain_number(data["insulation_mm"])
    if insulation is None or insulation < 0:
        return failed(REASON_STATE_VALUE, u"insulation_mm")
    # A hanger is never smaller than its pipe, and equal to it when bare
    if hanger < inches or (not _insulation(insulation) and hanger != inches):
        return failed(REASON_STATE_VALUE, u"hanger_inches")
    outside = data["outside_diameter_mm"]
    if outside is not None:
        outside = _plain_number(outside)
        if outside is None or outside <= 0:
            return failed(REASON_STATE_VALUE, u"outside_diameter_mm")
    elif _insulation(insulation):
        return failed(REASON_STATE_VALUE, u"outside_diameter_mm")

    thickness = data.get("slab_thickness_mm", u"missing")
    if thickness is not None:
        thickness = _plain_number(thickness)
        if thickness is None or thickness <= 0:
            return failed(REASON_STATE_VALUE, u"slab_thickness_mm")
    material = data.get("material")
    if material not in list(MATERIAL_LABELS):
        return failed(REASON_STATE_VALUE, u"material")
    if data.get("temper", u"missing") != _TEMPERS.get(material):
        return failed(REASON_STATE_VALUE, u"temper")
    if not isinstance(data.get("short_pieces"), bool):
        return failed(REASON_STATE_VALUE, u"short_pieces")
    position = _plain_number(data.get("position"))
    if position is None or position < 1 or position != int(position):
        return failed(REASON_STATE_VALUE, u"position")
    anchor = _plain_number(data.get("anchor_mm"))
    if anchor is None:
        return failed(REASON_STATE_VALUE, u"anchor_mm")
    points = {}
    for name in ("point_mm", "pipe_start_mm", "pipe_end_mm"):
        value = data.get(name)
        if (not isinstance(value, list) or len(value) != 3
                or any(_plain_number(part) is None for part in value)):
            return failed(REASON_STATE_VALUE, name)
        points[name] = tuple(float(part) for part in value)

    # Added for the update tool. A text without them is still good
    material_name = data.get("material_name")
    if material_name is not None and not hasattr(material_name, "replace"):
        return failed(REASON_STATE_VALUE, u"material_name")
    empty = data.get("empty_positions")
    if empty is not None and (
            not isinstance(empty, list)
            or not all(_is_count(value, 1) for value in empty)):
        return failed(REASON_STATE_VALUE, u"empty_positions")
    revision = data.get("revision", 0)
    if not _is_count(revision, 0):
        return failed(REASON_STATE_VALUE, u"revision")

    texts = {}
    for name in ("mark", "comments"):
        value = data.get(name)
        if value is not None and not hasattr(value, "replace"):
            return failed(REASON_STATE_VALUE, name)
        texts[name] = value
    positions = data.get("positions")
    if positions is not None:
        if not _is_count(positions, 1):
            return failed(REASON_STATE_VALUE, u"positions")
        positions = int(positions)

    result = {
        "mark": texts["mark"], "comments": texts["comments"],
        "positions": positions,
        "material_name": material_name, "revision": int(revision),
        "empty_positions": (None if empty is None
                            else [int(value) for value in empty]),
        "version": STATE_VERSION, "family": family, "settings": settings,
        "slab_thickness_mm": thickness, "material": material,
        "temper": data["temper"], "short_pieces": data["short_pieces"],
        "position": int(position), "anchor_mm": anchor,
        "pipe_inches": inches, "hanger_inches": hanger,
        "insulation_mm": insulation, "outside_diameter_mm": outside,
    }
    result.update(points)
    return {"ok": True, "reason": u"", "data": result}


# ---------------------------------------------------------------------------
# UPDATE: WHAT TO KEEP, CHANGE, ADD, REMOVE OR LIST
# ---------------------------------------------------------------------------

# A difference this small is no difference: the support is not touched
UPDATE_TOLERANCE_MM = 1.0
UPDATE_TOLERANCE_DEGREES = 0.1
# Rod diameters are exact inch sizes: only rounding noise is accepted
ROD_DIAMETER_TOLERANCE_MM = 0.01

# Status of a pipe
UPDATE = "update"
UNCHANGED = "unchanged"
LISTED = "listed"          # nothing is changed for this pipe

# Actions on one support
CHANGE = "change"
ADD = "add"
REMOVE = "remove"
KEEP = "keep"
STAYS = "stays"            # no anchor any more: left as it is, and listed

LISTED_PIPE_GONE = u"The pipe no longer exists: its supports are left alone"
LISTED_SETTINGS_DIFFER = u"Its supports have different stored settings"
LISTED_DUPLICATE = u"Two supports at the same position (copied by hand?)"
LISTED_NO_FAMILY = u"The family is no longer loaded"
LISTED_FAMILY_SWAPPED = u"A support is not of the stored family any more"
LISTED_MATERIAL = u"The pipe material is no longer the one used at placing"
LISTED_UNREADABLE = u"A support could not be read"
LISTED_SLABS_INCOMPLETE = (u"Some slabs could not be read (unloaded link or "
                           u"faulty floor) and an anchor would change: load "
                           u"the links, then try again")
LISTED_NOT_CALCULATED = u"This pipe could not be calculated again"

NOTE_BY_HAND = u"Moved by hand, goes back: {}"
NOTE_REMOVED_BY_HAND = u"Removed by hand, not put back: position(s) {}"
NOTE_EMPTY_UNKNOWN = (u"No support, not put back (not anchored when placed, or "
                      u"removed by hand): position(s) {}")
NOTE_STAYS = u"Left as it is, no anchor any more: {} ({})"


NOTE_NO_SYSTEM = u"Pipe without a system"
NOTE_TEXT_KEPT = u"{} changed by hand, kept: position(s) {}"
NOTE_TEXT_MISSING = u"Mark or Comments field not found: position(s) {}"


# ---------------------------------------------------------------------------
# MARK AND COMMENTS
# ---------------------------------------------------------------------------

# A Mark of this tool: the System Name, a dash, a number
_MARK = re.compile(u"^(.*)-([0-9]+)$", re.DOTALL)


def mark_prefix(mark):
    """The System Name part of a Mark, or the whole text without a number."""
    found = _MARK.match(mark.strip())
    return found.group(1) if found else mark


class MarkNumbers(object):
    """Gives the next free Mark of each system.

    marks: every Mark of the model, read once. A number follows the highest one
    used with exactly this prefix, whatever element carries it. Capitals make no
    difference. A number given out is not given again.
    """

    def __init__(self, marks):
        self.highest = {}
        for mark in marks:
            found = _MARK.match((mark or u"").strip())
            if found:
                prefix = found.group(1).lower()
                self.highest[prefix] = max(self.highest.get(prefix, 0),
                                           int(found.group(2)))

    def take(self, system_name):
        number = self.highest.get(system_name.strip().lower(), 0) + 1
        self.highest[system_name.strip().lower()] = number
        return u"{}-{:03d}".format(system_name, number)


def mark_range(marks):
    """One Mark, or the first and the last, in the order given."""
    marks = [mark for mark in marks if mark]
    if not marks:
        return u""
    if len(marks) == 1:
        return marks[0]
    return u"{} to {}".format(marks[0], marks[-1])


def text_changes(actual, data, system_name, system_type):
    """What to do with the Mark and Comments of one existing support.

    actual: the present values (None when a field cannot be read).
    data: what the support stores (None values when the tool wrote nothing).
    Returns (to write, changed by hand, missing), lists of "mark"/"comments".
    """
    write, kept, missing = [], [], []
    for field, wanted in (("mark", system_name), ("comments", system_type)):
        present, stored = actual.get(field), data.get(field)
        if present is None:
            if wanted:
                missing.append(field)
        elif stored is None:
            # Never written by the tool: only an empty field is filled
            if present:
                kept.append(field)
            elif wanted:
                write.append(field)
        elif present != stored:
            kept.append(field)          # emptied or typed over by the user
        elif wanted:
            if field == "mark":
                differs = (mark_prefix(stored).strip().lower()
                           != wanted.strip().lower())
            else:
                differs = stored != wanted
            if differs:
                write.append(field)
    return write, kept, missing


def _far(first, second):
    """True when two points (mm) are more than the tolerance apart."""
    return math.sqrt(sum((a - b) * (a - b) for a, b in zip(first, second))) > (
        UPDATE_TOLERANCE_MM)


def angle_difference(wanted, actual):
    """The turn (radians) from 'actual' to 'wanted', in (-90, 90] degrees. A
    support is symmetrical: half a turn is no difference."""
    turn = (wanted - actual) % math.pi
    return turn - math.pi if turn > math.pi / 2 else turn


def _same_ends(start, end, data):
    """True when the pipe has the stored ends, in either direction."""
    first, last = data["pipe_start_mm"], data["pipe_end_mm"]
    return ((not _far(start, first) and not _far(end, last))
            or (not _far(start, last) and not _far(end, first)))


def _oriented(start, end, data):
    """The ends of the pipe in the stored direction, so that the positions keep
    their numbers when Revit reports the pipe the other way round."""
    way = sum((b - a) * (d - c) for a, b, c, d in
              zip(start, end, data["pipe_start_mm"], data["pipe_end_mm"]))
    return (end, start) if way < 0 else (start, end)


def position_count(data):
    """How many positions the pipe had when this state was written: the stored
    number, else from the stored ends and settings. None when it cannot be
    told."""
    if data.get("positions") is not None:
        return data["positions"]
    spacing = max_spacing(data["material"], data["pipe_inches"] * INCH_MM,
                          data["settings"], data["short_pieces"])
    length = math.sqrt(sum((b - a) * (b - a) for a, b in
                           zip(data["pipe_start_mm"], data["pipe_end_mm"])))
    if spacing["status"] != OK or length <= 0:
        return None
    return len(support_positions(length, spacing["spacing_mm"],
                                 data["settings"]))


def _same_choices(first, second):
    """True when two supports were calculated with the same choices."""
    return (all(first[name] == second[name] for name in
                ("family", "slab_thickness_mm", "material", "temper",
                 "short_pieces"))
            and checked_numbers(first["settings"])
            == checked_numbers(second["settings"]))


def _material_changed(pipe, data):
    """True unless the pipe still has the material used at placing."""
    name = pipe.get("material_name")
    if data["material_name"] is not None and name == data["material_name"]:
        return False
    found = recognise_material(name)["material"]
    if found == data["material"]:
        return False
    # "Copper" without a temper agrees with the temper the user chose
    return not (found == COPPER
                and data["material"] in (COPPER_HARD, COPPER_SOFT))


def _differences(actual, target):
    """What differs between a support in the model and its calculated state."""
    found = []
    if _far(actual["point"], target["point"]):
        found.append("position")
    turn = angle_difference(target["angle"], actual["angle"])
    if abs(math.degrees(turn)) > UPDATE_TOLERANCE_DEGREES:
        found.append("angle")
    if abs(actual["hanger_inches"] - target["hanger_inches"]) > 0.000001:
        found.append("hanger")
    if abs(actual["rod_mm"] - target["rod_mm"]) > ROD_DIAMETER_TOLERANCE_MM:
        found.append("rod diameter")
    # The top of the rod is where it is anchored
    top = actual["top_mm"]
    if top is None or abs(top - target["anchor_mm"]) > UPDATE_TOLERANCE_MM:
        found.append("rod length")
    return found


def plan_update(supports, pipes, loaded_families, levels, slab_above=None,
                slabs_incomplete=None):
    """Compare the supports with what they should be now. Changes nothing.

    supports: list of dictionaries: id, pipe (UniqueId), ok, reason, data (see
    read_support_state), actual (family, point, angle, hanger_inches, rod_mm,
    top_mm; None when unreadable) and locked (why it may not be changed, or
    empty).
    pipes: {UniqueId: pipe dictionary as for calculate_pipe, with "id" and
    "material_name"; None when the pipe no longer exists}. Only the supports of
    these pipes are considered.
    loaded_families: names of the families of the model.
    levels, slab_above: see calculate_pipe.
    slabs_incomplete: function answering True when some slabs were not read. A
    pipe whose anchors would then change is listed instead.

    Returns one plan for each pipe, a dictionary:
    pipe, pipe_id, status (UPDATE, UNCHANGED or LISTED), reason (why listed),
    notes, actions (list of {action, id, position, target, differences,
    by_hand}), support_ids, result (of calculate_pipe), state (the values to
    store on a support that is changed or added), system_name,
    system_type.

    Each action also has: texts (which of "mark" and "comments" to write anew),
    kept_texts (changed by hand, left as they are), missing_texts (the field was
    not found), refresh (only its stored data is out of date) and data (what
    the existing support stores).
    pipe dictionaries carry system_name and system_type, empty without a system.
    actual carries mark and comments (None when the field cannot be read).
    """
    groups = {}
    for support in supports:
        if support["pipe"] in pipes:
            groups.setdefault(support["pipe"], []).append(support)
    plans = []
    for uid in sorted(groups):
        try:
            plan = _plan_pipe(uid, pipes[uid], groups[uid], loaded_families,
                              levels, slab_above, slabs_incomplete)
        # One faulty pipe must not stop the others
        except Exception as error:
            plan = {"pipe": uid, "status": LISTED, "notes": [], "actions": [],
                    "pipe_id": pipes[uid]["id"] if pipes[uid] else None,
                    "reason": u"{}: {}".format(LISTED_NOT_CALCULATED, error),
                    "support_ids": [s["id"] for s in groups[uid]],
                    "result": None, "state": None, "system_name": u"",
                    "system_type": u""}
        plans.append(plan)
    return plans


def _plan_pipe(uid, pipe, supports, loaded_families, levels, slab_above,
               slabs_incomplete):
    """The plan of one pipe. Any doubt lists the pipe."""
    plan = {"pipe": uid, "pipe_id": pipe["id"] if pipe else None,
            "status": LISTED, "reason": u"", "notes": [], "actions": [],
            "support_ids": [s["id"] for s in supports], "result": None,
            "state": None,
            "system_name": (pipe or {}).get("system_name") or u"",
            "system_type": (pipe or {}).get("system_type") or u""}

    def listed(reason):
        plan["reason"] = reason
        plan["actions"], plan["notes"] = [], []
        return plan

    # 1. Can the stored data be trusted?
    if pipe is None:
        return listed(LISTED_PIPE_GONE)
    for support in supports:
        if not support["ok"]:
            return listed(support["reason"])
        if support["actual"] is None:
            return listed(LISTED_UNREADABLE)
    states = [support["data"] for support in supports]
    # The most recent state says where the pipe was. Among equals, one that
    # has the present ends
    def recent(data):
        ends = pipe.get("start"), pipe.get("end")
        current = None not in ends and _same_ends(ends[0], ends[1], data)
        return data["revision"], bool(current)

    latest = max(states, key=recent)
    if not all(_same_choices(latest, data) for data in states):
        return listed(LISTED_SETTINGS_DIFFER)
    by_position = dict((s["data"]["position"], s) for s in supports)
    if len(by_position) != len(supports):
        return listed(LISTED_DUPLICATE)
    family = latest["family"]
    if family not in loaded_families:
        return listed(LISTED_NO_FAMILY)
    if any(_plain_name(s["actual"]["family"]) != _plain_name(family)
           for s in supports):
        return listed(LISTED_FAMILY_SWAPPED)
    if pipe.get("reason"):
        return listed(pipe["reason"])
    if _material_changed(pipe, latest):
        return listed(LISTED_MATERIAL)

    # 2. Calculate the pipe again, as when placing
    start, end = pipe.get("start"), pipe.get("end")
    if start is not None and end is not None:
        start, end = _oriented(start, end, latest)
    result = calculate_pipe(
        dict(pipe, material=latest["material"], start=start, end=end),
        family, levels, latest["slab_thickness_mm"], latest["settings"],
        slab_above, latest["short_pieces"])
    plan["result"] = result
    if result["status"] != OK:
        return listed(result["reason"])
    angle = pipe_angle(result["start"], result["end"])

    # 3. Position by position
    before = position_count(latest)
    empty = latest["empty_positions"]
    removed_by_hand, unknown, still_empty, stays, moved = [], [], [], {}, []
    positions = result["supports"]
    for number, wanted in enumerate(positions, 1):
        support = by_position.get(number)
        anchored = wanted["status"] == OK
        target = None
        if anchored:
            target = {"point": wanted["point"], "angle": angle,
                      "anchor_mm": wanted["anchor_mm"],
                      "above_axis_mm": wanted["above_axis_mm"],
                      "hanger_inches": result["hanger_inches"],
                      "hanger_size_mm": result["hanger_size_mm"],
                      "rod_mm": result["rod_mm"]}
        action = {"position": number, "target": target, "differences": [],
                  "by_hand": False, "id": support["id"] if support else None}
        # A position that did not exist when the state was written
        new = before is not None and number > before
        was_empty = empty is not None and number in empty
        if support is not None:
            if not anchored:
                action["action"] = STAYS
                stays.setdefault(wanted["reason"], []).append(number)
            else:
                differences = _differences(support["actual"], target)
                action["differences"] = differences
                action["action"] = CHANGE if differences else KEEP
                data = support["data"]
                # The pipe is where it was, the support is not
                if (differences and _same_ends(result["start"], result["end"],
                                               data)
                        and _far(support["actual"]["point"],
                                 data["point_mm"])):
                    action["by_hand"] = True
                    moved.append(number)
        elif anchored and (new or was_empty):
            action["action"] = ADD
        else:
            if not anchored and (new or was_empty):
                still_empty.append(number)
            elif anchored:
                (unknown if empty is None else removed_by_hand).append(number)
            continue
        plan["actions"].append(action)
    # Supports beyond the new number of positions
    for number in sorted(by_position):
        if number > len(positions):
            plan["actions"].append({
                "action": REMOVE, "position": number, "target": None,
                "differences": [], "by_hand": False,
                "id": by_position[number]["id"]})

    # 4. Notes, status and what to remember
    def numbers(values):
        return u", ".join(u"{}".format(value) for value in values)

    if moved:
        plan["notes"].append(NOTE_BY_HAND.format(numbers(moved)))
    if removed_by_hand:
        plan["notes"].append(NOTE_REMOVED_BY_HAND.format(
            numbers(removed_by_hand)))
    if unknown:
        plan["notes"].append(NOTE_EMPTY_UNKNOWN.format(numbers(unknown)))
    for reason in sorted(stays):
        plan["notes"].append(NOTE_STAYS.format(reason, numbers(stays[reason])))
    name = plan["system_name"]
    # Without a system name, both fields stay empty
    kind = plan["system_type"] if name else u""
    # "Unknown" stays unknown until there is something to remember
    kept_empty = None if empty is None and not still_empty else still_empty
    kept_by_hand = {"mark": [], "comments": []}
    missing = []
    for action in plan["actions"]:
        support = by_position.get(action["position"])
        data = support["data"] if support else None
        action.update({"data": data, "texts": [], "kept_texts": [],
                       "missing_texts": [], "refresh": False})
        if action["action"] not in (CHANGE, KEEP, STAYS):
            continue
        # A support with no anchor stays entirely as it is, texts included
        if action["action"] != STAYS:
            (action["texts"], action["kept_texts"],
             action["missing_texts"]) = text_changes(support["actual"], data,
                                                     name, kind)
            for field in action["kept_texts"]:
                kept_by_hand[field].append(action["position"])
            if action["missing_texts"]:
                missing.append(action["position"])
        # Stored data that would mislead the next update
        if action["action"] != CHANGE and (
                position_count(data) != len(positions)
                or set(data["empty_positions"] or [])
                != set(kept_empty or [])):
            action["refresh"] = True
    if not name:
        plan["notes"].append(NOTE_NO_SYSTEM)
    for field, label in (("mark", u"Mark"), ("comments", u"Comments")):
        if kept_by_hand[field]:
            plan["notes"].append(NOTE_TEXT_KEPT.format(
                label, numbers(sorted(kept_by_hand[field]))))
    if missing:
        plan["notes"].append(NOTE_TEXT_MISSING.format(numbers(sorted(missing))))
    changes = [a for a in plan["actions"]
               if a["action"] in (CHANGE, ADD, REMOVE) or a["texts"]]
    locked = sorted(set(s["locked"] for s in supports if s["locked"]))
    # Never a part of a pipe: one locked support keeps them all as they are
    if changes and locked:
        return listed(u"; ".join(locked))
    # With a slab missing, a new anchor height may simply be wrong. An anchor
    # that stays the same (no "rod length" difference) is not at risk
    if (slabs_incomplete and slabs_incomplete()
            and any(a["action"] == ADD or "rod length" in a["differences"]
                    for a in changes)):
        return listed(LISTED_SLABS_INCOMPLETE)
    plan["status"] = UPDATE if changes else UNCHANGED
    plan["state"] = {
        "family_name": family, "settings": latest["settings"],
        "slab_thickness_mm": latest["slab_thickness_mm"],
        "material": latest["material"],
        "short_pieces": latest["short_pieces"],
        "pipe_start": result["start"], "pipe_end": result["end"],
        "pipe_inches": result["pipe_inches"],
        "hanger_inches": result["hanger_inches"],
        "insulation_mm": result["insulation_mm"],
        "outside_diameter_mm": result["outside_diameter_mm"],
        "material_name": pipe.get("material_name"),
        "empty_positions": kept_empty,
        "positions": len(positions),
        "revision": latest["revision"] + 1}
    return plan


def straddles(points, start, end, needed_mm):
    """True when a shape, seen from above, lies across its pipe.

    points: (x, y) in mm of the corners of the support. It must be at least as
    wide as what it goes around, and not longer along the pipe than across it.
    """
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    if not points or length <= 0:
        return False
    along = [(x * dx + y * dy) / length for x, y in points]
    across = [(y * dx - x * dy) / length for x, y in points]
    wide = max(across) - min(across)
    return (wide >= needed_mm - UPDATE_TOLERANCE_MM
            and max(along) - min(along) <= wide + UPDATE_TOLERANCE_MM)


def stored_values(data):
    """The values of a read state, ready to be written again with
    support_state_text(**values)."""
    return {
        "family_name": data["family"], "settings": data["settings"],
        "slab_thickness_mm": data["slab_thickness_mm"],
        "material": data["material"], "short_pieces": data["short_pieces"],
        "position": data["position"], "point": data["point_mm"],
        "anchor_mm": data["anchor_mm"], "pipe_start": data["pipe_start_mm"],
        "pipe_end": data["pipe_end_mm"], "pipe_inches": data["pipe_inches"],
        "hanger_inches": data["hanger_inches"],
        "insulation_mm": data["insulation_mm"],
        "outside_diameter_mm": data["outside_diameter_mm"],
        "material_name": data["material_name"],
        "empty_positions": data["empty_positions"],
        "revision": data["revision"], "mark": data["mark"],
        "comments": data["comments"], "positions": data["positions"]}


def update_counts(plans):
    """Totals shown in the window and in the confirmation."""
    actions = [a for plan in plans for a in plan["actions"]]

    def count(kind):
        return len([a for a in actions if a["action"] == kind])

    def with_key(key):
        return len([a for a in actions if a.get(key)])

    return {"texts": with_key("texts"), "kept_texts": with_key("kept_texts"),
            "refresh": with_key("refresh"),
            "changed": count(CHANGE), "added": count(ADD),
            "removed": count(REMOVE),
            # nothing at all to show: neither moved nor new texts
            "unchanged": len([a for a in actions
                              if a["action"] == KEEP and not a.get("texts")]),
            "stays": count(STAYS),
            "by_hand": len([a for a in actions if a["by_hand"]]),
            "pipes": len([p for p in plans if p["status"] == UPDATE]),
            "listed": len([p for p in plans if p["status"] == LISTED])}
