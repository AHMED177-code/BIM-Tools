# -*- coding: utf-8 -*-
"""Small pieces shared by the windows and reports of the support buttons."""
from pyrevit import forms, script

MAX_LINKS = 50                 # most links listed for one reason


def check_document(doc, title):
    """Stop the tool with a clear message if there is no project model."""
    message = None
    if doc is None:
        message = u"Please open a Revit project model first."
    elif doc.IsFamilyDocument:
        message = (u"This is a family. Please open a Revit project model, "
                   u"then run the tool again.")
    if message:
        forms.alert(message, title=title, exitscript=True)


def system_text(name, kind, fallback=u""):
    """"System Name (System Type)" for the previews."""
    if not name:
        return fallback
    return u"{} ({})".format(name, kind) if kind else name


def safe(text):
    """A name that cannot break a table or be read as a web tag."""
    return u"{}".format(text).replace(u"|", u"/").replace(u"<", u"&lt;")


def link_list(element_ids):
    """Clickable links to the elements, limited to stay readable."""
    output = script.get_output()
    text = u" ".join(output.linkify(i) for i in element_ids[:MAX_LINKS])
    if len(element_ids) > MAX_LINKS:
        text += u" ... {} more not listed".format(len(element_ids) - MAX_LINKS)
    return text


def show_problems(output, title, problems):
    """(element id, reason) pairs, grouped by reason, with links."""
    if not problems:
        return
    output.print_md(u"## {}: {}".format(title, len(problems)))
    reasons = {}
    for element_id, reason in problems:
        reasons.setdefault(reason, []).append(element_id)
    for reason, ids in sorted(reasons.items()):
        output.print_md(u"**{}:** {}".format(safe(reason), len(ids)))
        output.print_html(link_list(ids))
