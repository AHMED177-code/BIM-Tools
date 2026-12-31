# -*- coding: utf-8 -*-
"""Tests for the naming and sorting rules, without Revit."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "KYN.extension", "lib"))
import kyn_rules as r

NAMES = [
    (u"M13 - Eau potable froide", "", u"PL_AL_EAU_POTABLE_FROIDE"),
    (u"M13 - Eau potable chaude", "", u"PL_AL_EAU_POTABLE_CHAUDE"),
    (u"13 - Eau potable chaude", "", u"PL_AL_EAU_POTABLE_CHAUDE"),
    (u"Eau potable chaude - Recirculation", "", u"PL_AL_EAU_POTABLE_CHAUDE_RECIRC"),
    (u"Eau chaude sanitaire", "", u"PL_AL_EAU_CHAUDE_SANITAIRE"),
    (u"Drainage sanitaire", "", u"PL_DR_SANITAIRE"),
    (u"Pluvial", "", u"PL_DR_PLUVIAL"),
    (u"Évent", "", u"PL_DR_EVENT"),
    (u"M21 - Chauffage - Retour", "", u"CR_CHAUFFAGE_RETOUR"),
    (u"Chauffage - Alimentation", "", u"CR_CHAUFFAGE_ALIMENTATION"),
    (u"Eau chaude de chauffage", "", u"CR_EAU_CHAUDE_DE_CHAUFFAGE"),
    (u"Eau refroidie", "", u"CR_EAU_REFROIDIE"),
    (u"Gaz", "", u"PL_GAZ"),
    (u"M23 - Dioxyde de carbone CO₂", "", u"PL_DIOXYDE_DE_CARBONE_CO2"),
    (u"Domestic Cold Water", "DomesticColdWater", u"PL_AL_DOMESTIC_COLD_WATER"),
    (u"Hydronic Return", "ReturnHydronic", u"CR_HYDRONIC_RETURN"),
    (u"Réseau X", "SupplyHydronic", u"CR_RESEAU_X"),
    (u"Vapeur - Évent", "", u""),
    (u"Protection incendie", "FireProtectWet", u""),
    (u"zzM00 - Temporaire", "", u""),
    (u"M00 - Temporaire", "", u""),
    (u"Autre", "OtherPipe", u""),
    (u"Diesel", "OtherPipe", u""),
]
for name, classification, expected in NAMES:
    result = r.propose(name, classification, set())[0]
    assert result == expected, repr((name, result, expected))

# An equivalent workset is reused, without duplicates
hot_water = u"M13 - Eau potable chaude"
assert r.propose(hot_water, "", {u"PL_EAU_POTABLE_CHAUDE"})[0] == u"PL_EAU_POTABLE_CHAUDE"
assert r.propose(u"Sanitaire", "", {u"PL_DRAINAGE_SANITAIRE"})[0] == u"PL_DRAINAGE_SANITAIRE"
assert r.propose(hot_water, "", {u"CR_EAU_POTABLE_CHAUDE"})[0] == u"PL_AL_EAU_POTABLE_CHAUDE"
assert r.propose(hot_water, "", {u"PL_EAU_POTABLE_CHAUDE", u"PL_DR_EAU_POTABLE_CHAUDE"})[0] == u""
assert r.clean_target(u" pl_gaz ", {u"PL_Gaz"}) == u"PL_Gaz"
assert r.clean_target(u"PL réseau été", set()) == u"PL_RESEAU_ETE"


def element(workset, accessory=False, locked=False):
    return {"workset": workset, "accessory": accessory, "locked": locked}


TARGET = u"PL_GAZ"
for info, expected in [
        (element(u"PL_GAZ"), "ok"),
        (element(u"Sous-projet 1"), "move"),
        (element(u"Workset1"), "move"),
        (element(u"PL_EQUIPEMENT"), "move"),
        (element(u"PL_EQUIPEMENT", accessory=True), "protected"),
        (element(u"CR_SUPPORTS"), "protected"),
        (element(u"ZZ_ROBINET_C.K_COPIE_PRO"), "protected"),
        (element(u"ZT_TEMP"), "protected"),
        (element(u"CR_EAU", locked=True), "locked")]:
    assert r.classify(info, TARGET) == expected, repr((info, expected))

# A workset named just PL_ or CR_ (with or without '_') is a source workset
for workset in (u"PL_", u"PL", u"CR_", u"CR"):
    assert r.protection_reason(workset) == u"", repr(workset)
    assert r.classify(element(workset), TARGET) == "move", repr(workset)
# Look-alike names, ventilation (for a pipe) and protected worksets are still left in place
for workset in (u"PLAFOND", u"CRITICAL", u"VE_", u"VE", u"PL_SUPPORTS", u"CR_OUVERTURE"):
    assert r.classify(element(workset), TARGET) == "protected", repr(workset)
assert r.protection_reason(u"PL_SUPPORTS") == u"Protected workset"

# Message shown when there is nothing to create and nothing to move
SORTED = u"Nothing to do: everything ticked is already sorted."
systems = {
    u"Gaz": {"elements": [element(TARGET), element(TARGET, locked=True)]},
    u"Other": {"elements": [element(u"VE_"), element(u"VE_"),
                            element(u"CR_SUPPORTS"),
                            element(u"PL_EQUIPEMENT", accessory=True),
                            element(u"PL_", locked=True),
                            element(TARGET)]},
}
assert r.nothing_to_do_message(systems, {}).startswith(
    u"Nothing to do: no system is ticked.")
# Only ticked systems are counted
assert r.nothing_to_do_message(systems, {u"Gaz": TARGET}) == SORTED
message = r.nothing_to_do_message(systems, {u"Gaz": TARGET, u"Other": TARGET})
assert message == u"\n".join([
    u"Nothing to move: 5 element(s) were left in place.",
    u"",
    u"- Pipe outside the PL_ / CR_ worksets: 2",
    u"- Accessory linked to equipment: 1",
    u"- In a group, nested or read-only: 1",
    u"- Protected workset: 1"]), repr(message)


# Batches: a refused batch is split in two until the culprits are isolated
def run_batches(items, bad):
    """Fake Revit: a batch holding any 'bad' item is cancelled as a whole."""
    tried, kept = [], []

    def try_batch(batch):
        tried.append(list(batch))
        if any(item in bad for item in batch):
            return False
        kept.extend(batch)
        return True

    accepted, refused = r.move_in_batches(items, try_batch)
    assert kept == accepted, repr((kept, accepted))     # each item kept once
    return accepted, refused, tried


# An empty list is ignored: nothing is tried
assert run_batches([], set()) == ([], [], [])
# No refusal: a single attempt
assert run_batches([1, 2, 3], set()) == ([1, 2, 3], [], [[1, 2, 3]])
# Some refusals: the culprits are isolated and the order is kept
items = list(range(20, 0, -1))
accepted, refused, tried = run_batches(items, {17, 4, 3})
assert refused == [17, 4, 3], repr(refused)
assert accepted == [i for i in items if i not in (17, 4, 3)], repr(accepted)
assert all(tried), "an empty batch was tried"
# Everything refused, down to single items
assert run_batches([1, 2, 3], {1, 2, 3})[:2] == ([], [1, 2, 3])
assert run_batches([7], {7}) == ([], [7], [[7]])
# An unexpected error is not mistaken for a refusal
def broken(batch):
    raise ValueError("boom")


try:
    r.move_in_batches([1, 2], broken)
except ValueError:
    pass
else:
    raise AssertionError("the error was swallowed")


# Ventilation: VE_ + system name without its code, and no piping keywords
DUCT_NAMES = [
    (u"Supply Air", "SupplyAir", u"VE_SUPPLY_AIR"),
    (u"Return Air", "ReturnAir", u"VE_RETURN_AIR"),
    (u"Exhaust Air", "ExhaustAir", u"VE_EXHAUST_AIR"),
    (u"M31 - Air souffl\u00e9", "SupplyAir", u"VE_AIR_SOUFFLE"),
    (u"Ventilation", "ExhaustAir", u"VE_VENTILATION"),
    (u"Event cuisine", "ExhaustAir", u"VE_EVENT_CUISINE"),
    (u"Chauffage a air", "SupplyAir", u"VE_CHAUFFAGE_A_AIR"),
    (u"Desenfumage incendie", "ExhaustAir", u"VE_DESENFUMAGE_INCENDIE"),
    (u"Air recirculation", "ReturnAir", u"VE_AIR_RECIRCULATION"),
    (u"VE_Supply Air", "SupplyAir", u"VE_SUPPLY_AIR"),
    (u"M31 - VE - Extraction", "ExhaustAir", u"VE_EXTRACTION"),
    (u"Vestiaire", "ExhaustAir", u"VE_VESTIAIRE"),
    (u"zz Temporaire", "SupplyAir", u""),
    (u"M00 - Temporaire", "SupplyAir", u""),
    (u"Other", "OtherAir", u""),
]
for name, classification, expected in DUCT_NAMES:
    result = r.propose(name, classification, set(), "duct")[0]
    assert result == expected, repr((name, result, expected))
# The same name is still read as piping when it is a piping system
assert r.propose(u"Ventilation", "", set())[0] == u"PL_DR_VENTILATION"
assert r.propose(u"Ventilation", "", set(), "pipe")[0] == u"PL_DR_VENTILATION"
# An existing workset with the same name is reused, a piping one is not
assert r.propose(u"Supply Air", "", {u"Ve_Supply_Air"}, "duct")[0] == u"Ve_Supply_Air"
assert r.propose(u"Supply Air", "", {u"PL_SUPPLY_AIR"}, "duct")[0] == u"VE_SUPPLY_AIR"
# Forced names apply to ducts too
r.FORCED_NAMES[u"Supply Air"] = u"VE_SOUFFLAGE"
assert r.propose(u"Supply Air", "", set(), "duct") == (u"VE_SOUFFLAGE", u"Forced name")
r.FORCED_NAMES.clear()


def duct(workset, accessory=False, locked=False):
    return dict(element(workset, accessory, locked), duct=True)


AIR = u"VE_SUPPLY_AIR"
for info, expected in [
        (duct(AIR), "ok"),
        (duct(u"VE_"), "move"),
        (duct(u"VE"), "move"),
        (duct(u"VE_RETURN_AIR"), "move"),
        (duct(u"Sous-projet 1"), "move"),
        (duct(u"Workset1"), "move"),
        (duct(u"PL_"), "protected"),
        (duct(u"PL_GAZ"), "protected"),
        (duct(u"CR_EAU"), "protected"),
        (duct(u"VERRE"), "protected"),
        (duct(u"VESTIAIRE"), "protected"),
        (duct(u"VE_SUPPORTS"), "protected"),
        (duct(u"VE_EQUIPEMENT"), "move"),
        (duct(u"VE_EQUIPEMENT", accessory=True), "protected"),
        (duct(u"VE_", locked=True), "locked")]:
    assert r.classify(info, AIR) == expected, repr((info, expected))
# Pipes are never taken out of the ventilation worksets
for workset in (u"VE_", AIR):
    assert r.classify(element(workset), TARGET) == "protected", repr(workset)

# Each discipline gets its own, correct reason
message = r.nothing_to_do_message(
    {u"A": {"elements": [duct(u"PL_GAZ"), duct(u"CR_EAU"), element(u"VE_")]}},
    {u"A": AIR})
assert message == u"\n".join([
    u"Nothing to move: 3 element(s) were left in place.",
    u"",
    u"- Duct outside the VE_ worksets: 2",
    u"- Pipe outside the PL_ / CR_ worksets: 1"]), repr(message)


# One line per system: (pipe) / (duct) is added only when a name is shared
def labels(*keys):
    groups = dict((key, {"elements": [key]}) for key in keys)
    result = r.label_systems(groups)
    for label, group in result.items():   # each line keeps its own elements
        assert group["elements"] == [(group["discipline"], group["name"])]
    assert len(result) == len(groups), "a system was lost"
    return sorted(result)


assert labels() == []
assert labels(("pipe", u"Gaz"), ("duct", u"Supply Air"), ("", u"(no system)")) == [
    u"(no system)", u"Gaz", u"Supply Air"]
assert labels(("pipe", u"Air"), ("duct", u"Air")) == [u"Air (duct)", u"Air (pipe)"]
# A system really named "Air (duct)" does not hide the duct system "Air"
assert labels(("pipe", u"Air"), ("duct", u"Air"), ("pipe", u"Air (duct)")) == [
    u"Air (duct)", u"Air (duct) *", u"Air (pipe)"]

print("OK: {} piping names, {} duct names, all sorting rules and the batches"
      .format(len(NAMES), len(DUCT_NAMES)))
