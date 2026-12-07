"""Make every Excel export tolerant of messy text.

Bank / DPR files often carry invisible control characters (vertical tab, form feed, NUL…) in
names, addresses and remarks. openpyxl refuses those with IllegalCharacterError, so any export
that touched such a case failed. We patch openpyxl once at start-up to DROP those characters
instead of failing — every Excel download in the app (audit, DPR, MIS, case lists, archive,
payroll…) then works for all cases. Imported early from app.main."""
from openpyxl.cell import cell as _cell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

_patched = False


def install():
    global _patched
    if _patched:
        return

    def check_string(self, value):
        if value is None:
            return
        if not isinstance(value, str):
            value = str(value, self.encoding) if isinstance(value, bytes) else str(value)
        value = ILLEGAL_CHARACTERS_RE.sub("", str(value))[:32767]
        return value

    _cell.Cell.check_string = check_string
    _patched = True


def clean(text):
    """Strip characters Excel can't hold (for code paths that bypass openpyxl cells)."""
    return ILLEGAL_CHARACTERS_RE.sub("", text) if isinstance(text, str) else text
