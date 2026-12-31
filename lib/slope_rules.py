# -*- coding: utf-8 -*-
"""Slope rules for drainage pipes.

This module never touches Revit: it only handles numbers and names, so it can
be tested without opening a model.

The default values follow the project owner's decision: 2% up to and including
80 mm, 1% above 80 mm, with a tolerance of 0.05 percentage points.
TO BE CONFIRMED: the 1% value and the Quebec requirements. This is a checking
aid, not proof of code compliance. The direction of flow is not checked.
"""
# Makes 1 / 2 give 0.5 on IronPython 2.7, as it does on Python 3
from __future__ import division

import math

# The keyword helpers of the Worksets button, so the lists are not copied
import workset_rules as names

# ---------------------------------------------------------------------------
# SETTINGS: default values, which the user may change before each check
# ---------------------------------------------------------------------------

SIZE_LIMIT_MM = 80.0        # pipes up to and including this diameter are "small"
SMALL_MINIMUM_PERCENT = 2.0  # minimum slope of small pipes
LARGE_MINIMUM_PERCENT = 1.0  # minimum slope of pipes above the size limit
TOLERANCE_PERCENT = 0.05     # accepted shortfall, in percentage points
# Too-flat pipes shorter than this get their own table. It is only a display
# choice of the project owner, not a code rule. 0 means no pipe is "short".
SHORT_LIMIT_MM = 300.0
# Decimals of the slopes in the report. The sort uses the same ones, so that
# differences the reader cannot see do not decide the order.
SLOPE_DECIMALS = 2

# Very small margins that absorb computer rounding. They are not tolerances:
# they are far too small to change the verdict on a real pipe.
DIAMETER_MARGIN_MM = 0.001   # 80.00000001 mm still counts as 80 mm
LENGTH_MARGIN_MM = 0.001     # 299.99999999 mm still counts as 300 mm
SLOPE_NOISE_PERCENT = 0.000001
LENGTH_NOISE = 0.000000001   # points closer than this are the same point

# A slope of 100% is an angle of 45 degrees. Anything steeper is "vertical".
VERTICAL_ABOVE_PERCENT = 100.0

# Results
COMPLIANT = "compliant"
TOO_FLAT = "too_flat"
SKIPPED = "skipped"

# Why a pipe was skipped
REASON_SAME_POINTS = u"Both ends of the pipe are at the same point"
REASON_VERTICAL = u"Vertical pipe (steeper than 45 degrees)"
REASON_NO_DIAMETER = u"Unknown or zero diameter"


class SlopeSettings(object):
    """The editable settings of one check.

    Every SlopeSettings() is a new object: changing it never changes the
    defaults above. A value may be a number or typed text such as u"1,5".
    """

    def __init__(self,
                 size_limit_mm=SIZE_LIMIT_MM,
                 small_minimum_percent=SMALL_MINIMUM_PERCENT,
                 large_minimum_percent=LARGE_MINIMUM_PERCENT,
                 tolerance_percent=TOLERANCE_PERCENT,
                 short_limit_mm=SHORT_LIMIT_MM):
        self.size_limit_mm = size_limit_mm
        self.small_minimum_percent = small_minimum_percent
        self.large_minimum_percent = large_minimum_percent
        self.tolerance_percent = tolerance_percent
        self.short_limit_mm = short_limit_mm


# Attribute of SlopeSettings and the name shown to the user
_LABELS = [
    ("size_limit_mm", u"Size limit (mm)"),
    ("small_minimum_percent", u"Minimum slope up to the size limit (%)"),
    ("large_minimum_percent", u"Minimum slope above the size limit (%)"),
    ("tolerance_percent", u"Tolerance (%)"),
    ("short_limit_mm", u"Short-pipe limit (mm)"),
]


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


def _read_settings(settings):
    """Return (numbers, messages). 'messages' is empty when all is well."""
    numbers = {}
    messages = []
    # Each value must be a number that is zero or more
    for name, label in _LABELS:
        value = getattr(settings, name)
        number = _to_number(value)
        if number is None:
            messages.append(u"{}: '{}' is not a number.".format(label, value))
        elif number < 0:
            messages.append(u"{}: the value cannot be negative.".format(label))
        else:
            numbers[name] = number
    # A tolerance above a minimum slope would let flat pipes pass
    tolerance = numbers.get("tolerance_percent")
    for name, label in _LABELS[1:3]:
        if (tolerance is not None and name in numbers
                and tolerance > numbers[name]):
            messages.append(u"Tolerance (%) cannot be larger than: {}."
                            .format(label))
    return numbers, messages


def validate_settings(settings):
    """List of messages in English. An empty list means the settings are valid."""
    return _read_settings(settings)[1]


def checked_numbers(settings):
    """The settings as numbers. Stops with the messages if one is wrong."""
    if settings is None:
        settings = SlopeSettings()
    numbers, messages = _read_settings(settings)
    if messages:
        raise ValueError(u"\n".join(messages))
    return numbers


# ---------------------------------------------------------------------------
# CALCULATION
# ---------------------------------------------------------------------------

def _distances(start, end):
    """(horizontal, vertical) distances between two (x, y, z) points."""
    horizontal = math.hypot(end[0] - start[0], end[1] - start[1])
    vertical = abs(end[2] - start[2])   # always positive: flow is not checked
    return horizontal, vertical


def slope_percent(start, end):
    """Slope in percent between two (x, y, z) points, in any length unit.

    None when there is no finite slope: vertical pipe or identical points.
    """
    horizontal, vertical = _distances(start, end)
    # Tested before dividing, so there is never a division by zero
    if horizontal <= LENGTH_NOISE:
        return None
    return 100.0 * vertical / horizontal


def required_slope(diameter_mm, settings=None):
    """Minimum slope in percent, or None when the diameter is unknown."""
    numbers = checked_numbers(settings)
    diameter = _to_number(diameter_mm)
    # Never guess the size of a pipe
    if diameter is None or diameter <= 0:
        return None
    if diameter <= numbers["size_limit_mm"] + DIAMETER_MARGIN_MM:
        return numbers["small_minimum_percent"]
    return numbers["large_minimum_percent"]


def check_pipe(start, end, diameter_mm, settings=None):
    """Result for one pipe, as a dictionary.

    status: COMPLIANT, TOO_FLAT or SKIPPED
    slope: measured slope in percent, None when it cannot be computed
    required: minimum slope in percent, None when the diameter is unknown
    reason: why the pipe was skipped, empty otherwise
    """
    numbers = checked_numbers(settings)
    required = required_slope(diameter_mm, settings)
    slope = slope_percent(start, end)
    horizontal, vertical = _distances(start, end)

    def result(status, reason=u""):
        return {"status": status, "slope": slope, "required": required,
                "reason": reason}

    # Cases that cannot be judged, from the most basic to the least
    if horizontal <= LENGTH_NOISE and vertical <= LENGTH_NOISE:
        return result(SKIPPED, REASON_SAME_POINTS)
    if slope is None or slope > VERTICAL_ABOVE_PERCENT + SLOPE_NOISE_PERCENT:
        return result(SKIPPED, REASON_VERTICAL)
    if required is None:
        return result(SKIPPED, REASON_NO_DIAMETER)

    # The verdict: the tolerance is subtracted from the minimum slope
    lowest_accepted = required - numbers["tolerance_percent"]
    if slope < lowest_accepted - SLOPE_NOISE_PERCENT:
        return result(TOO_FLAT)
    return result(COMPLIANT)


def totals(results):
    """Number of pipes for each status, including the statuses at zero."""
    counts = {COMPLIANT: 0, TOO_FLAT: 0, SKIPPED: 0}
    for result in results:
        counts[result["status"]] += 1
    return counts


# ---------------------------------------------------------------------------
# WHICH SYSTEM TYPES ARE CHECKED
# ---------------------------------------------------------------------------

# Answers of system_decision()
CHECKED = "checked"              # drainage: its pipes are checked
LEFT_OUT = "left_out"            # looks like drainage, but is not checked
NOT_DRAINAGE = "not_drainage"    # another service

LEFT_OUT_VENT = u"Vent: not checked in this version"
LEFT_OUT_SERVICE = u"Condensate, heating, cooling, gas or fire system"
LEFT_OUT_SUPPLY = u"The name says water supply"
LEFT_OUT_CONFLICT = u"The name says drainage, the Revit classification does not"
LEFT_OUT_UNCLEAR = u"Not clearly a drainage system: check the name"

# Revit classifications that are always checked (unless the name disagrees)
DRAINAGE_CLASSIFICATIONS = ["Sanitary", "Storm"]
# Classifications of other services: a drainage-like name is then a conflict
OTHER_CLASSIFICATIONS = [
    "DomesticColdWater", "DomesticHotWater", "Recirculation",
    "SupplyHydronic", "ReturnHydronic", "FireProtectWet", "FireProtectDry",
    "FireProtectPreaction", "FireProtectOther",
]

# Words that complete the lists of workset_rules.py (capitals, no accents)
VENT_WORDS = ["EVENT", "VENT"]
# Words that only mean waste water. They win over words such as "domestique".
WASTE_WORDS = ["EAUX_USEES", "EAU_USEE", "EAUX_VANNES", "EAUX_GRISES",
               "EGOUT", "PLUVIAL", "STORM", "WASTE", "EVACUATION", "DRAINAGE"]
# Words of water supply: "Eau chaude sanitaire" is not drainage
SUPPLY_HINTS = ["POTABLE", "EAU_FROIDE", "EAUX_FROIDES", "EAU_CHAUDE",
                "EAUX_CHAUDES", "EAU_SANITAIRE", "EAU_TEMPEREE", "EAU_MITIGEE",
                "EFS", "ECS", "RECIRC", "ALIMENTATION", "COLD_WATER",
                "HOT_WATER", "SANITARY_WATER"]


def system_decision(system_name, classification=""):
    """(CHECKED, LEFT_OUT or NOT_DRAINAGE, reason) for one piping system type.

    The reason is empty when the system is checked or is clearly not drainage.
    """
    name = names.normalize(names.without_code(system_name))
    by_revit = classification in DRAINAGE_CLASSIFICATIONS
    waste = names.contains(name, WASTE_WORDS)
    looks_like_drainage = (by_revit or waste or names.contains(
        name, names.DRAINAGE_WORDS + ["DRAIN"]))

    def rejected(reason):
        # Only drainage-like systems need an explanation in the report
        if looks_like_drainage:
            return LEFT_OUT, reason
        return NOT_DRAINAGE, u""

    # 1. Vents first: they are excluded even when classified Sanitary
    if classification == "Vent" or names.contains(name, VENT_WORDS):
        return LEFT_OUT, LEFT_OUT_VENT
    # 2. Other services, also when they are modelled as Sanitary
    if names.contains(name, names.HEATING_WORDS + names.GAS_WORDS
                      + names.FIRE_WORDS):
        return rejected(LEFT_OUT_SERVICE)
    if not waste and names.contains(name, SUPPLY_HINTS):
        # A water supply name is only worth reporting if Revit says drainage
        return (LEFT_OUT, LEFT_OUT_SUPPLY) if by_revit else (NOT_DRAINAGE, u"")
    # 3. The Revit classification
    if by_revit:
        return CHECKED, u""
    # 4. The name alone, for example "Pluvial" classified as OtherPipe
    family = names.find_family(system_name)
    if waste or (family == "DRAINAGE"
                 and names.contains(name, names.DRAINAGE_WORDS)):
        if classification in OTHER_CLASSIFICATIONS:
            return LEFT_OUT, LEFT_OUT_CONFLICT
        return CHECKED, u""
    if family == "SUPPLY":
        return NOT_DRAINAGE, u""
    return rejected(LEFT_OUT_UNCLEAR)


# ---------------------------------------------------------------------------
# LONG AND SHORT TOO-FLAT PIPES
# ---------------------------------------------------------------------------

def is_short(length_mm, settings=None):
    """True when the pipe is shorter than the short-pipe limit."""
    limit = checked_numbers(settings)["short_limit_mm"]
    # A pipe exactly at the limit is long
    return length_mm < limit - LENGTH_MARGIN_MM


def format_slope(percent):
    """A slope as the report shows it, for example u"0.00"."""
    return u"%.*f" % (SLOPE_DECIMALS, percent)


def _worst_first(pipe_result):
    """Sort key: largest shortfall first, then longest pipe.

    The shortfall is computed from the slopes as the report shows them. This is
    only for the order: the verdict of check_pipe() uses the exact slope.
    """
    shortfall = (float(format_slope(pipe_result["required"]))
                 - float(format_slope(pipe_result["slope"])))
    # Rounded again: subtracting two decimals can leave computer noise
    return (-round(shortfall, SLOPE_DECIMALS), -pipe_result["length_mm"])


# ---------------------------------------------------------------------------
# COLOURS OF THE 3D VIEW
# ---------------------------------------------------------------------------

GREEN = "green"      # compliant
RED = "red"          # too flat, at or above the short-pipe limit
ORANGE = "orange"    # too flat and short

# (red, green, blue) of each colour
COLOURS = {GREEN: (38, 176, 98), RED: (235, 74, 74), ORANGE: (245, 150, 35)}
# Everything that is not a result is light grey, so it cannot look like one
GREY_LINE = (170, 170, 170)
GREY_SURFACE = (225, 225, 225)


def colour_group(pipe_result, settings=None):
    """GREEN, RED or ORANGE for one result, None to keep the normal look.

    "Short" means the same here as in split_too_flat().
    """
    if pipe_result["status"] == COMPLIANT:
        return GREEN
    if pipe_result["status"] == TOO_FLAT:
        if is_short(pipe_result["length_mm"], settings):
            return ORANGE
        return RED
    return None          # skipped pipes are not coloured


def split_too_flat(pipe_results, settings=None):
    """(long, short) lists of the too-flat pipes, each sorted worst first.

    Each result is a dictionary from check_pipe() with a "length_mm" added.
    """
    too_flat = [r for r in pipe_results if r["status"] == TOO_FLAT]
    long_pipes = [r for r in too_flat
                  if not is_short(r["length_mm"], settings)]
    short_pipes = [r for r in too_flat if is_short(r["length_mm"], settings)]
    return (sorted(long_pipes, key=_worst_first),
            sorted(short_pipes, key=_worst_first))
