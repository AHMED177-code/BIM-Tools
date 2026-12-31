# -*- coding: utf-8 -*-
"""Naming and sorting rules for MEP worksets.

This module never touches Revit: it only handles text and dictionaries,
so it can be tested without opening a model.
"""
import re
import unicodedata

# ---------------------------------------------------------------------------
# SETTINGS: edit these lists to match your own convention
# ---------------------------------------------------------------------------

# Workset prefix for each family of systems
PREFIXES = {
    "SUPPLY": "PL_AL_",     # potable cold, hot and recirculated water
    "DRAINAGE": "PL_DR_",   # sanitary, storm, vent
    "PLUMBING": "PL_",      # gas, compressed air...
    "HEATING": "CR_",       # heating and cooling
    "VENTILATION": "VE_",   # every duct system
}

# Forced names. Example: {u"M13 - Eau potable froide": u"PL_EAU_DOMESTIQUE_FROIDE"}
FORCED_NAMES = {}

# Keywords, in capitals and without accents. They stay mostly in French
# because they must match the system type names used in the Revit models.
FIRE_WORDS = ["INCENDIE", "GICLEUR", "SPRINKLER"]
GAS_WORDS = ["GAZ", "PROPANE", "AIR_COMPRIME", "DIOXYDE", "OXYGENE", "AZOTE"]
POTABLE_WORDS = ["POTABLE", "DOMESTIQUE", "DOMESTIC"]
DRAINAGE_WORDS = ["SANITAIRE", "SANITARY", "PLUVIAL", "STORM", "EVENT", "VENT",
                  "EAUX_USEES", "EGOUT"]
HEATING_WORDS = ["CHAUFF", "REFROID", "GLYCOL", "EAU_TOUR", "EAU_DE_TOUR",
                 "CONDENSEUR", "VAPEUR", "CONDENSAT", "HYDRONI"]

# An element placed in one of these worksets is never moved
PROTECTED_WORDS = ["OUVERTURE", "PERCEMENT", "TRAPPE", "SUPPORT", "MANCHON",
                   "DEGAGEMENT", "ROBINET_CONTROLE", "COPIE_PRO", "RESERVATION"]

# An element is only moved when it comes from one of these worksets
SOURCE_PREFIXES = ["PL_", "CR_"]                  # for piping elements
DUCT_SOURCE_PREFIXES = [PREFIXES["VENTILATION"]]  # for duct elements
DEFAULT_WORKSETS = ["SOUS_PROJET_1", "SOUS_PROJET1", "WORKSET1", "WORKSET_1"]


# ---------------------------------------------------------------------------
# NAMES
# ---------------------------------------------------------------------------

def normalize(text):
    """Capitals, no accents, words separated by a single '_'."""
    text = unicodedata.normalize("NFKD", text or u"")
    text = u"".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9]+", "_", text.upper()).strip("_")


def without_code(system_name):
    """Remove the leading code: 'M13 - Eau potable' becomes 'Eau potable'."""
    return re.sub(u"^\\s*[A-Za-z]{0,3}\\d{1,3}\\s*[-_\u2013\u2014]\\s*", "",
                  system_name or u"")


def contains(name, words):
    """True if a word in 'name' starts with one of the keywords."""
    return any(("_" + name).find("_" + word) >= 0 for word in words)


def is_ignored(system_name):
    """Temporary or generic systems: zz..., M00, Autre, Other."""
    name = normalize(system_name)
    return (name.startswith("ZZ") or name == "M00" or name.startswith("M00_")
            or normalize(without_code(system_name)) in ("", "AUTRE", "OTHER"))


def find_family(system_name, classification=""):
    """Key of PREFIXES, or None when the user has to decide."""
    name = normalize(without_code(system_name))
    heating = contains(name, HEATING_WORDS)
    drainage = contains(name, DRAINAGE_WORDS)
    cold_or_hot_water = contains(name, ["EAU_FROIDE", "EAU_CHAUDE"])

    # 1. The system name has priority
    if contains(name, FIRE_WORDS):
        return None
    if contains(name, GAS_WORDS):
        return "PLUMBING"
    if contains(name, POTABLE_WORDS):
        return "SUPPLY"
    if heating and drainage:
        return None                       # e.g. "Vapeur - Event": ambiguous
    if heating:
        return "HEATING"
    if cold_or_hot_water:
        return "SUPPLY"                   # before SANITAIRE: "eau chaude sanitaire"
    if drainage or contains(name, ["DRAIN"]):
        return "DRAINAGE"

    # 2. Otherwise, use the Revit system classification
    return {
        "DomesticColdWater": "SUPPLY",
        "DomesticHotWater": "SUPPLY",
        "Recirculation": "SUPPLY",
        "Sanitary": "DRAINAGE",
        "Vent": "DRAINAGE",
        "Storm": "DRAINAGE",
        "SupplyHydronic": "HEATING",
        "ReturnHydronic": "HEATING",
    }.get(classification)


def equivalence_key(workset_name):
    """Same key for PL_X, PL_AL_X and PL_DR_X, to avoid duplicates."""
    name = normalize(workset_name)
    if name.startswith("CR_"):
        return ("CR", name[3:])
    for prefix in ("PL_AL_", "PL_DR_", "PL_"):
        if name.startswith(prefix):
            body = name[len(prefix):]
            body = re.sub(r"^DRAINAGE_(?=.)", "", body)
            return ("PL", re.sub(r"RECIRC[A-Z]*", "RECIRC", body))
    return ("", name)


def propose(system_name, classification, existing, discipline="pipe"):
    """Return (workset name, note). An empty name means 'to be decided'.

    'discipline' is "pipe" or "duct".
    """
    for system, forced_name in FORCED_NAMES.items():
        if normalize(system) == normalize(system_name):
            return normalize(forced_name), u"Forced name"
    if is_ignored(system_name):
        return u"", u"Temporary or generic system"
    if discipline == "duct":
        # Every duct system is ventilation. The piping keywords are not used:
        # "VENT" would turn a system named "Ventilation" into drainage.
        body = normalize(without_code(system_name))
        body = re.sub(r"^VE_", "", body)          # never "VE_VE_..."
        name = PREFIXES["VENTILATION"] + body
    else:
        family = find_family(system_name, classification)
        if family is None:
            return u"", u"Discipline to be decided"

        body = normalize(without_code(system_name))
        body = re.sub(r"RECIRC[A-Z]*", "RECIRC", body)
        if family == "DRAINAGE":
            body = re.sub(r"^DRAINAGE_(?=.)", "", body)
        name = PREFIXES[family] + body

    # Same name already in the model: keep its exact spelling
    for workset in existing:
        if workset.upper() == name.upper():
            return workset, u""
    # Equivalent name already in the model (PL_X instead of PL_AL_X): reuse it
    matches = [w for w in existing if equivalence_key(w) == equivalence_key(name)]
    if len(matches) == 1:
        return matches[0], u"Existing workset reused"
    if len(matches) > 1:
        return u"", u"Several possible worksets: " + u", ".join(sorted(matches))
    return name, u""


def clean_target(text, existing):
    """Clean a typed name, without changing the spelling of an existing one."""
    text = (text or u"").strip()
    for workset in existing:
        if workset.upper() == text.upper():
            return workset
    name = normalize(text)
    for workset in existing:
        if workset.upper() == name:
            return workset
    return name


# ---------------------------------------------------------------------------
# SORTING
# ---------------------------------------------------------------------------

def label_systems(groups):
    """Give every system its own line, also when two of them share a name.

    'groups' is {(discipline, system name): {...}}, where the discipline is
    "pipe", "duct" or "" for the elements without a system. Returns
    {label: {..., "name": ..., "discipline": ...}}. The label is the system
    name, followed by (pipe) or (duct) only if both disciplines use it.
    """
    def shared(key):
        discipline, name = key
        other = {"pipe": "duct", "duct": "pipe"}.get(discipline)
        return (other, name) in groups

    systems = {}
    # Unshared names first, so that they are always shown exactly as they are
    for key in sorted(groups, key=lambda k: (shared(k), k)):
        discipline, name = key
        label = u"{} ({})".format(name, discipline) if shared(key) else name
        while label in systems:          # never let one line replace another
            label += u" *"
        systems[label] = dict(groups[key], name=name, discipline=discipline)
    return systems


def protection_reason(workset, is_accessory=False, is_duct=False):
    """Why an element must not leave its workset ('' = free to move)."""
    name = normalize(workset)
    if any(word in name for word in PROTECTED_WORDS):
        return u"Protected workset"
    if is_accessory and "EQUIPEMENT" in name:
        return u"Accessory linked to equipment"
    if name in DEFAULT_WORKSETS:
        return u""
    # Each discipline has its own source worksets: they are never mixed
    prefixes = DUCT_SOURCE_PREFIXES if is_duct else SOURCE_PREFIXES
    # normalize() drops the final '_', so a workset named just "PL_", "CR_" or
    # "VE_" arrives here as "PL", "CR" or "VE": accept that exact name too.
    # "PLAFOND", "CRITICAL" or "VERRE" do not match, because other names still
    # need the '_'.
    if any(name == p.rstrip("_") or name.startswith(p) for p in prefixes):
        return u""
    if is_duct:
        return u"Duct outside the VE_ worksets"
    return u"Pipe outside the PL_ / CR_ worksets"


def element_reason(element):
    """protection_reason() for one element read from the model."""
    return protection_reason(element["workset"], element["accessory"],
                             element.get("duct", False))


def classify(element, target):
    """'ok', 'protected', 'locked' or 'move' for one element."""
    if element["workset"].upper() == target.upper():
        return "ok"
    if element_reason(element):
        return "protected"
    if element["locked"]:
        return "locked"
    return "move"


def count(elements, target):
    """Number of elements for each result of classify()."""
    total = {"ok": 0, "protected": 0, "locked": 0, "move": 0}
    if target:
        for element in elements:
            total[classify(element, target)] += 1
    return total


def move_in_batches(items, try_batch):
    """Change as many items as possible when some of them are refused.

    'try_batch(list)' tries to change all the items of the list at once. It
    returns True if the change was kept, False if it was entirely cancelled.
    A cancelled list is split in two and each half is tried again, down to
    single items. Returns (accepted, refused), both in the original order.
    """
    items = list(items)
    if not items:
        return [], []                     # nothing to try
    if try_batch(list(items)):
        return items, []                  # the whole batch went through
    if len(items) == 1:
        return [], items                  # this item is one of the culprits

    # Split in two and try the first half, then the second one
    middle = len(items) // 2
    accepted, refused = move_in_batches(items[:middle], try_batch)
    more_accepted, more_refused = move_in_batches(items[middle:], try_batch)
    return accepted + more_accepted, refused + more_refused


def nothing_to_do_message(systems, choices):
    """Text shown when there is no workset to create and no element to move.

    'systems' is {system name: {"elements": [...]}} and 'choices' holds the
    ticked systems as {system name: workset name}.
    """
    # Case 1: no system was ticked (a ticked row also needs a workset name)
    if not choices:
        return (u"Nothing to do: no system is ticked.\n\n"
                u"Tick at least one system that has a workset name.")

    # Count the elements of the ticked systems that stay where they are, by reason
    reasons = {}
    for system, target in choices.items():
        for element in systems[system]["elements"]:
            result = classify(element, target)
            if result == "protected":
                reason = element_reason(element)
            elif result == "locked":
                reason = u"In a group, nested or read-only"
            else:
                continue          # already in the right workset
            reasons[reason] = reasons.get(reason, 0) + 1

    # Case 2: nothing was left behind, so everything really is sorted
    if not reasons:
        return u"Nothing to do: everything ticked is already sorted."

    # Case 3: give the total, then each reason, the most frequent first
    lines = [u"Nothing to move: {} element(s) were left in place.".format(
        sum(reasons.values())), u""]
    for reason, number in sorted(reasons.items(), key=lambda r: (-r[1], r[0])):
        lines.append(u"- {}: {}".format(reason, number))
    return u"\n".join(lines)
