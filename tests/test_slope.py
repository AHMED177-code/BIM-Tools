# -*- coding: utf-8 -*-
"""Tests for the slope rules, without Revit."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "KYN.extension", "lib"))
import slope_rules as s

START = (0.0, 0.0, 0.0)


def pipe(percent, diameter=50, settings=None):
    """Check a pipe 1000 long that drops by 'percent'."""
    return s.check_pipe(START, (1000.0, 0.0, -10.0 * percent), diameter,
                        settings)


def status(percent, diameter=50, settings=None):
    return pipe(percent, diameter, settings)["status"]


def close(a, b):
    return abs(a - b) < 1e-9


# Slope: vertical difference over horizontal distance, in percent
assert close(s.slope_percent((0, 0, 0), (100, 0, 2)), 2.0)
assert close(s.slope_percent((0, 0, 0), (3, 4, 1)), 20.0)   # integers, diagonal
assert close(s.slope_percent((5, 5, 5), (6, 5, 4.5)), 50.0)

# Both directions give the same positive slope
up = s.slope_percent((0, 0, 0), (100, 0, 2))
down = s.slope_percent((0, 0, 0), (100, 0, -2))
reversed_ends = s.slope_percent((100, 0, 2), (0, 0, 0))
assert up > 0 and close(up, down) and close(up, reversed_ends)

# A flat pipe is too flat
flat = pipe(0)
assert flat == {"status": s.TOO_FLAT, "slope": 0.0, "required": 2.0,
                "reason": u""}, repr(flat)

# Vertical pipe: no finite slope and no division error
assert s.slope_percent(START, (0, 0, 10)) is None
vertical = s.check_pipe(START, (0, 0, 10), 50)
assert vertical == {"status": s.SKIPPED, "slope": None, "required": 2.0,
                    "reason": s.REASON_VERTICAL}, repr(vertical)
# Rounding leftovers in x and y do not make it a normal pipe
assert s.check_pipe(START, (1e-12, 0, 10), 50)["reason"] == s.REASON_VERTICAL

# Identical points have their own reason
assert s.slope_percent((1, 2, 3), (1, 2, 3)) is None
same = s.check_pipe((1, 2, 3), (1, 2, 3), 50)
assert same["status"] == s.SKIPPED and same["reason"] == s.REASON_SAME_POINTS
assert same["slope"] is None

# Exactly 45 degrees is not steeper, just above is
assert status(100) == s.COMPLIANT
# The same 45 degrees with floating-point noise (100.00000000000001%)
noisy = s.check_pipe((0.0, 0.0, 0.0), (0.3, 0.0, 0.1 + 0.2), 50)
assert noisy["slope"] > 100.0 and noisy["status"] == s.COMPLIANT, repr(noisy)
# 45 degrees on a diagonal, far from the origin
far = s.check_pipe((12345.1, 6789.2, 100.3), (12348.1, 6793.2, 105.3), 50)
assert far["status"] == s.COMPLIANT, repr(far)
steep = pipe(100.01)
assert steep["reason"] == s.REASON_VERTICAL and close(steep["slope"], 100.01)

# Required slope around the 80 mm limit
assert s.required_slope(32) == 2.0
assert s.required_slope(80) == 2.0
assert s.required_slope(80.00000001) == 2.0       # conversion noise
assert s.required_slope((80 / 304.8) * 304.8) == 2.0
assert s.required_slope(80.1) == 1.0              # a real larger size
assert s.required_slope(100) == 1.0
assert status(1.5, 80) == s.TOO_FLAT
assert status(1.5, 80.00000001) == s.TOO_FLAT
assert status(1.5, 80.1) == s.COMPLIANT

# Both sides of the tolerance limit, for both minimum slopes
assert status(2.0) == s.COMPLIANT
assert status(1.95) == s.COMPLIANT
assert status(1.94) == s.TOO_FLAT
assert status(1.949) == s.TOO_FLAT
assert status(0.95, 100) == s.COMPLIANT
assert status(0.94, 100) == s.TOO_FLAT
# 1.95% written with coordinates that do not round exactly
edge = s.check_pipe((0.1, 0.0, 0.7), (2.1, 0.0, 0.661), 50)
assert edge["status"] == s.COMPLIANT, repr(edge)

# Real case: a 32 mm pipe at 1% is too flat
real = pipe(1.0, 32)
assert real["status"] == s.TOO_FLAT and real["required"] == 2.0
assert close(real["slope"], 1.0)

# Unknown or zero diameter: skipped, never guessed
for diameter in (None, 0, 0.0, -50, u"", u"abc", float("nan")):
    result = pipe(5, diameter)
    assert result["status"] == s.SKIPPED, repr(diameter)
    assert result["reason"] == s.REASON_NO_DIAMETER
    assert result["required"] is None and close(result["slope"], 5.0)
    assert s.required_slope(diameter) is None

# Changed settings are applied
custom = s.SlopeSettings(size_limit_mm=100, small_minimum_percent=3,
                         large_minimum_percent=1.5, tolerance_percent=0)
assert s.validate_settings(custom) == []
assert s.required_slope(100, custom) == 3.0
assert s.required_slope(125, custom) == 1.5
assert status(2.99, 50, custom) == s.TOO_FLAT
assert status(3.0, 50, custom) == s.COMPLIANT

# Typed text is accepted, with a comma or a point
typed = s.SlopeSettings(u"80", u"2,5", u"1.5", u"0,1")
assert s.validate_settings(typed) == []
assert s.required_slope(50, typed) == 2.5
assert status(2.4, 50, typed) == s.COMPLIANT
assert status(2.39, 50, typed) == s.TOO_FLAT

# Changing one settings object never changes the defaults
custom = s.SlopeSettings()
custom.small_minimum_percent = 9
fresh = s.SlopeSettings()
assert (fresh.size_limit_mm, fresh.small_minimum_percent,
        fresh.large_minimum_percent, fresh.tolerance_percent) == (
            80.0, 2.0, 1.0, 0.05)
assert s.required_slope(50) == 2.0

# Valid defaults, and clear messages for wrong settings
assert s.validate_settings(s.SlopeSettings()) == []
assert s.validate_settings(s.SlopeSettings(size_limit_mm=-1)) == [
    u"Size limit (mm): the value cannot be negative."]
assert s.validate_settings(s.SlopeSettings(tolerance_percent=u"abc")) == [
    u"Tolerance (%): 'abc' is not a number."]
for wrong in (None, u"", u"1,000.5", u"nan", u"inf", True, [], -0.1):
    messages = s.validate_settings(
        s.SlopeSettings(small_minimum_percent=wrong))
    assert len(messages) == 1, repr((wrong, messages))
# Tolerance larger than one minimum slope, then than both
assert s.validate_settings(s.SlopeSettings(tolerance_percent=1.5)) == [
    u"Tolerance (%) cannot be larger than: "
    u"Minimum slope above the size limit (%)."]
assert len(s.validate_settings(s.SlopeSettings(tolerance_percent=3))) == 2
# Every wrong value is reported at once
assert len(s.validate_settings(s.SlopeSettings(u"a", u"b", u"c", u"d"))) == 4

# Wrong settings are never used silently
for call in (lambda: s.required_slope(50, s.SlopeSettings(u"abc")),
             lambda: pipe(2, 50, s.SlopeSettings(tolerance_percent=-1))):
    try:
        call()
    except ValueError:
        pass
    else:
        raise AssertionError("wrong settings were accepted")

# Totals per status
assert s.totals([]) == {s.COMPLIANT: 0, s.TOO_FLAT: 0, s.SKIPPED: 0}
results = [pipe(2), pipe(3), pipe(1), pipe(2, None),
           s.check_pipe(START, (0, 0, 1), 50)]
assert s.totals(results) == {s.COMPLIANT: 2, s.TOO_FLAT: 1, s.SKIPPED: 2}

# Which system types are checked
for name, classification, expected in [
        # by the Revit classification
        (u"Sanitaire", "Sanitary", s.CHECKED),
        (u"R\u00e9seau A", "Sanitary", s.CHECKED),
        (u"Roof drains", "Storm", s.CHECKED),
        (u"M12 - Drainage sanitaire", "Sanitary", s.CHECKED),
        (u"Eaux us\u00e9es domestiques", "Sanitary", s.CHECKED),
        (u"Sanitaire domestique", "Sanitary", s.CHECKED),
        # by the name
        (u"Pluvial", "OtherPipe", s.CHECKED),
        (u"Eaux pluviales", "OtherPipe", s.CHECKED),
        (u"Storm Water", "OtherPipe", s.CHECKED),
        (u"Sanitaire", "OtherPipe", s.CHECKED),
        (u"Eaux us\u00e9es domestiques", "OtherPipe", s.CHECKED),
        (u"Eaux vannes", "", s.CHECKED),
        # vents, even when classified Sanitary
        (u"Event_Sanitaire", "Sanitary", s.LEFT_OUT),
        (u"\u00c9vent", "Sanitary", s.LEFT_OUT),
        (u"Vent", "OtherPipe", s.LEFT_OUT),
        (u"M14 - \u00c9vent", "Vent", s.LEFT_OUT),
        (u"R\u00e9seau B", "Vent", s.LEFT_OUT),
        (u"Ventilation sanitaire", "Sanitary", s.LEFT_OUT),
        # other services with a drainage word or classification
        (u"Drain de condensat", "OtherPipe", s.LEFT_OUT),
        (u"Condensate Drain", "Sanitary", s.LEFT_OUT),
        (u"Drain", "OtherPipe", s.LEFT_OUT),
        (u"Pluvial", "SupplyHydronic", s.LEFT_OUT),
        (u"Eau chaude sanitaire", "Sanitary", s.LEFT_OUT),
        # water supply, heating, gas and fire are not drainage
        (u"Eau chaude sanitaire", "DomesticHotWater", s.NOT_DRAINAGE),
        (u"Eau chaude sanitaire", "OtherPipe", s.NOT_DRAINAGE),
        (u"Eaux chaudes sanitaires", "OtherPipe", s.NOT_DRAINAGE),
        (u"Eau froide sanitaire", "", s.NOT_DRAINAGE),
        (u"Eau sanitaire", "OtherPipe", s.NOT_DRAINAGE),
        (u"ECS - Recirculation sanitaire", "OtherPipe", s.NOT_DRAINAGE),
        (u"Sanitary Hot Water", "OtherPipe", s.NOT_DRAINAGE),
        (u"Domestic Cold Water", "DomesticColdWater", s.NOT_DRAINAGE),
        (u"Chauffage - Retour", "ReturnHydronic", s.NOT_DRAINAGE),
        (u"Gaz", "OtherPipe", s.NOT_DRAINAGE),
        (u"Protection incendie", "FireProtectWet", s.NOT_DRAINAGE)]:
    decision, reason = s.system_decision(name, classification)
    assert decision == expected, repr((name, classification, decision, reason))
    # Every system left out says why, the others need no reason
    assert bool(reason) == (decision == s.LEFT_OUT), repr((name, reason))
assert s.system_decision(u"Event_Sanitaire", "Sanitary")[1] == s.LEFT_OUT_VENT

# Short-pipe limit: a default, typed text and clear messages
assert s.SlopeSettings().short_limit_mm == 300.0
assert s.validate_settings(s.SlopeSettings(short_limit_mm=u"250,5")) == []
assert s.validate_settings(s.SlopeSettings(short_limit_mm=0)) == []
assert s.validate_settings(s.SlopeSettings(short_limit_mm=-1)) == [
    u"Short-pipe limit (mm): the value cannot be negative."]
assert s.validate_settings(s.SlopeSettings(short_limit_mm=u"x")) == [
    u"Short-pipe limit (mm): 'x' is not a number."]

# Exactly 300 mm is long, also after a unit conversion
assert not s.is_short(300)
assert not s.is_short(299.99999999)
assert not s.is_short((300 / 304.8) * 304.8)
assert s.is_short(299.9)
assert s.is_short(499, s.SlopeSettings(short_limit_mm=u"500"))
# A limit of 0 means no pipe is short
zero = s.SlopeSettings(short_limit_mm=0)
assert not s.is_short(0, zero) and not s.is_short(1, zero)


def measured(tag, percent, length, diameter=50):
    result = pipe(percent, diameter)
    result.update({"tag": tag, "length_mm": length})
    return result


# Only too-flat pipes, split by length, worst first, then longest
items = [measured("a", 1.5, 1000), measured("b", 0.0, 500),
         measured("c", 0.5, 100), measured("d", 1.5, 4000),
         measured("e", 2.0, 100), measured("f", 0.0, 299.0),
         measured("g", 0.0, 800, 100), measured("h", 0.0, 800, None),
         measured("i", 0.5, 300)]
long_pipes, short_pipes = s.split_too_flat(items)
assert [r["tag"] for r in long_pipes] == ["b", "i", "g", "d", "a"], long_pipes
assert [r["tag"] for r in short_pipes] == ["f", "c"], short_pipes
long_pipes, short_pipes = s.split_too_flat(items, zero)
assert len(long_pipes) == 7 and short_pipes == []
assert s.split_too_flat([]) == ([], [])

# Real case: slopes that all show 0.00 are equal, so the longest pipe is first.
# Listed here in the wrong order the report had, flattest first.
lengths = [976, 916, 887, 865, 644, 534, 568, 2210, 1082]
items = [measured(length, index * 0.0005, length)
         for index, length in enumerate(lengths)]
assert set(s.format_slope(r["slope"]) for r in items) == set([u"0.00"])
assert max(r["slope"] for r in items) == 0.004
long_pipes = s.split_too_flat(items)[0]
assert [r["tag"] for r in long_pipes] == [
    2210, 1082, 976, 916, 887, 865, 644, 568, 534], long_pipes
# A difference the report shows still comes before the length
items = [measured("long", 0.01, 5000), measured("flat", 0.0, 400)]
assert [r["tag"] for r in s.split_too_flat(items)[0]] == ["flat", "long"]
# The verdict uses the exact slope: 1.949 shows as 1.95 and is still too flat
assert s.format_slope(1.949) == u"1.95" and status(1.949) == s.TOO_FLAT

# Colours of the 3D view
assert s.colour_group(measured("g", 2.0, 100)) == s.GREEN
assert s.colour_group(measured("g", 2.0, 5000)) == s.GREEN
assert s.colour_group(measured("r", 0.0, 300)) == s.RED
assert s.colour_group(measured("o", 0.0, 299)) == s.ORANGE
assert s.colour_group(measured("r", 0.0, 0, 50), zero) == s.RED
assert s.colour_group(measured("s", 5.0, 100, None)) is None      # skipped
assert s.colour_group({"status": s.SKIPPED}) is None
assert s.COLOURS == {s.GREEN: (38, 176, 98), s.RED: (235, 74, 74),
                     s.ORANGE: (245, 150, 35)}
# The grey of everything that is not a result differs from the result colours
assert s.GREY_LINE == (170, 170, 170) and s.GREY_SURFACE == (225, 225, 225)
assert s.GREY_LINE not in s.COLOURS.values()
assert s.GREY_SURFACE not in s.COLOURS.values()
# The colours agree with the two tables of the report
items = [measured(n, 0.0, n) for n in (10, 299.9, 299.99999999, 300, 900)]
long_pipes, short_pipes = s.split_too_flat(items)
assert all(s.colour_group(r) == s.RED for r in long_pipes)
assert all(s.colour_group(r) == s.ORANGE for r in short_pipes)
assert len(long_pipes) == 3 and len(short_pipes) == 2

# The settings as numbers, for the report
assert s.checked_numbers(typed)["small_minimum_percent"] == 2.5

print("OK: all slope rules")
