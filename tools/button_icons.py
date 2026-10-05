"""The mark that goes on an action, chosen by what the action IS.

WHY A TABLE AND NOT A DECISION PER BUTTON

Three quarters of the labelled buttons in this product carry no icon, and the
labels are deliberately bespoke: this house writes buttons that say what
happens, so "Record it", "Hand it over", "Write off" and "Count it" are four
different sentences and there are three hundred and fifty of them. Choosing an
icon for each, one at a time, is three hundred and fifty judgements made in a
hurry, which is how a product ends up with four different icons for "save".

The VERB is shared even when the sentence is not. So the verb picks the mark,
once, here, and the same action looks the same everywhere it appears. A
dispenser who learns that the paper plane means "this leaves the building"
learns it once.

WHAT IS DELIBERATELY NOT IN THE TABLE

Anything whose verb does not name a recognisable act: "Only", "The patient",
"Never mind". A mark that does not mean something precise is noise, and noise
is worse than nothing on a screen people scan rather than read. Those stay
bare and the guard carries them as a backlog rather than pretending they are
finished.
"""
from __future__ import annotations

#: verb -> phosphor icon. One mark per act, across the whole product.
#:
#: Phosphor is already the product's icon set; these are all names it exports.
ICONS: dict[str, str] = {
    # ---- making and unmaking ------------------------------------------
    "add": "Plus", "new": "Plus", "create": "Plus", "raise": "Plus",
    "capture": "Plus", "register": "Plus",
    "save": "Check", "record": "Check", "confirm": "Check", "apply": "Check",
    "accept": "Check", "approve": "Check", "agree": "Check", "mark": "Check",
    "done": "Check", "finish": "Check", "complete": "Check",
    "cancel": "X", "close": "X", "dismiss": "X", "discard": "X",
    "delete": "Trash", "remove": "Trash", "clear": "Trash",
    "void": "Prohibit", "stop": "Prohibit", "block": "Prohibit",
    "retire": "Archive", "archive": "Archive",
    "restore": "ArrowCounterClockwise", "undo": "ArrowCounterClockwise",
    "retry": "ArrowClockwise", "refresh": "ArrowClockwise",
    "reload": "ArrowClockwise", "try": "ArrowClockwise",

    # ---- moving things about ------------------------------------------
    "send": "PaperPlaneTilt", "submit": "PaperPlaneTilt",
    "email": "PaperPlaneTilt", "message": "ChatCircleText",
    "print": "Printer", "reprint": "Printer",
    "export": "DownloadSimple", "download": "DownloadSimple",
    "import": "UploadSimple", "upload": "UploadSimple", "attach": "Paperclip",
    "move": "ArrowsLeftRight", "transfer": "ArrowsLeftRight",
    "assign": "UserPlus", "allocate": "UserPlus",
    "copy": "Copy", "duplicate": "Copy",

    # ---- looking --------------------------------------------------------
    "open": "ArrowSquareOut", "view": "Eye", "see": "Eye", "show": "Eye",
    "preview": "Eye", "hide": "EyeSlash",
    "search": "MagnifyingGlass", "find": "MagnifyingGlass",
    "filter": "FunnelSimple",
    "back": "ArrowLeft", "next": "ArrowRight", "continue": "ArrowRight",

    # ---- the pharmacy's own verbs ---------------------------------------
    "dispense": "Pill", "repeat": "ArrowsClockwise",
    "claim": "FileText", "bill": "FileText", "invoice": "FileText",
    "pay": "CurrencyDollar", "settle": "CurrencyDollar",
    "refund": "ArrowUDownLeft", "charge": "CurrencyDollar",
    "count": "ListNumbers", "stocktake": "ListNumbers",
    "receive": "Package", "order": "ShoppingCart", "deliver": "Truck",
    "hand": "HandArrowDown", "collect": "HandArrowDown",
    "hold": "Pause", "pause": "Pause", "resume": "Play", "start": "Play",
    "sign": "SignIn", "write": "PencilSimple", "edit": "PencilSimple",
    "change": "PencilSimple", "correct": "PencilSimple", "rename": "PencilSimple",
    "adjust": "PencilSimple", "amend": "PencilSimple",
    "check": "ShieldCheck", "verify": "ShieldCheck",
    "lock": "Lock", "unlock": "LockOpen",
    "call": "Phone", "ring": "Phone",

    # ---- the long tail, read off what is actually written -----------------
    #
    # Added after the first pass, from the verbs the remaining buttons use
    # rather than from the verbs a table of actions usually has. These are the
    # words this pharmacy's screens are written in: "Take off the shelf",
    # "Work the shortfall", "Post the reversal", "Did not deliver".
    "take": "HandArrowDown", "give": "HandArrowDown",
    "keep": "Check", "grant": "Check", "allow": "Check",
    # Posting is committing a figure to the ledger, which is a book.
    "post": "BookOpen", "reconcile": "Scales", "balance": "Scales",
    "release": "LockOpen", "unhold": "LockOpen",
    "put": "Pause",
    # "Work out where they go", "Work the shortfall": a calculation, not a job.
    "work": "Calculator", "calculate": "Calculator",
    "reopen": "ArrowCounterClockwise", "reverse": "ArrowUDownLeft",
    "return": "ArrowUDownLeft",
    "credit": "CurrencyDollar", "bank": "CurrencyDollar",
    "remind": "Bell", "chase": "Bell", "notify": "Bell",
    "award": "SealCheck",
    # A refusal, and the three ways this product writes one.
    "leave": "X", "not": "X", "never": "X", "skip": "X",
    "did": "Prohibit", "fail": "Prohibit", "refuse": "Prohibit",
    # "The batches it created", "The stock it received": these do not act, they
    # go somewhere. An arrow says so without pretending to be a verb.
    "the": "ArrowRight", "go": "ArrowRight", "to": "ArrowRight",
}


def icon_for(label: str) -> str | None:
    """The mark for a button's words, or nothing if its verb is not an act.

    Reads the FIRST word, because that is the verb in every one of this
    product's button labels: "Record it", "Hand it over", "Write off".
    """
    words = label.strip().split()
    if not words:
        return None
    first = words[0].strip(",.:;!?").lower()
    return ICONS.get(first)
