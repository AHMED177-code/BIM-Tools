# -*- coding: utf-8 -*-
"""Tests for the support rules, without Revit."""
import math
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "KYN.extension", "lib"))
import support_rules as s


def close(a, b):
    return abs(a - b) < 0.01


def spacing(material, size, **options):
    return s.max_spacing(material, size, **options)["spacing_mm"]


def positions(length, maximum, end=300):
    return s.support_positions(length, maximum,
                               s.SupportSettings(end_distance_mm=end))


def raises(call, error=ValueError):
    try:
        call()
    except error:
        return True
    return False


# Maximum spacing: every row of the default table, sizes in mm
for material, size, expected in [
        (s.STEEL, 15, 2500), (s.STEEL, 101.6, 2500), (s.STEEL, 125, 2500),
        (s.STEEL, 149.9, 2500), (s.STEEL, 149.99999999, 3750),
        (s.STEEL, 150, 3750), (s.STEEL, 152.4, 3750),
        (s.STEEL, (6 / 12.0) * 304.8, 3750),
        (s.STEEL, 2000, 3750), (s.STEEL, 0.1, 2500),
        (s.COPPER_HARD, 6, 2500), (s.COPPER_HARD, 25.4, 2500),
        (s.COPPER_HARD, 25.40000001, 2500), (s.COPPER_HARD, 25.5, 3000),
        (s.COPPER_HARD, 2000, 3000),
        (s.COPPER_SOFT, 10, 2500), (s.COPPER_SOFT, 100, 2500),
        (s.CAST_IRON, 100, 3000), (s.ABS_PVC, 50, 1200), (s.CPVC, 50, 1000),
        (s.PEX, 20, 800)]:
    result = s.max_spacing(material, size)
    assert result["status"] == s.OK, repr((material, size, result))
    assert result["spacing_mm"] == expected, repr((material, size, result))
    assert result["question"] == u"" and result["choices"] == []

# Materials with one value do not need the size
for material in (s.COPPER_SOFT, s.CAST_IRON, s.ABS_PVC, s.CPVC, s.PEX):
    assert s.max_spacing(material, None)["status"] == s.OK
# The others ask for it rather than guessing
for material in (s.STEEL, s.COPPER_HARD, s.COPPER):
    for size in (None, 0, -5, u"abc", float("nan")):
        result = s.max_spacing(material, size)
        assert result["status"] == s.ASK and result["spacing_mm"] is None
        assert result["question"]

# Cast iron: 1 m for short pieces with mechanical joints, with a reminder
assert spacing(s.CAST_IRON, 100, short_pieces=True) == 1000
assert s.max_spacing(s.CAST_IRON, 100)["note"]
assert not s.max_spacing(s.CAST_IRON, 100, short_pieces=True)["note"]
assert not s.max_spacing(s.PEX, 20)["note"]

# Copper of unknown temper: answered only when the temper changes nothing
assert spacing(s.COPPER, 25) == 2500
result = s.max_spacing(s.COPPER, 50)
assert result["status"] == s.ASK and result["spacing_mm"] is None
assert [key for key, label in result["choices"]] == [s.COPPER_HARD,
                                                     s.COPPER_SOFT]
changed = s.SupportSettings(copper_soft_spacing_mm=2000)
assert s.max_spacing(s.COPPER, 25, changed)["status"] == s.ASK

# Unknown material key: ask
for material in (None, u"", "wood"):
    result = s.max_spacing(material, 50)
    assert result["status"] == s.ASK and result["spacing_mm"] is None
    assert [key for key, label in result["choices"]] == s.MATERIAL_CHOICES

# Rod diameter
for size, expected in [
        (1, 6.35), (15, 6.35), (50, 6.35), (50.8, 6.35), (50.80000001, 6.35),
        (50.9, 9.525), (65, 9.525), (101.6, 9.525), (101.60000001, 9.525),
        (101.7, 12.7), (150, 12.7), (2000, 12.7)]:
    result = s.rod_diameter(size)
    assert result == {"status": s.OK, "rod_mm": expected,
                      "question": u""}, repr((size, result))
for size in (None, 0, -1, u"x"):
    result = s.rod_diameter(size)
    assert result["status"] == s.ASK and result["rod_mm"] is None
    assert result["question"]

# Material names: French and English, whole words, no accents or case needed
for name, expected in [
        (u"Steel", s.STEEL), (u"Carbon Steel - Sch 40", s.STEEL),
        (u"Acier galvanis\u00e9", s.STEEL), (u"ACIER_NOIR", s.STEEL),
        (u"Copper", s.COPPER), (u"Cuivre type L", s.COPPER),
        (u"Copper - Hard Temper", s.COPPER_HARD),
        (u"Cuivre \u00e9croui", s.COPPER_HARD),
        (u"Cuivre rigide", s.COPPER_HARD),
        (u"Soft copper", s.COPPER_SOFT), (u"Cuivre recuit", s.COPPER_SOFT),
        (u"Copper hard or soft", s.COPPER),
        (u"Cast Iron", s.CAST_IRON), (u"Fonte", s.CAST_IRON),
        (u"PVC", s.ABS_PVC), (u"pvc - DWV", s.ABS_PVC), (u"ABS", s.ABS_PVC),
        (u"ABS/PVC", s.ABS_PVC), (u"PVC-U", s.ABS_PVC),
        (u"CPVC", s.CPVC), (u"C-PVC", s.CPVC), (u"PVC-C", s.CPVC),
        (u"PVC surchlor\u00e9", s.CPVC),
        (u"PEX", s.PEX), (u"PE-X", s.PEX),
        (u"Poly\u00e9thyl\u00e8ne r\u00e9ticul\u00e9", s.PEX)]:
    result = s.recognise_material(name)
    assert result["status"] == s.OK, repr((name, result))
    assert result["material"] == expected, repr((name, result))
    assert result["question"] == u"" and result["choices"] == []

# Unknown or ambiguous names: ask, never guess
for name in [None, u"", u"   ", u"Default", u"<By Category>", u"Plastic",
             u"Iron", u"Ductile iron", u"Fonte ductile", u"Stainless Steel",
             u"Acier inoxydable", u"PEX-AL-PEX", u"HDPE", u"PE", u"PPR",
             u"Copper coated steel", u"Cuivre ou acier", u"PVC / CPVC",
             u"Copper-Nickel", u"Steelcase", u"Absorber", u"PVC40",
             u"Pipe per spec", u"Aluminium"]:
    result = s.recognise_material(name)
    assert result["status"] == s.ASK, repr((name, result))
    assert result["material"] is None and result["question"]
    assert [key for key, label in result["choices"]] == s.MATERIAL_CHOICES

# Acceptance: 9,000 mm, 1,200 mm maximum: 8 supports every 1,200 mm
assert positions(9000, 1200) == [300, 1500, 2700, 3900, 5100, 6300, 7500,
                                 8700]
# Acceptance: 9,000 mm, 2,400 mm maximum: 5 supports every 2,100 mm
assert positions(9000, 2400) == [300, 2400, 4500, 6600, 8700]
# The defaults use 300 mm ends
assert s.support_positions(9000, 1200) == positions(9000, 1200)
# Typed text with a comma
assert len(s.support_positions(u"9000,0", u"1200,0",
                               s.SupportSettings(end_distance_mm=u"300,0"))) == 8

# Rounding of converted lengths adds or removes no support
converted = (9000 / 304.8) * 304.8
for length in (8999.9999999, 9000.0000001, converted):
    assert len(positions(length, 1200)) == 8, repr(length)
    assert len(positions(length, 2400)) == 5, repr(length)
assert len(positions(9000, 1199.9999999)) == 8
assert len(positions(9000, 1200.0000001)) == 8
# A real extra length does add one
assert len(positions(9000.1, 1200)) == 9

# Acceptance: no longer than both end distances: one support in the middle
assert positions(600, 1200) == [300]
assert positions(400, 1200) == [200]
assert len(positions(599.9999999, 1200)) == 1
assert len(positions(600.0000001, 1200)) == 1
assert close(positions(600.0000001, 1200)[0], 300)

# Minimum gap, 300 mm by default: closer supports become one in the middle
assert s.SupportSettings().minimum_gap_mm == 300


def gapped(length, maximum, gap, end=300):
    return s.support_positions(length, maximum, s.SupportSettings(
        minimum_gap_mm=gap, end_distance_mm=end))


assert s.support_positions(601, 1200) == [300.5]
assert s.support_positions(700, 1200) == [350]
assert s.support_positions(900, 1200) == [300, 600]     # exactly 300 apart
assert len(s.support_positions(899.9999999, 1200)) == 2  # rounding leftover
assert len(s.support_positions(900.0000001, 1200)) == 2
assert s.support_positions(899.9, 1200) == [899.9 / 2]
# A gap of 0 means no minimum: the calculated supports
assert gapped(601, 1200, 0) == [300, 301]
assert gapped(700, 1200, 0) == [300, 400]
assert gapped(899.9, 1200, 0) == [300, 599.9]
# Editable, typed text included
assert gapped(900, 1200, u"300,5") == [450]
# The maximum spacing wins: a middle support would be 350 from each end
assert gapped(700, 200, 300) == gapped(700, 200, 0)
assert len(gapped(700, 200, 300)) > 1
# Middle exactly at the maximum from each end: one support is allowed
assert gapped(700, 350, 300) == [350]
assert len(gapped(700.1, 350, 300)) == 2
# The two examples of the issue do not change
assert len(gapped(9000, 1200, 300)) == 8 and len(gapped(9000, 2400, 300)) == 5
assert s.validate_settings(s.SupportSettings(minimum_gap_mm=0)) == []
assert s.validate_settings(s.SupportSettings(minimum_gap_mm=-1)) == [
    u"Minimum gap between supports (mm): the value cannot be negative."]

# An end distance above the maximum is reduced, so no end gap is too long
assert positions(9000, 800, 1000) == positions(9000, 800, 800)
assert positions(1500, 800, 2000) == [750]
# End distance zero: supports at both ends
assert positions(2400, 1200, 0) == [0, 1200, 2400]
assert positions(100, 1200, 0) == [50]
assert positions(300, 1200, 0) == [0, 300]

# Every case: sorted, inside, even, and no gap above the maximum
for length in [1, 300, 599, 600, 601, 1000, 1800, 1801, 2999.999, 9000,
               12345.6, 100000]:
    for maximum in [200, 800, 1000, 1200, 2500, 3000, 3750]:
        for end in [0, 150, 300, 5000]:
            found = positions(length, maximum, end)
            label = repr((length, maximum, end, found))
            assert found == sorted(found), label
            assert 0 <= found[0] and found[-1] <= length, label
            gaps = [b - a for a, b in zip(found, found[1:])]
            for gap in [found[0], length - found[-1]] + gaps:
                assert gap <= maximum + s.LENGTH_MARGIN_MM, label
            assert not gaps or max(gaps) - min(gaps) < 1e-6, label
            # Closer than the minimum gap only when the maximum requires it
            if gaps and min(gaps) < 300 - s.LENGTH_MARGIN_MM:
                assert length / 2.0 > maximum, label
            # Both end distances are the same
            assert close(found[0], length - found[-1]), label

# Wrong inputs stop instead of giving a result
for length, maximum in [(0, 1200), (-5, 1200), (None, 1200), (9000, 0),
                        (9000, None), (9000, -1), (float("inf"), 1200)]:
    assert raises(lambda: s.support_positions(length, maximum))


def pipe(horizontal, vertical=0.0):
    return s.check_pipe((0.0, 0.0, 0.0), (horizontal, 0.0, vertical))


# Acceptance: skipped when under 300 mm long
for length in (0.0, 100.0, 299.0, 299.9):
    result = pipe(length)
    assert result["status"] == s.SKIPPED, repr(result)
    assert result["reason"] == s.REASON_TOO_SHORT
for length in (300.0, 299.9999999, 300.0000001, (300 / 304.8) * 304.8):
    assert pipe(length)["status"] == s.OK, repr(length)

# Acceptance: skipped when steeper than 10%
assert pipe(1000.0, 100.0)["status"] == s.OK
assert pipe(1000.0, -100.0)["status"] == s.OK
assert pipe(1000.0, 100.0000001)["status"] == s.OK
for rise in (100.1, -100.1, 5000.0):
    result = pipe(1000.0, rise)
    assert result["status"] == s.SKIPPED, repr(result)
    assert result["reason"] == s.REASON_TOO_STEEP
vertical = pipe(0.0, 3000.0)
assert vertical["reason"] == s.REASON_TOO_STEEP
assert vertical["slope_percent"] is None and vertical["length_mm"] == 3000
assert pipe(1000.0, 20.0) == {"status": s.OK, "reason": u"",
                              "length_mm": pipe(1000.0, 20.0)["length_mm"],
                              "slope_percent": 2.0}
# Length is measured along the pipe, in any direction
assert close(s.check_pipe((0, 0, 0), (3000, 4000, 0))["length_mm"], 5000)

# Settings: defaults are valid and match the agreed values
assert s.validate_settings(s.SupportSettings()) == []
numbers = s.checked_numbers()
assert (numbers["end_distance_mm"], numbers["minimum_length_mm"],
        numbers["maximum_slope_percent"]) == (300, 300, 10)
# The fixed rod length is gone: the rod goes up to the anchor
assert "rod_length_mm" not in numbers
assert not hasattr(s, "ROD_LENGTH_MM")
assert raises(lambda: s.SupportSettings(rod_length_mm=500), TypeError)

# Every table value is editable, typed text included
changed = s.SupportSettings(
    steel_large_from_mm=200, steel_small_spacing_mm=u"2000,5",
    steel_large_spacing_mm=3000, copper_hard_small_up_to_mm=50,
    copper_hard_small_spacing_mm=2001, copper_hard_large_spacing_mm=2002,
    copper_soft_spacing_mm=2003, cast_iron_spacing_mm=2004,
    cast_iron_short_spacing_mm=900, abs_pvc_spacing_mm=u"1100",
    cpvc_spacing_mm=901, pex_spacing_mm=701)
for material, size, expected in [
        (s.STEEL, 152.4, 2000.5), (s.STEEL, 200, 3000),
        (s.COPPER_HARD, 50, 2001), (s.COPPER_HARD, 51, 2002),
        (s.COPPER_SOFT, 50, 2003), (s.CAST_IRON, 50, 2004),
        (s.ABS_PVC, 50, 1100), (s.CPVC, 50, 901), (s.PEX, 50, 701)]:
    assert spacing(material, size, settings=changed) == expected
assert spacing(s.CAST_IRON, 50, settings=changed, short_pieces=True) == 900
rods = s.SupportSettings(rod_small_up_to_mm=10, rod_medium_up_to_mm=20,
                         rod_small_mm=9.525, rod_medium_mm=u"12,7",
                         rod_large_mm=15.875)
assert [s.rod_diameter(d, rods)["rod_mm"] for d in (10, 20, 21)] == [
    9.525, 12.7, 15.875]

# Only the four exact inch rods are accepted
assert s.ROD_SIZES == [(u"1/4 in.", 6.35), (u"3/8 in.", 9.525),
                       (u"1/2 in.", 12.7), (u"5/8 in.", 15.875)]
for inches, size in s.ROD_SIZES:
    for value in (size, size + 0.0000001, size - 0.0000001,
                  (size / 304.8) * 304.8):
        assert s.rod_label(value) == inches, repr(value)
        chosen = s.SupportSettings(rod_small_mm=value)
        assert s.validate_settings(chosen) == []
        assert s.checked_numbers(chosen)["rod_small_mm"] == size  # exact
for value in (6, 8, 13, 6.4, 10, 16, 6.35 + 0.01, None, u"", 0):
    assert s.rod_label(value) == u"", repr(value)
for name in ("rod_small_mm", "rod_medium_mm", "rod_large_mm"):
    for value in (6, 8, 13):
        chosen = s.SupportSettings(**{name: value})
        messages = s.validate_settings(chosen)
        assert len(messages) == 1, repr((name, value, messages))
        assert u": {} mm is not an accepted rod size".format(value) in messages[0]
        assert u"1/4 in. (6.35 mm)" in messages[0]
        assert u"5/8 in. (15.875 mm)" in messages[0]
        assert raises(lambda: s.rod_diameter(20, chosen))
limits = s.SupportSettings(minimum_length_mm=500, maximum_slope_percent=u"1,5")
assert s.check_pipe((0, 0, 0), (499, 0, 0), limits)["status"] == s.SKIPPED
assert s.check_pipe((0, 0, 0), (1000, 0, 20), limits)["status"] == s.SKIPPED

# Changing one object never changes the defaults
changed = s.SupportSettings()
changed.pex_spacing_mm = 1
assert s.SupportSettings().pex_spacing_mm == 800
assert raises(lambda: s.SupportSettings(pex_spacing=1), TypeError)

# Clear messages for wrong settings
assert s.validate_settings(s.SupportSettings(pex_spacing_mm=0)) == [
    u"PEX: maximum spacing (mm): the value must be above zero."]
assert s.validate_settings(s.SupportSettings(end_distance_mm=-1)) == [
    u"Distance from each pipe end (mm): the value cannot be negative."]
assert s.validate_settings(s.SupportSettings(rod_small_mm=u"abc")) == [
    u"Small rod diameter (mm): 'abc' is not a number."]
for wrong in (None, u"", u"1,000.5", u"nan", u"inf", True, []):
    assert len(s.validate_settings(
        s.SupportSettings(cpvc_spacing_mm=wrong))) == 1, repr(wrong)
assert len(s.validate_settings(
    s.SupportSettings(rod_small_up_to_mm=200))) == 1
assert s.validate_settings(s.SupportSettings(end_distance_mm=0)) == []
# Wrong settings are never used silently
wrong = s.SupportSettings(pex_spacing_mm=u"x")
for call in (lambda: s.max_spacing(s.PEX, 20, wrong),
             lambda: s.rod_diameter(20, wrong),
             lambda: s.support_positions(1000, 800, wrong),
             lambda: s.check_pipe((0, 0, 0), (1, 0, 0), wrong)):
    assert raises(call)

# ---------------------------------------------------------------------------
# Anchor height
# ---------------------------------------------------------------------------

# Listed out of order on purpose
LEVELS = [(u"Level 3", 7000.0), (u"Level 1", 0.0), (u"Level 2", 4000.0)]


def anchor(axis, levels=LEVELS, thickness=200, minimum=100, slab=None):
    return s.anchor_height(axis, levels, thickness, minimum, slab)


def skipped(result, reason):
    assert result["status"] == s.SKIPPED, repr(result)
    assert result["reason"] == reason, repr(result)
    assert result["anchor_mm"] is None and result["above_axis_mm"] is None
    return True


# Acceptance: axis 2850, level 4000, slab 200: anchor 3800, 950 above
assert anchor(2850) == {"status": s.OK, "anchor_mm": 3800.0,
                        "above_axis_mm": 950.0, "method": s.METHOD_LEVEL,
                        "level_name": u"Level 2", "reason": u""}
# The caller decides per support: a sloped pipe changes the rod, not the anchor
assert [anchor(h)["above_axis_mm"] for h in (2850, 2900)] == [950, 900]
assert anchor(4500)["level_name"] == u"Level 3"
assert anchor(-500)["level_name"] == u"Level 1"
assert anchor(2850, thickness=u"200,5")["anchor_mm"] == 3799.5

# A slab always wins over a level, and needs no thickness
for thickness in (200, None, u"", u"abc", 0, -1):
    result = anchor(2850, thickness=thickness, slab=3500)
    assert result == {"status": s.OK, "anchor_mm": 3500.0,
                      "above_axis_mm": 650.0, "method": s.METHOD_SLAB,
                      "level_name": u"", "reason": u""}, repr(result)
# Even higher than the level method, or with no level at all
assert anchor(2850, slab=4300)["anchor_mm"] == 4300
assert anchor(2850, levels=[], slab=3500)["status"] == s.OK
# A real slab at or below the axis does not fall back to the levels
for slab in (2850, 2850.0000001, 2800):
    result = anchor(2850, slab=slab)
    assert skipped(result, s.REASON_IN_SLAB)
    assert result["method"] == s.METHOD_SLAB
assert skipped(anchor(2850, slab=2900), s.REASON_TOO_CLOSE)

# No level above: top storey, level at the pipe height, or no level
assert skipped(anchor(7500), s.REASON_NO_LEVEL_ABOVE)
assert skipped(anchor(2850, levels=[]), s.REASON_NO_LEVEL_ABOVE)
for axis in (7000, 6999.9999999, 7000.0000001, (7000 / 304.8) * 304.8):
    assert skipped(anchor(axis), s.REASON_NO_LEVEL_ABOVE), repr(axis)
# A pipe at a level, also after a unit conversion, uses the next one
for axis in (4000, 3999.9999999, 4000.0000001, (4000 / 304.8) * 304.8):
    assert anchor(axis)["level_name"] == u"Level 3", repr(axis)
# No level above is said first: a thickness would not help
assert skipped(anchor(7500, thickness=None), s.REASON_NO_LEVEL_ABOVE)

# Thickness missing or invalid
for thickness in (None, u"", u"  ", u"abc", 0, u"0", -200, float("nan"), True):
    result = anchor(2850, thickness=thickness)
    assert skipped(result, s.REASON_NO_THICKNESS), repr(thickness)
    assert result["level_name"] == u"Level 2"

# Inside or above the assumed slab: 30 mm below the level, never the next one
for axis in (3970, 3800, 3800.0000001, 3799.9999999, 3850, 3999):
    result = anchor(axis)
    assert skipped(result, s.REASON_IN_SLAB), repr((axis, result))
    assert result["level_name"] == u"Level 2"

# Too close for the smallest rod, which the caller gives
assert anchor(3700, minimum=100)["status"] == s.OK            # exactly 100
assert anchor(3700.0000001, minimum=100)["status"] == s.OK    # rounding
assert skipped(anchor(3700.1, minimum=100), s.REASON_TOO_CLOSE)
assert skipped(anchor(2850, minimum=951), s.REASON_TOO_CLOSE)
assert anchor(3799, minimum=0)["status"] == s.OK
assert len(set([s.REASON_NO_LEVEL_ABOVE, s.REASON_NO_THICKNESS,
                s.REASON_IN_SLAB, s.REASON_TOO_CLOSE])) == 4

# Wrong heights from the tool itself stop instead of giving a result
for call in (lambda: anchor(None),
             lambda: anchor(2850, levels=[(u"A", None)]),
             lambda: anchor(2850, minimum=None),
             lambda: anchor(2850, minimum=-1),
             lambda: anchor(2850, slab=u"abc")):
    assert raises(call)

# Slab thickness: clear messages, no default
for value in (200, 200.5, u"200", u"200,5", u"200.5"):
    assert s.validate_slab_thickness(value) == [], repr(value)
for value in (None, u"", u"  "):
    assert s.validate_slab_thickness(value) == [
        u"Slab thickness (mm): enter a value. There is no default."]
for value in (0, u"0", -5, u"-5"):
    assert s.validate_slab_thickness(value) == [
        u"Slab thickness (mm): the value must be above zero."]
assert s.validate_slab_thickness(u"abc") == [
    u"Slab thickness (mm): 'abc' is not a number."]
assert "slab_thickness_mm" not in s.checked_numbers()

# ---------------------------------------------------------------------------
# Metric size to nominal inch size
# ---------------------------------------------------------------------------
for metric, inches in [(15, 0.5), (20, 0.75), (25, 1), (32, 1.25), (40, 1.5),
                       (50, 2), (65, 2.5), (80, 3), (100, 4), (125, 5),
                       (150, 6), (200, 8)]:
    exact = inches * 25.4
    for size in (metric, metric + 0.0000001, metric - 0.0000001, exact,
                 (exact / 304.8) * 304.8):
        assert s.nominal_inch_size(size) == {
            "status": s.OK, "size_mm": exact, "inches": inches,
            "reason": u""}, repr((metric, size))
# Anything else gives a reason, never the nearest size
for size in (None, 0, -15, u"abc", 10, 14.9, 15.1, 24, 26, 90, 88.9, 99, 101,
             250, 254, 300, float("nan")):
    assert s.nominal_inch_size(size) == {
        "status": s.SKIPPED, "size_mm": None, "inches": None,
        "reason": s.REASON_SIZE_NOT_LISTED}, repr(size)
# The converted size still falls in the right rows of the tables
assert spacing(s.STEEL, s.nominal_inch_size(150)["size_mm"]) == 3750
assert spacing(s.STEEL, s.nominal_inch_size(125)["size_mm"]) == 2500
assert s.rod_diameter(s.nominal_inch_size(100)["size_mm"])["rod_mm"] == 9.525
assert s.rod_diameter(s.nominal_inch_size(50)["size_mm"])["rod_mm"] == 6.35

# ---------------------------------------------------------------------------
# Typed numbers that can be read two ways
# ---------------------------------------------------------------------------
for text in (u"1,200", u"1,000.5", u" 2,500 ", u"0,125"):
    assert u"ambiguous" in s.check_typed(u"Spacing", text), text
for text in (u"", u"1200", u"1.200", u"1,5", u"12,50", u"1,2000", u"abc"):
    assert s.check_typed(u"Spacing", text) == u"", text

# ---------------------------------------------------------------------------
# Families
# ---------------------------------------------------------------------------
F260 = u"Anvil CS Fig-260 Adj Clevis Hanger Galv Finish"
BIBBY = u"bibby cs steel support hanger"
for name in (F260, F260.upper(), u"anvil cs  fig-260 adj clevis hanger galv "
             u"finish 2", F260 + u"1", F260 + u" (3)"):
    assert s.family_sizes(name) is not None, name
assert s.family_sizes(u"Anvil Fig 260") is None
usable, rejected = s.sort_families([
    BIBBY, u"p1000t-gr unistrut pipe hanger 1 5_8", u"Wall support", u"Door",
    u"My Clevis", F260])
assert usable == [F260, BIBBY]
assert rejected == [(u"My Clevis", s.REASON_FAMILY_UNKNOWN),
                    (u"Wall support", s.REASON_FAMILY_UNKNOWN),
                    (u"p1000t-gr unistrut pipe hanger 1 5_8",
                     s.REASON_FAMILY_STRUT)]
# Measured heights, rounded up, one for each hanger size the family has
assert [s.smallest_height(F260, d) for d in (15, 50, 65, 80, 150, 152.4)] == [
    81, 109, 129, 146, 202, 202]
assert [s.smallest_height(F260, i * 25.4) for i in (3.5, 4, 5, 8, 10, 12)] == [
    154, 167, 192, 238, 276, 319]
FIG69 = u"anvil cs fig 69 adj swivel ring galv finish"
ASC = u"asc cs ct-65 light duty adjustable clevis hanger"
COOPER = u"cooper b_line fig b3100 std clevis hanger"
FIG65 = u"Anvil CS Fig 65 Light Duty Adj Clevis Hanger Plain Finish"
# The whole table measured in Revit, top above the axis, rounded up (None: no size)
for inches, row in [
        (2.5, (129, 125, 105, 123, 123, None)),
        (3.5, (154, 159, None, 152, None, None)),
        (4, (167, 165, 135, 166, 152, 133)),
        (5, (192, 181, 152, None, None, 183)),
        (6, (202, 202, 186, None, None, 221)),
        (8, (238, 240, 227, None, None, None)),
        (10, (276, 273, None, None, None, None)),
        (12, (319, 308, None, None, None, None))]:
    got = tuple(s.smallest_height(name, inches * 25.4)
                for name in (F260, COOPER, FIG69, FIG65, ASC, BIBBY))
    assert got == row, (inches, got)
assert [d for d in (15, 50, 65, 80, 100, 125, 150)
        if s.smallest_height(BIBBY, d) is not None] == [50, 80, 100, 125, 150]
assert s.smallest_height(ASC, 150) is None
assert s.smallest_height(F260, 175) is None
# Openings measured in Revit, the same for every family
assert [o for d, i, o in s.HANGER_SIZES] == [
    21.3, 26.7, 33.4, 42.2, 48.3, 60.3, 73.0, 88.9, 101.6, 114.3, 141.3,
    168.3, 219.1, 273.1, 323.9]
assert s.smallest_height(u"unknown", 50) is None

# ---------------------------------------------------------------------------
# Underside of a real slab
# ---------------------------------------------------------------------------
HERE = s.THIS_MODEL


def pick(*segments):
    return s.pick_underside(list(segments), 2850)


assert pick() is None
assert pick((0, 200, HERE)) is None                            # floor below
assert pick((2650, 2850, HERE)) is None                        # pipe on top
assert pick((6800, 7000, HERE), (3800, 4000, u"S.rvt"), (0, 200, HERE)) == (
    3800, u"S.rvt")
assert pick((2800, 3000, HERE), (3800, 4000, HERE)) == (2800, HERE)  # inside
# Same underside: this model first, then the link name, in any reading order
tied = [(3800, 4000, u"B.rvt"), (3800.0000001, 3900, u"A.rvt"),
        (3799.9999999, 3820, u"C.rvt")]
for order in (tied, tied[::-1], tied[1:] + tied[:1]):
    assert pick(*order)[1] == u"A.rvt", order
    assert pick(*(order + [(3800.0000001, 4000, HERE)]))[1] == HERE
# A real difference still wins over the file order
assert pick((3800, 4000, HERE), (3799.9, 3900, u"A.rvt")) == (3799.9, u"A.rvt")

# Link names without the number of the copy
for name in (u"Structure.rvt : 3 : location <Not Shared>", u"Structure.rvt : 12",
             u"Structure.rvt : 1 : emplacement <Non partag\u00e9>",
             u"Structure.rvt"):
    assert s.short_link_name(name) == u"Structure.rvt", name
assert s.short_link_name(u"Block 2 - A.rvt : 4 : location X") == u"Block 2 - A.rvt"

# ---------------------------------------------------------------------------
# Maximum height from the pipe axis to the anchor, 1500 mm by default
# ---------------------------------------------------------------------------
assert s.SupportSettings().maximum_height_mm == 1500
assert s.validate_settings(s.SupportSettings(maximum_height_mm=u"1800,5")) == []
for wrong in (0, -1):
    assert len(s.validate_settings(
        s.SupportSettings(maximum_height_mm=wrong))) == 1
# Level method: level 4000, slab 200, so the anchor is at 3800
for axis in (2300, 2299.9999999, 2300.0000001):
    assert anchor(axis)["status"] == s.OK, repr(axis)
result = anchor(2299.9)
assert skipped(result, s.REASON_TOO_FAR)
assert (result["method"], result["level_name"]) == (s.METHOD_LEVEL, u"Level 2")
# Real slab
assert anchor(2850, slab=4350)["above_axis_mm"] == 1500
assert anchor(2850, slab=4350.0000001)["status"] == s.OK
result = anchor(2850, slab=4350.1)
assert skipped(result, s.REASON_TOO_FAR) and result["method"] == s.METHOD_SLAB
# Edited limit
assert s.anchor_height(2000, LEVELS, 200, 100, None, 1800)["status"] == s.OK
assert skipped(s.anchor_height(2850, LEVELS, 200, 100, None, 900),
               s.REASON_TOO_FAR)
# The order of the checks: inside the slab, too close, then too far
assert skipped(s.anchor_height(3900, LEVELS, 200, 100, 3800, 50),
               s.REASON_IN_SLAB)
assert skipped(s.anchor_height(3750, LEVELS, 200, 100, None, 20),
               s.REASON_TOO_CLOSE)
for maximum in (0, -1, None):
    assert raises(lambda: s.anchor_height(2850, LEVELS, 200, 100, None,
                                          maximum))

# ---------------------------------------------------------------------------
# One whole pipe
# ---------------------------------------------------------------------------


def one(z=2850, length=9000, dia=50, material=s.ABS_PVC, family=F260,
        thickness=200, slab=None, settings=None, **extra):
    info = {"start": (0.0, 0.0, z), "end": (float(length), 0.0, z),
            "diameter_mm": dia, "material": material}
    info.update(extra)
    return s.calculate_pipe(info, family, LEVELS, thickness, settings,
                            slab_above=slab)


row = one()
assert row["status"] == s.OK and row["reason"] == u""
assert (len(row["supports"]), row["with_anchor"], row["without_anchor"]) == (
    8, 8, 0)
assert (row["max_spacing_mm"], row["actual_spacing_mm"]) == (1200, 1200)
assert row["shortest_mm"] == row["longest_mm"] == 950
assert row["methods"] == [s.METHOD_LEVEL] and row["level_names"] == [u"Level 2"]
assert row["rod_mm"] == 6.35 and row["pipe_size_mm"] == 50.8
assert (row["pipe_inches"], row["hanger_inches"], row["insulation_mm"]) == (
    2.0, 2.0, 0.0)
assert row["supports"][1]["point"] == (1500, 0, 2850)
assert row["supports"][1]["position_mm"] == 1500
# A sloped pipe: a different height at each support
sloped = s.calculate_pipe(
    {"start": (0, 0, 2000), "end": (9000, 0, 2450), "diameter_mm": 50,
     "material": s.ABS_PVC}, F260, LEVELS, 200)
# 9 supports (the length is along the slope). Only the higher end is within
# 1500 mm: from 1785 down to 1365 above the axis
assert (sloped["with_anchor"], sloped["without_anchor"]) == (3, 6)
assert [x["status"] for x in sloped["supports"]] == [s.SKIPPED] * 6 + [s.OK] * 3
assert sloped["reasons"] == {s.REASON_TOO_FAR: 6}
assert abs(sloped["shortest_mm"] - 1365) < 0.1
assert abs(sloped["longest_mm"] - 1470) < 0.1
# Real slab for half the pipe only: both methods
mixed = one(slab=lambda x, y, z: (3500, u"S.rvt") if x < 4000 else None)
assert mixed["methods"] == [s.METHOD_SLAB, s.METHOD_LEVEL]
assert (mixed["shortest_mm"], mixed["longest_mm"]) == (650, 950)
assert mixed["notes"] == []
assert mixed["slab_sources"] == [u"S.rvt"]
assert [x["slab_source"] for x in mixed["supports"]] == [u"S.rvt"] * 4 + [u""] * 4
assert s.slab_use([mixed]) == [(u"S.rvt", 4)]
two = one(slab=lambda x, y, z: (3500, u"A.rvt" if x < 4000 else HERE))
assert two["slab_sources"] == [HERE, u"A.rvt"]
assert s.slab_use([two, mixed, one()]) == [(HERE, 4), (u"A.rvt", 4),
                                           (u"S.rvt", 4)]
# A slab above the next level is kept and noted once
high = one(slab=lambda x, y, z: (6800, HERE))
assert high["reasons"] == {s.REASON_TOO_FAR: 8}
assert high["notes"] == [s.NOTE_OPENING] and high["slab_sources"] == [HERE]
assert s.slab_use([high]) == []          # nothing is anchored on it
assert one(slab=lambda x, y, z: (6800, HERE), settings=s.SupportSettings(
    maximum_height_mm=4000))["shortest_mm"] == 3950
# A limit below what the family needs: said for the pipe (Fig. 260 DN50: 109)
low = one(settings=s.SupportSettings(maximum_height_mm=108))
assert low["status"] == s.SKIPPED and low["reason"] == s.REASON_LIMIT_TOO_LOW
assert low["supports"] == []
limit = one(settings=s.SupportSettings(maximum_height_mm=109))
assert limit["status"] == s.OK and limit["reasons"] == {s.REASON_TOO_FAR: 8}
# Pipe inside a real slab
inside = one(slab=lambda x, y, z: (2800, HERE))
assert inside["status"] == s.OK and inside["without_anchor"] == 8
assert inside["reasons"] == {s.REASON_IN_SLAB: 8}
assert inside["shortest_mm"] is None
# No thickness: listed, except under a real slab
assert one(thickness=None)["reasons"] == {s.REASON_NO_THICKNESS: 8}
assert one(thickness=None,
           slab=lambda x, y, z: (3800, HERE))["with_anchor"] == 8
# Skipped pipes
for changes, reason in [
        ({"length": 299}, s.REASON_TOO_SHORT), ({"dia": None},
         s.REASON_NO_DIAMETER), ({"dia": 90}, s.REASON_SIZE_NOT_LISTED),
        ({"dia": 125, "family": FIG65}, s.REASON_SIZE_NOT_IN_FAMILY),
        ({"material": None}, s.REASON_NO_MATERIAL),
        ({"reason": u"Revit could not read this pipe"},
         u"Revit could not read this pipe"),
        ({"start": None}, s.REASON_NO_LINE)]:
    row = one(**changes)
    assert row["status"] == s.SKIPPED and row["reason"] == reason, repr(row)
    assert row["supports"] == [] and row["with_anchor"] == 0
assert s.pipe_totals([one(), inside, one(length=100)]) == {
    "pipes": 3, "with_anchor": 8, "without_anchor": 8, "skipped": 1}

# ---------------------------------------------------------------------------
# Placing: the numbers used while creating the supports
# ---------------------------------------------------------------------------
assert s.SUPPORT_GUID != s.STORAGE_GUID
assert s.already_placed_reason(3) == u"Already has 3 support(s) placed by this tool"
for value, text in [(200, u"200"), (200.0, u"200"), (u"200,5", u"200.5"),
                    (u"200.125", u"200.125")]:
    assert s.stored_thickness(value) == text, repr(value)
# Rod: from the measured height of a 25 mm rod, never below 25 mm
assert s.first_rod(950, 109) == 866
assert s.first_rod(109, 109) == 25 and s.first_rod(108.9999999, 109) == 25
assert s.corrected_rod(866, 12.5) == 878.5 and s.corrected_rod(866, -6) == 860
assert s.corrected_rod(30, -20) == 25
for error, off in [(0, False), (5, False), (-5, False), (5.0000001, False),
                   (5.1, True), (-5.1, True), (None, True)]:
    assert s.rod_is_off(error) == off, repr(error)
# Removed: not measured, or above the anchor. A short rod stays
for error, gone in [(0, False), (5, False), (5.0000001, False), (5.1, True),
                    (30, True), (-5.1, False), (-300, False), (None, True)]:
    assert s.rod_must_go(error) == gone, repr(error)
# Turn: the wide side of a support, along X at angle 0, ends up ACROSS the pipe
DIAGONAL = 0.7071
for end, wide, turn in [
        ((100, 0, 0), (0, 1), 1.5708),          # along X
        ((-100, 0, 0), (0, 1), 1.5708),         # reversed
        ((0, 100, 0), (1, 0), 0),               # along Y
        ((0, -100, 0), (1, 0), 0),              # reversed
        ((100, 100, 0), (DIAGONAL, -DIAGONAL), -0.7854),
        ((-100, -100, 0), (DIAGONAL, -DIAGONAL), -0.7854),
        ((-100, 100, 0), (DIAGONAL, DIAGONAL), 0.7854),
        ((100, -100, 0), (DIAGONAL, DIAGONAL), 0.7854),
        ((100, 0, 40), (0, 1), 1.5708),         # sloped: only the plan counts
        ((0, 100, -40), (1, 0), 0)]:
    for start in ((0, 0, 0), (5000, -300, 2850)):
        finish = tuple(a + b for a, b in zip(start, end))
        angle = s.pipe_angle(start, finish)
        assert close(angle, turn), (end, angle)
        assert -1.5709 < angle <= 1.5709, (end, angle)
        x, y = math.cos(angle), math.sin(angle)
        assert close(x, wide[0]) and close(y, wide[1]), (end, x, y)
        assert abs(x * end[0] + y * end[1]) < 1e-6, end   # across the pipe
# What the confirmation says
assert s.placing_plan([one(), inside, one(length=100)]) == {
    "supports": 8, "pipes": 1, "left_out": 8, "skipped": 1}
assert one()["start"] == (0, 0, 2850) and one()["end"] == (9000, 0, 2850)
# A pipe already supported is skipped with its reason
done = one(reason=s.already_placed_reason(8))
assert done["status"] == s.SKIPPED and done["supports"] == []

# ---------------------------------------------------------------------------
# What each placed support remembers
# ---------------------------------------------------------------------------

assert s.STATE_GUID not in (s.SUPPORT_GUID, s.STORAGE_GUID)
assert s.STATE_SCHEMA_NAME not in (s.SUPPORT_SCHEMA_NAME, s.STORAGE_SCHEMA_NAME)


def state_text(**changes):
    values = {
        "family_name": F260, "settings": s.SupportSettings(),
        "slab_thickness_mm": u"200,5", "material": s.ABS_PVC,
        "short_pieces": False, "position": 3, "point": (1800.0, 0.0, 2850.0),
        "anchor_mm": 3800.0, "pipe_start": (0, 0, 2850),
        "pipe_end": (9000, 0, 2850), "pipe_inches": 2.0,
        "hanger_inches": 4.0, "insulation_mm": 25.0,
        "outside_diameter_mm": 60.5}
    values.update(changes)
    return s.support_state_text(**values)


text = state_text()
# Plain ASCII, one line, keys in order
assert all(32 <= ord(c) < 127 for c in text)
assert text.startswith(u'{"anchor_mm":3800.0,"family":"Anvil CS Fig-260')
data = s.read_support_state(text)["data"]
assert data["version"] == 1 and data["family"] == F260 and data["position"] == 3
assert data["slab_thickness_mm"] == 200.5 and data["material"] == s.ABS_PVC
assert data["temper"] is None and data["short_pieces"] is False
assert data["point_mm"] == (1800.0, 0.0, 2850.0) and data["anchor_mm"] == 3800.0
assert data["pipe_start_mm"] == (0.0, 0.0, 2850.0)
assert data["pipe_end_mm"] == (9000.0, 0.0, 2850.0)
assert (data["pipe_inches"], data["hanger_inches"], data["insulation_mm"],
        data["outside_diameter_mm"]) == (2.0, 4.0, 25.0, 60.5)
# A bare pipe: hanger of the pipe size, outside diameter optional
bare = s.read_support_state(state_text(
    hanger_inches=2.0, insulation_mm=0, outside_diameter_mm=None))["data"]
assert bare["insulation_mm"] == 0 and bare["outside_diameter_mm"] is None
assert s.checked_numbers(data["settings"]) == s.checked_numbers()

# Every setting comes back exactly, typed or computed values included
changed = s.SupportSettings(
    steel_small_spacing_mm=10000.0 / 7, end_distance_mm=0.1 + 0.2,
    abs_pvc_spacing_mm=u"1199,9999999999998", rod_small_mm=15.875,
    minimum_gap_mm=0, pex_spacing_mm=u"800,5")
back = s.read_support_state(state_text(settings=changed))["data"]["settings"]
assert s.checked_numbers(back) == s.checked_numbers(changed)
assert back.end_distance_mm == 0.30000000000000004 and back.minimum_gap_mm == 0
assert back.rod_small_mm == 15.875 and back.pex_spacing_mm == 800.5

# A text written by IronPython 3.4 (17 digits) reads the same everywhere
for written in (u"6.35", u"6.3499999999999996"):
    spelled = re.sub(u'"rod_small_mm":[0-9.]+',
                     u'"rod_small_mm":' + written, text)
    assert s.read_support_state(spelled)["data"][
        "settings"].rod_small_mm == 6.35

# Material and temper, short pieces, no thickness, accents in a family name
other = state_text(material=s.COPPER_SOFT, short_pieces=True,
                   slab_thickness_mm=None)
data = s.read_support_state(other)["data"]
assert data["temper"] == u"soft" and data["short_pieces"] is True
assert data["slab_thickness_mm"] is None
assert s.read_support_state(state_text(material=s.COPPER_HARD))["data"][
    "temper"] == u"hard"
accented = text.replace(u"Galv Finish", u"Galv Finish\\u00a0")
assert s.read_support_state(accented)["ok"]
assert s._ascii(u"a\u00e9\u2014") == u"a\\u00e9\\u2014"


def why(damaged):
    answer = s.read_support_state(damaged)
    assert answer["ok"] is False and answer["data"] is None, damaged
    return answer["reason"]


def edited(old, new):
    assert text.count(old) == 1, old
    return why(text.replace(old, new))


assert why(None) == s.REASON_NO_STATE and why(u"") == s.REASON_NO_STATE
for damaged in [u"not json", text[:-1], text[:40], u"[1, 2]", u"12", u"null",
                u'"text"', u"{}", u"[" * 100000, u"x" * 100000, 12]:
    assert why(damaged).startswith(s.REASON_STATE_DAMAGED), damaged[:30] \
        if hasattr(damaged, "replace") else damaged
assert edited(u'"version":1', u'"version":2') == (
    s.REASON_STATE_VERSION + u": 2")
assert edited(u'"version":1', u'"version":true') == s.REASON_STATE_DAMAGED
assert edited(u'"version":1', u'"version":"1"') == s.REASON_STATE_DAMAGED

# A missing or invalid value names what is wrong
for old, new, name in [
        (u'"pex_spacing_mm":800.0,', u"", u"pex_spacing_mm"),
        (u'"pex_spacing_mm":800.0,', u'"pex_spacing_mm":"800",',
         u"pex_spacing_mm"),
        (u'"pex_spacing_mm":800.0,', u'"pex_spacing_mm":NaN,',
         u"pex_spacing_mm"),
        (u'"pex_spacing_mm":800.0,', u'"pex_spacing_mm":800.0,"other":1,',
         u"other"),
        (u'"family":"' + F260 + u'",', u"", u"family"),
        (u'"pipe_inches":2.0,', u'"pipe_inches":3.5,', u"pipe_inches"),
        (u'"hanger_inches":4.0,', u'"hanger_inches":null,', u"hanger_inches"),
        (u'"hanger_inches":4.0,', u'"hanger_inches":1.5,', u"hanger_inches"),
        (u'"insulation_mm":25.0,', u'"insulation_mm":-1,', u"insulation_mm"),
        # bare, but with a larger hanger
        (u'"insulation_mm":25.0,', u'"insulation_mm":0,', u"hanger_inches"),
        (u'"outside_diameter_mm":60.5,', u'"outside_diameter_mm":null,',
         u"outside_diameter_mm"),
        (u'"outside_diameter_mm":60.5,', u'"outside_diameter_mm":0,',
         u"outside_diameter_mm"),
        (u'"material":"abs_pvc",', u'"material":"wood",', u"material"),
        (u'"material":"abs_pvc",', u'"material":["abs_pvc"],', u"material"),
        (u'"temper":null', u'"temper":"soft"', u"temper"),
        (u'"short_pieces":false,', u'"short_pieces":0,', u"short_pieces"),
        (u'"position":3', u'"position":0', u"position"),
        (u'"position":3', u'"position":2.5', u"position"),
        (u'"anchor_mm":3800.0,', u'"anchor_mm":null,', u"anchor_mm"),
        (u'"slab_thickness_mm":200.5,', u"", u"slab_thickness_mm"),
        (u'"slab_thickness_mm":200.5,', u'"slab_thickness_mm":-1,',
         u"slab_thickness_mm"),
        (u'"point_mm":[1800.0,0.0,2850.0]', u'"point_mm":[1800.0,0.0]',
         u"point_mm"),
        (u'"pipe_start_mm":[0.0,0.0,2850.0]', u'"pipe_start_mm":null',
         u"pipe_start_mm"),
        (u'"pipe_end_mm":[9000.0,0.0,2850.0]',
         u'"pipe_end_mm":[9000.0,"0",2850.0]', u"pipe_end_mm")]:
    assert edited(old, new) == s.REASON_STATE_VALUE + u": " + name, (old, new)

# A family or a setting no longer accepted
assert edited(F260, u"some other hanger").startswith(s.REASON_STATE_FAMILY)
assert edited(u'"hanger_inches":4.0', u'"hanger_inches":7.0').startswith(
    s.REASON_STATE_FAMILY)
# A text without the sizes of this version is damaged
for key in (u'"pipe_inches":2.0,', u'"hanger_inches":4.0,',
            u'"insulation_mm":25.0,', u'"outside_diameter_mm":60.5,'):
    assert edited(key, u"").startswith(s.REASON_STATE_DAMAGED), key
assert edited(u'"pex_spacing_mm":800.0,', u'"pex_spacing_mm":-5,').startswith(
    s.REASON_STATE_SETTING + u": PEX")
assert edited(u'"rod_large_mm":', u'"rod_large_mm":8.0,"rod_x":').startswith(
    s.REASON_STATE_VALUE)

# Nothing unreadable is ever written
for bad in [{"family_name": u"some other hanger"}, {"position": 0},
            {"material": None}, {"hanger_inches": 7.0},
            {"pipe_inches": 7.0}, {"outside_diameter_mm": None},
            {"slab_thickness_mm": u"abc"}, {"anchor_mm": float("nan")},
            {"settings": s.SupportSettings(pex_spacing_mm=0)}]:
    assert raises(lambda: state_text(**bad)), bad

# ---------------------------------------------------------------------------
# The hanger around the insulation
# ---------------------------------------------------------------------------


def hanger(family, inches, outside, insulation):
    return s.hanger_size(family, inches, outside, insulation)


# Example: 101.6 + 2 x 25 = 151.6 mm, a 6 in. hanger
found = hanger(F260, 4.0, 101.6, 25)
assert (found["status"], found["inches"]) == (s.OK, 6.0)
assert abs(found["needed_mm"] - 151.6) < 1e-9
# Bare: the nominal size, even when a smaller opening would fit (DN40 copper)
for insulation in (None, 0, 0.0000001, -1):
    found = hanger(F260, 1.5, 38.1, insulation)
    assert (found["inches"], found["needed_mm"]) == (1.5, None), insulation
assert hanger(F260, 4.0, 101.6, 0)["inches"] == 4.0
assert hanger(F260, 4.0, None, None)["inches"] == 4.0
# Exact borders of every opening, pipe of 1/2 in.
sizes = [i for d, i, o in s.HANGER_SIZES]
for index, (metric, inches, opening) in enumerate(s.HANGER_SIZES):
    for needed in (opening, opening + 0.0000001):
        assert hanger(F260, 0.5, needed - 2, 1)["inches"] == inches, needed
    larger = hanger(F260, 0.5, opening - 2 + 0.01, 1)
    if index + 1 < len(sizes):
        assert larger["inches"] == sizes[index + 1], opening
    else:                                     # beyond 12 in.
        assert larger["status"] == s.SKIPPED
        assert u"323.9 mm needed" in larger["reason"]
# Never below the nominal size, however thin the insulation
assert hanger(F260, 1.5, 38.1, 1)["inches"] == 1.5
# A size the family lacks is skipped over: Fig. 69 has no 3 1/2 in.
assert hanger(F260, 3.0, 88.9, 6)["inches"] == 3.5
assert hanger(FIG69, 3.0, 88.9, 6)["inches"] == 4.0
# Fig. 65 and ASC stop at 4 in.: the reason names the needed diameter
for family in (FIG65, ASC):
    assert hanger(family, 4.0, 101.6, 6)["inches"] == 4.0
    refused = hanger(family, 4.0, 101.6, 25)
    assert refused["status"] == s.SKIPPED and refused["inches"] is None
    assert refused["reason"] == s.REASON_NO_HANGER.format(151.6)
    assert u"151.6 mm needed" in refused["reason"]
# The pipe size may be missing for a bare pipe and fine once insulated
assert hanger(BIBBY, 2.5, 73.0, 0)["reason"] == s.REASON_SIZE_NOT_IN_FAMILY
assert hanger(BIBBY, 2.5, 73.0, 10)["inches"] == 4.0
assert hanger(F260, 4.0, None, 25)["reason"] == s.REASON_NO_OUTSIDE_DIAMETER
assert hanger(F260, 4.0, 0, 25)["reason"] == s.REASON_NO_OUTSIDE_DIAMETER


def insulated(family=F260, size=100, outside=101.6, insulation=25.0,
              axis=2850, **options):
    pipe = {"start": (0, 0, axis), "end": (9000, 0, axis),
            "diameter_mm": size, "material": s.ABS_PVC,
            "outside_diameter_mm": outside, "insulation_mm": insulation}
    return s.calculate_pipe(pipe, family, LEVELS, 200, **options)


wrapped, naked = insulated(), insulated(insulation=None)
assert (wrapped["pipe_inches"], wrapped["hanger_inches"]) == (4.0, 6.0)
assert (naked["pipe_inches"], naked["hanger_inches"]) == (4.0, 4.0)
assert wrapped["pipe_size_mm"] == naked["pipe_size_mm"] == 101.6
assert abs(wrapped["hanger_size_mm"] - 152.4) < 1e-9
assert abs(wrapped["needed_opening_mm"] - 151.6) < 1e-9
# Spacing, rod and positions still follow the pipe
for key in ("max_spacing_mm", "actual_spacing_mm", "rod_mm", "with_anchor"):
    assert wrapped[key] == naked[key], key
assert wrapped["rod_mm"] == 9.525
# The smallest height is the one of the hanger: 3800 - 3610 = 190 mm is enough
# for the 4 in. hanger (167) and too close for the 6 in. one (202)
assert insulated(axis=3610, insulation=0)["with_anchor"] > 0
close_up = insulated(axis=3610)
assert close_up["with_anchor"] == 0
assert close_up["reasons"] == {s.REASON_TOO_CLOSE: close_up["without_anchor"]}
assert insulated(settings=s.SupportSettings(maximum_height_mm=180))[
    "reason"] == s.REASON_LIMIT_TOO_LOW
# A skipped pipe keeps what was read, for the preview
refused = insulated(family=FIG65)
assert refused["status"] == s.SKIPPED and refused["supports"] == []
assert refused["reason"] == s.REASON_NO_HANGER.format(151.6)
assert (refused["insulation_mm"], refused["hanger_inches"]) == (25.0, None)
assert insulated(outside=None)["reason"] == s.REASON_NO_OUTSIDE_DIAMETER
assert insulated(outside=None, insulation=0)["status"] == s.OK
# The pipe size itself must still be in the nominal table
assert insulated(size=90)["reason"] == s.REASON_SIZE_NOT_LISTED
# DN100 covers the insulated 12 in. limit
assert insulated(insulation=111.15)["hanger_inches"] == 12.0
assert insulated(insulation=111.2)["status"] == s.SKIPPED
# Bare DN40 copper stays 1 1/2 in.
assert insulated(size=40, outside=38.1, insulation=0)["hanger_inches"] == 1.5

# The calculation keeps the material key it used
assert one()["material_key"] == s.ABS_PVC

# ---------------------------------------------------------------------------
# The update: what to keep, change, add, remove or list
# ---------------------------------------------------------------------------

SLAB = [3800]        # underside of the slab, changed by some cases


def slab_above(x, y, z):
    return (SLAB[0], HERE)


def a_pipe(length=9000, dia=50, y=0, z=2850, **changes):
    pipe = {"id": 1, "start": (0, y, z), "end": (length, y, z),
            "diameter_mm": dia, "material_name": u"PVC", "reason": u"",
            "outside_diameter_mm": 60.3, "insulation_mm": 0,
            "system_name": u"Sanitary 1", "system_type": u"Sanitary"}
    pipe.update(changes)
    return pipe


def put(pipe, settings=None, family=F260, material=s.ABS_PVC, empty="auto",
        revision=0, levels=LEVELS, slab=slab_above, texts=True):
    """The supports as placing would leave them on this pipe."""
    result = s.calculate_pipe(dict(pipe, material=material), family, levels,
                              200, settings, slab)
    assert result["status"] == s.OK, result["reason"]
    if empty == "auto":
        empty = [n for n, p in enumerate(result["supports"], 1)
                 if p["status"] != s.OK]
    supports = []
    for number, p in enumerate(result["supports"], 1):
        if p["status"] != s.OK:
            continue
        read = s.read_support_state(s.support_state_text(
            family, settings, 200, material, False, number, p["point"],
            p["anchor_mm"], result["start"], result["end"],
            result["pipe_inches"], result["hanger_inches"],
            result["insulation_mm"], result["outside_diameter_mm"],
            material_name=pipe["material_name"], empty_positions=empty,
            revision=revision,
            mark=u"Sanitary 1-%03d" % number if texts else None,
            comments=u"Sanitary" if texts else None))
        assert read["ok"], read["reason"]
        supports.append({
            "id": 100 + number, "pipe": u"a", "ok": True, "reason": u"",
            "data": read["data"], "locked": u"",
            "actual": {"family": family, "point": p["point"],
                       "angle": s.pipe_angle(result["start"], result["end"]),
                       "hanger_inches": result["hanger_inches"],
                       "rod_mm": result["rod_mm"], "top_mm": p["anchor_mm"],
                       "mark": u"Sanitary 1-%03d" % number if texts else u"",
                       "comments": u"Sanitary" if texts else u""}})
    return supports


def plan(supports, pipe, families=(F260,), incomplete=None, levels=LEVELS,
         slab=slab_above):
    plans = s.plan_update(supports, {u"a": pipe}, list(families), levels, slab,
                          incomplete)
    assert len(plans) == 1
    return plans[0]


def done(found, kind):
    return [a["position"] for a in found["actions"] if a["action"] == kind]


def differences(found):
    return sorted(set(d for a in found["actions"] for d in a["differences"]))


base = a_pipe()
eight = put(base)
everything = list(range(1, 9))
found = plan(eight, base)
assert found["status"] == s.UNCHANGED and done(found, s.KEEP) == everything
assert found["notes"] == [] and found["reason"] == u""

# Tolerances: 1 mm, 0.1 degree, and half a turn is no difference
for field, delta, changed in [
        ("point", 0.9, False), ("point", 1.1, True),
        ("top_mm", 0.9, False), ("top_mm", -1.1, True),
        ("angle", math.radians(0.09), False),
        ("angle", math.radians(0.11), True), ("angle", math.pi, False),
        ("angle", -math.pi, False), ("angle", 2 * math.pi, False),
        ("rod_mm", 0.005, False), ("rod_mm", 3.175, True),
        ("hanger_inches", 0.5, True)]:
    supports = put(base)
    value = supports[0]["actual"][field]
    if field == "point":
        value = (value[0], value[1] + delta, value[2])
    else:
        value += delta
    supports[0]["actual"][field] = value
    assert (done(plan(supports, base), s.CHANGE) == [1]) == changed, (
        field, delta)
supports = put(base)
supports[2]["actual"]["top_mm"] = None
assert done(plan(supports, base), s.CHANGE) == [3]

# Moved, turned, raised: all follow
found = plan(eight, a_pipe(y=500))
assert found["status"] == s.UPDATE and done(found, s.CHANGE) == everything
assert differences(found) == ["position"] and not any(
    a["by_hand"] for a in found["actions"])
turned = a_pipe(start=(0, 0, 2850), end=(0, 9000, 2850))
assert differences(plan(eight, turned)) == ["angle", "position"]
# The slab stays: only the position differs, the rod shortens by itself
assert differences(plan(eight, a_pipe(z=2950))) == ["position"]
SLAB[0] = 3700
found = plan(eight, base)
assert done(found, s.CHANGE) == everything
assert differences(found) == ["rod length"]
assert found["actions"][0]["target"]["anchor_mm"] == 3700
SLAB[0] = 3800

# Reversed ends are the same pipe: nothing to do, and no half turn
reverse = a_pipe(start=(9000, 0, 2850), end=(0, 0, 2850))
found = plan(eight, reverse)
assert found["status"] == s.UNCHANGED and done(found, s.KEEP) == everything
assert found["state"]["pipe_start"] == (0, 0, 2850)

# Size and insulation: hanger and rod follow
found = plan(eight, a_pipe(dia=100, outside_diameter_mm=101.6))
assert differences(found) == ["hanger", "rod diameter"]
assert found["actions"][0]["target"]["hanger_inches"] == 4.0
assert found["actions"][0]["target"]["rod_mm"] == 9.525
found = plan(eight, a_pipe(insulation_mm=25))
assert differences(found) == ["hanger"]
assert found["actions"][0]["target"]["hanger_inches"] == 4.0
assert found["state"]["insulation_mm"] == 25.0

# Longer: supports added. Shorter: the extra ones removed. Same elements else
found = plan(eight, a_pipe(length=12000))
assert done(found, s.ADD) == [9, 10, 11] and done(found, s.REMOVE) == []
assert [a["id"] for a in found["actions"] if a["position"] <= 8] == list(
    range(101, 109))
assert found["state"]["revision"] == 1
assert found["state"]["empty_positions"] == []
found = plan(eight, a_pipe(length=6000))
assert done(found, s.REMOVE) == [7, 8] and done(found, s.ADD) == []
assert s.update_counts([found])["removed"] == 2

# Moved by hand, pipe unchanged: said, and goes back
supports = put(base)
supports[4]["actual"]["point"] = (5100, 300, 2850)
found = plan(supports, base)
assert done(found, s.CHANGE) == [5] and found["actions"][4]["by_hand"]
assert found["notes"] == [s.NOTE_BY_HAND.format(u"5")]
assert s.update_counts([found])["by_hand"] == 1
assert plan(supports, reverse)["actions"][4]["by_hand"]
# The pipe moved: the support is not said to be moved by hand
assert not any(a["by_hand"] for a in plan(supports, a_pipe(y=500))["actions"])

# Removed by hand: not put back, on the same pipe or a moved one
supports = [x for x in put(base) if x["data"]["position"] != 3]
for pipe in (base, a_pipe(y=500), reverse):
    found = plan(supports, pipe)
    assert done(found, s.ADD) == [], pipe
    assert s.NOTE_REMOVED_BY_HAND.format(u"3") in found["notes"]
    assert 3 not in found["state"]["empty_positions"]
# A longer pipe gets the new positions only
found = plan(supports, a_pipe(length=12000))
assert done(found, s.ADD) == [9, 10, 11]
assert 3 not in found["state"]["empty_positions"]
# The same for a text written before the empty positions were kept
old = [x for x in put(base, empty=None) if x["data"]["position"] != 3]
found = plan(old, base)
assert done(found, s.ADD) == []
assert found["notes"] == [s.NOTE_EMPTY_UNKNOWN.format(u"3")]
assert done(plan(old, a_pipe(length=12000)), s.ADD) == [9, 10, 11]


# A position without an anchor when placed is filled when the slab allows it
def half_slab(x, y, z):
    return (SLAB[0] if x < 4000 or SLAB[0] == 3800 else 2800, HERE)


SLAB[0] = 3799
partial = put(base, slab=half_slab)
SLAB[0] = 3800
assert [x["data"]["position"] for x in partial] == [1, 2, 3, 4]
assert partial[0]["data"]["empty_positions"] == [5, 6, 7, 8]
for x in partial:            # the slab of the left half is at 3800 again
    x["actual"]["top_mm"] = 3800
found = plan(partial, base, slab=half_slab)
assert done(found, s.ADD) == [5, 6, 7, 8] and done(found, s.KEEP) == [1, 2, 3, 4]
assert found["state"]["empty_positions"] == []
# Still no anchor: they stay empty, nothing to do
SLAB[0] = 3799
for x in partial:
    x["actual"]["top_mm"] = 3799
found = plan(partial, base, slab=half_slab)
assert found["status"] == s.UNCHANGED and found["actions"] != []
assert found["state"]["empty_positions"] == [5, 6, 7, 8]
SLAB[0] = 3800

# The most recent state of a pipe says how many positions it had
mixed = put(base, revision=0)[:1] + put(a_pipe(length=6000), revision=1)[1:]
found = plan(mixed, a_pipe(length=9000))
assert done(found, s.ADD) == [7, 8], found["actions"]


# No anchor any more: those stay and are listed, the others are updated
def step_slab(x, y, z):
    return (2800 if x > 4000 else 3700, HERE)


found = plan(eight, base, slab=step_slab)
assert done(found, s.CHANGE) == [1, 2, 3, 4]
assert done(found, s.STAYS) == [5, 6, 7, 8] and done(found, s.REMOVE) == []
assert found["notes"] == [s.NOTE_STAYS.format(s.REASON_IN_SLAB, u"5, 6, 7, 8")]
assert found["state"]["empty_positions"] == []


# Listed: nothing at all for the pipe
def alone(found, reason):
    assert found["status"] == s.LISTED and found["actions"] == [], found
    assert found["reason"].startswith(reason), found["reason"]
    assert found["support_ids"] and found["notes"] == []


alone(plan(eight, None), s.LISTED_PIPE_GONE)
for reason in (s.REASON_NO_STATE, s.REASON_STATE_DAMAGED,
               s.REASON_STATE_VERSION):
    supports = put(base)
    supports[3].update({"ok": False, "data": None, "reason": reason})
    alone(plan(supports, a_pipe(y=500)), reason)
supports = put(base)
supports[3]["actual"] = None
alone(plan(supports, base), s.LISTED_UNREADABLE)
for other in [put(base, s.SupportSettings(end_distance_mm=301)),
              put(base, material=s.CPVC), put(base, family=COOPER)]:
    alone(plan(put(base)[:3] + other[3:], base, (F260, COOPER)),
          s.LISTED_SETTINGS_DIFFER)
supports = put(base)
alone(plan(supports + [dict(supports[2], id=999)], base), s.LISTED_DUPLICATE)
alone(plan(eight, base, families=(COOPER,)), s.LISTED_NO_FAMILY)
supports = put(base)
supports[0]["actual"]["family"] = COOPER
alone(plan(supports, base, (F260, COOPER)), s.LISTED_FAMILY_SWAPPED)
alone(plan(eight, a_pipe(material_name=u"Copper")), s.LISTED_MATERIAL)
alone(plan(eight, a_pipe(material_name=u"Mystery")), s.LISTED_MATERIAL)
# Renamed, same material: fine. A material the user chose, same name: fine
assert plan(eight, a_pipe(material_name=u"PVC Sch 80"))["status"] == s.UNCHANGED
mystery = a_pipe(material_name=u"Mystery")
assert plan(put(mystery, material=s.PEX), mystery)["status"] == s.UNCHANGED
copper = a_pipe(material_name=u"Copper")
assert plan(put(copper, material=s.COPPER_HARD), copper)[
    "status"] == s.UNCHANGED
alone(plan(eight, a_pipe(reason=u"Revit could not read this pipe")),
      u"Revit could not read this pipe")
alone(plan(eight, a_pipe(length=200)), s.REASON_TOO_SHORT)
alone(plan(eight, a_pipe(end=(9000, 0, 4850))), s.REASON_TOO_STEEP)
alone(plan(eight, a_pipe(insulation_mm=200)), u"No hanger of this family")
alone(plan(eight, a_pipe(dia=90)), s.REASON_SIZE_NOT_LISTED)
alone(plan(eight, a_pipe(start="broken")), s.LISTED_NOT_CALCULATED)

# Pinned, grouped or owned: the whole pipe is left alone, if it would change
supports = put(base)
supports[6]["locked"] = u"A support is pinned"
alone(plan(supports, a_pipe(y=500)), u"A support is pinned")
assert plan(supports, base)["status"] == s.UNCHANGED

# A slab not read: a pipe is left alone only if an anchor would change
missing = lambda: True
SLAB[0] = 3700
alone(plan(eight, base, incomplete=missing), s.LISTED_SLABS_INCOMPLETE)
SLAB[0] = 3800
alone(plan(eight, a_pipe(length=12000), incomplete=missing),
      s.LISTED_SLABS_INCOMPLETE)
assert plan(eight, a_pipe(y=500), incomplete=missing)["status"] == s.UPDATE

# Only the pipes asked for
assert s.plan_update(eight, {}, [F260], LEVELS) == []

# The optional keys of the stored text are checked when present
text = state_text(material_name=u"PVC \u00e9", empty_positions=[3, 2, 3],
                  revision=4)
data = s.read_support_state(text)["data"]
assert (data["material_name"], data["empty_positions"], data["revision"]) == (
    u"PVC \u00e9", [2, 3], 4)
data = s.read_support_state(state_text())["data"]
assert (data["material_name"], data["empty_positions"], data["revision"]) == (
    None, None, 0)
for old, new, name in [
        (u'"revision":4', u'"revision":-1', u"revision"),
        (u'"empty_positions":[2,3]', u'"empty_positions":[0]',
         u"empty_positions"),
        (u'"empty_positions":[2,3]', u'"empty_positions":"2"',
         u"empty_positions"),
        (u'"material_name":"PVC \\u00e9"', u'"material_name":7',
         u"material_name")]:
    assert old in text, old
    assert why(text.replace(old, new)) == s.REASON_STATE_VALUE + u": " + name

# ---------------------------------------------------------------------------
# Mark and Comments
# ---------------------------------------------------------------------------

marks = [u"Sanitary 1-004", u"SANITARY 1-010", u"Sanitary 10-050",
         u"Sanitary 1-7a", u"Sanitary 1 -099", u"", None, u" Sanitary 2-003 ",
         u"Vent-1-002", u"42"]
numbers = s.MarkNumbers(marks)
# After the highest of the exact prefix, without regard to capitals
assert [numbers.take(u"Sanitary 1") for n in range(3)] == [
    u"Sanitary 1-011", u"Sanitary 1-012", u"Sanitary 1-013"]
assert numbers.take(u"sanitary 1") == u"sanitary 1-014"
assert numbers.take(u"Sanitary 10") == u"Sanitary 10-051"
assert numbers.take(u"Sanitary 2") == u"Sanitary 2-004"
assert numbers.take(u"Vent-1") == u"Vent-1-003"
assert numbers.take(u"Vent") == u"Vent-001"
# Several names in one System Name are kept as they are
assert numbers.take(u"Sanitary 1,Sanitary 2") == u"Sanitary 1,Sanitary 2-001"
assert numbers.take(u"\u00c9gout 1") == u"\u00c9gout 1-001"
big = s.MarkNumbers([u"A-999"])
assert [big.take(u"A"), big.take(u"A")] == [u"A-1000", u"A-1001"]
assert s.mark_prefix(u"Sanitary 1-004") == u"Sanitary 1"
assert s.mark_prefix(u"Vent-1-1000") == u"Vent-1"
assert s.mark_prefix(u"free text") == u"free text"
assert s.mark_range([]) == u"" and s.mark_range([u"", u"A-001"]) == u"A-001"
assert s.mark_range([u"A-001", u"A-002", u"A-008"]) == u"A-001 to A-008"


def texts(present, stored, name=u"Sanitary 1", kind=u"Sanitary"):
    return s.text_changes({"mark": present[0], "comments": present[1]},
                          {"mark": stored[0], "comments": stored[1]},
                          name, kind)


NONE, OURS = (None, None), (u"Sanitary 1-001", u"Sanitary")
assert texts((u"", u""), NONE) == (["mark", "comments"], [], [])
assert texts(OURS, OURS) == ([], [], [])
assert texts((u"A", u"B"), NONE) == ([], ["mark", "comments"], [])
assert texts((u"A", u"Sanitary"), OURS) == ([], ["mark"], [])
# emptied by the user after the tool wrote it: a change by hand
assert texts((u"", u""), OURS) == ([], ["mark", "comments"], [])
assert texts(OURS, OURS, u"Vent 1", u"Vent") == (["mark", "comments"], [], [])
assert texts(OURS, OURS, u"Sanitary 2") == (["mark"], [], [])
assert texts(OURS, OURS, u"SANITARY 1") == ([], [], [])
assert texts((u"mine", u"Sanitary"), OURS, u"Vent 1", u"Vent") == (
    ["comments"], ["mark"], [])
# The pipe has no system any more: what is written stays
assert texts(OURS, OURS, u"", u"") == ([], [], [])
assert texts((u"", u""), NONE, u"", u"") == ([], [], [])
assert texts((None, u""), NONE) == (["comments"], [], ["mark"])


def texted(found):
    return [a["position"] for a in found["actions"] if a["texts"]]


def refreshed(found):
    return [a["position"] for a in found["actions"] if a["refresh"]]


# In the plan: a renamed system is a change, geometry is not
renamed = a_pipe(system_name=u"Vent 3", system_type=u"Vent")
found = plan(eight, renamed)
assert found["status"] == s.UPDATE and done(found, s.KEEP) == everything
assert texted(found) == everything and refreshed(found) == []
counts = s.update_counts([found])
assert (counts["texts"], counts["changed"], counts["unchanged"]) == (8, 0, 0)
# Supports placed before: empty fields are filled
found = plan(put(base, texts=False), base)
assert found["status"] == s.UPDATE and texted(found) == everything
# Typed by hand: kept and said, nothing to do
supports = put(base)
supports[2]["actual"]["mark"] = u"MINE"
found = plan(supports, renamed)
assert texted(found) == everything and found["actions"][2]["texts"] == [
    "comments"]
assert s.NOTE_TEXT_KEPT.format(u"Mark", u"3") in found["notes"]
assert plan(supports, base)["status"] == s.UNCHANGED
# No system: said, and nothing written
found = plan(put(base, texts=False), a_pipe(system_name=u"", system_type=u""))
assert found["status"] == s.UNCHANGED and s.NOTE_NO_SYSTEM in found["notes"]
# A locked support lists the pipe for a text change too
supports = put(base)
supports[0]["locked"] = u"A support is pinned"
alone(plan(supports, renamed), u"A support is pinned")
# No anchor: the support stays, its texts too
assert texted(plan(eight, renamed, slab=step_slab)) == [1, 2, 3, 4]

# ---------------------------------------------------------------------------
# Stored data brought up to date when the number of positions changes
# ---------------------------------------------------------------------------

# Exactly one interval shorter: 1 to 7 do not move, but 8 positions became 7
found = plan(eight, a_pipe(length=7800))
assert done(found, s.REMOVE) == [8] and done(found, s.KEEP) == list(range(1, 8))
assert refreshed(found) == list(range(1, 8))
assert found["state"]["positions"] == 7
assert s.update_counts([found])["changed"] == 0
# One interval longer
found = plan(eight, a_pipe(length=10200))
assert done(found, s.ADD) == [9] and refreshed(found) == everything
# Nothing differs: nothing to refresh, also for texts stored without the number
assert refreshed(plan(eight, base)) == []
# The stored number wins over the ends
data = s.read_support_state(state_text(positions=12))["data"]
assert s.position_count(data) == 12
assert s.stored_values(data)["positions"] == 12
assert s.support_state_text(**s.stored_values(data)) == state_text(positions=12)

# The new optional keys
data = s.read_support_state(state_text(
    mark=u"\u00c9gout 1-001", comments=u"\u00c9gout", positions=8))["data"]
assert (data["mark"], data["comments"], data["positions"]) == (
    u"\u00c9gout 1-001", u"\u00c9gout", 8)
data = s.read_support_state(state_text())["data"]
assert (data["mark"], data["comments"], data["positions"]) == (None, None, None)
text = state_text(mark=u"A-001", comments=u"A", positions=8)
for old, new, name in [(u'"mark":"A-001"', u'"mark":1', u"mark"),
                       (u'"comments":"A"', u'"comments":[]', u"comments"),
                       (u'"positions":8', u'"positions":0', u"positions")]:
    assert why(text.replace(old, new)) == s.REASON_STATE_VALUE + u": " + name
# The calculation carries the system, empty when there is none
assert one()["system_name"] == u"" and one()["system_type"] == u""

# The hanger lies across its pipe
wide = [(-10, -80), (10, -80), (10, 80), (-10, 80)]       # wide in Y
assert s.straddles(wide, (0, 0, 0), (9000, 0, 0), 150)
assert s.straddles(wide, (9000, 0, 0), (0, 0, 0), 150)
assert not s.straddles(wide, (0, 0, 0), (0, 9000, 0), 15)       # along it
assert not s.straddles(wide, (0, 0, 0), (9000, 0, 0), 170)      # too narrow
assert not s.straddles([], (0, 0, 0), (9000, 0, 0), 1)

print("OK: all support rules")
