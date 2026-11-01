"""A table is one table, pages one way, and never hides a value in silence.

WHAT WENT WRONG

Nine screens in this product build their lists with the governed `DataTable`.
A hundred and forty files write their own `<table>`. So "our tables" was never
one thing to improve: a register built by the component had a density control,
ticks, an export and a pager, and the register next to it, built by hand, had
none of them and looked and behaved differently — and the one the user is at
all day, the till's own history, was the hand-written kind.

Three faults came out of that, and this guard holds the fixes.

ONE — A CELL CUT A VALUE OFF AND OFFERED NO WAY TO SEE THE REST.

`main td` is `nowrap; overflow: hidden`, which is the right bargain: the
alternative is cells wrapping into five-line towers and a register nobody can
scan. But the ellipsis lives on the element that has the overflow, so it only
ever appeared on a cell whose text sat directly inside it. The moment a cell
held a `div` — and most do, because a row is an identifier with its metadata
underneath — the div did not clip, the `td` cut it off at the column edge, and
nothing said anything had been removed. Measured at 1366px across 51 tables on
56 screens: twenty-one screens were cutting something off, three of them
cutting a LINK in half, and nine cells in the whole product offered the value
on hover.

TWO — THERE WERE FOUR PAGERS.

`Pagination`, a second one written inside `DataTable`, a third in `Pager`, and
a fourth inline in `ProductDispensings` with buttons reading Newer and Older.
Four sets of markup, three page-size lists, two behaviours. One of those lists
offered "250 per page" against a server that clamps a page at 200, so it
silently gave 200 — a list reporting 200 of 3,480 while its own control says
250 is the precise lie `Pagination` was written to prevent.

THREE — THE TILL'S REGISTER WAS A `limit=50` THAT SAID NOTHING.

The pharmacy this was measured against had 4,292 settled sales. The screen
showed the newest fifty, with no count, no total, no way to reach the
fifty-first, and no way to narrow to a day or to how the money came in. On a
counter taking two hundred sales a day it covered the last two and a half
hours of trading and looked complete.

And the filter that was written first for it was wrong in a way that matters
more than its absence: it read the tender rows alone, and split tender is
recent, so "Cash" returned 67 sales out of 46,000. A filter that answers, and
answers with 1% of the matches, is worse than no filter.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# A scratch database, named before the app is imported. Nothing here writes,
# but importing the app opens whatever `DATABASE_URL` names, and a guard must
# never be the thing that touches a real one.
_SCRATCH = ROOT / "qa" / "__pycache__" / "tables-guard.db"
_SCRATCH.parent.mkdir(parents=True, exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

sys.path.insert(0, str(ROOT / "backend"))

from app.routers import pos_router                             # noqa: E402
from app.routers.pos_router import HOW_PAID                    # noqa: E402
from app.services.paging import MAX_PER_PAGE                   # noqa: E402

passed = failed = 0


def check(said: str, ok: bool, why: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if why:
            print(f"       {why}")
    return bool(ok)


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def code(rel: str) -> str:
    """The file with its comments removed.

    WHY THIS IS NOT PEDANTRY. Four checks in the first draft of this guard
    passed, and three of them were reading the explanatory comment written
    directly above the thing being checked — a note saying "this used to be
    `t.instrument?.trim()`" satisfied a check that `t.instrument?.trim()` was
    gone. A guard that matches the prose about the code instead of the code is
    worse than no guard: it is green for the wrong reason, and the louder the
    comment the more certainly it passes.

    Crude on purpose. It is not a parser and does not need to be: a `//` or a
    `/* */` inside a string literal would be removed too, and no assertion
    here depends on one.
    """
    text = re.sub(r"/\*.*?\*/", "", read(rel), flags=re.S)
    return re.sub(r"^\s*//.*$", "", text, flags=re.M)


FRONT = ROOT / "frontend" / "src"
styles = read("frontend/src/styles.css")
pos = read("frontend/src/pages/POS.tsx")
table = read("frontend/src/components/DataTable.tsx")
pagination = read("frontend/src/components/Pagination.tsx")
pager = read("frontend/src/components/Pager.tsx")
skeleton = read("frontend/src/components/Skeleton.tsx")
clipped = read("frontend/src/clippedTitles.ts")
staff = read("frontend/src/Staff.tsx")
api_ts = read("frontend/src/api.ts")
how_paid_ts = read("frontend/src/howPaid.ts")

print()
print("A CELL THAT CUT A VALUE OFF SAYS SO, AND HANDS IT OVER")
print()

check("what is inside a cell clips the way the cell does",
      re.search(r"main td > \*, main th > \*,\s*\n"
                r"main td > \* > \*, main th > \* > \* \{", styles) is not None,
      "the ellipsis belongs to the element that overflows, and in these "
      "tables that is usually a div inside the td rather than the td itself")

check("and two levels down, which is where the stock list keeps its text",
      "main td > * > *" in styles,
      "a product cell is `td > div > span`; one level covered the patients "
      "and suppliers lists and missed stock entirely")

check("a link in a cell shrinks to the cell instead of hanging over the next one",
      re.search(r"main td :where\(a, button\)[^{]*\{[^}]*display: inline-block",
                styles) is not None,
      "`max-width` and `overflow` are both ignored on `display: inline`, so a "
      "224px funder name sat in a 208px cell and the half you could press was "
      "the half inside it")

check("the measurement happens on hover, not on render",
      'addEventListener("pointerover"' in clipped
      and "scrollWidth" in clipped,
      "a title on all four hundred cells buries the one that needed it, and "
      "measuring them all on mount is four hundred reflows for a question "
      "nobody has asked")

check("an author's own title is never overwritten",
      'if (cell.getAttribute("title")) { cell.setAttribute(MARK, "told"); return; }'
      in clipped,
      "several cells carry a deliberate sentence explaining something the "
      "cell does not say, and reading the text back over it would lose that")

check("a cell that fits is not given a tooltip repeating itself",
      'cell.setAttribute(MARK, "fits")' in clipped,
      "measured, so the one clipped cell in a table is the one that speaks")

check("a resize forgets every measurement",
      "function forget()" in clipped
      and 'window.addEventListener("resize"' in clipped,
      "a column wide enough at 1600px is not wide enough at 900px, and the "
      "answer has to be asked again")

check("it is installed once, for the whole staff application",
      "watchClippedCells" in staff
      and "<ReadTheCellsThatDidNotFit />" in staff,
      "one delegated listener is what makes a hand-written table written "
      "tomorrow covered on the day it is written")

check("and not shipped to a patient opening a link from an SMS",
      "watchClippedCells" not in read("frontend/src/App.tsx"),
      "the portals mount above the staff shell precisely so they do not "
      "download the dispensary")

print()
print("THERE IS ONE PAGER, AND ONE LIST OF PAGE SIZES")
print()

check("`Pagination` is the only thing that draws page controls",
      'aria-label="First page"' in pagination
      and 'aria-label="First page"' not in table
      and 'aria-label="First page"' not in pager,
      "four of them existed, with three page-size lists between them")

check("the governed table renders it rather than its own",
      "import Pagination" in table and "<Pagination" in table
      and 'className="dt-pager"' not in table,
      "a register built on the component and one built by hand were paged by "
      "controls that neither looked nor behaved alike")

check("`Pager` is an adapter over it, so the claims screens get the same one",
      'import Pagination, { SIZES } from "./Pagination";' in pager
      and "<Pagination" in pager
      and 'className="dt-pager"' not in pager,
      "seven screens call `Pager` with the numbers they already hold; "
      "nothing at those call sites had to change")

check("nothing draws the fourth one any more",
      not any("dt-pager" in path.read_text(encoding="utf-8")
              for path in FRONT.rglob("*.tsx")
              if path.name != "DataTable.tsx"),
      "ProductDispensings had Newer and Older buttons, which is a kind of "
      "paging nothing else in the product does")

check("the page sizes are declared once",
      "export const SIZES" in pagination
      and "const PAGE_SIZES = [" not in table
      and "export const PAGE_SIZES = SIZES;" in pager,
      "25/50/100/200 here, 10/25/50/100 in the table and 25/50/100/250 in "
      "the pager: the same question with three answers")

sizes = re.search(r"export const SIZES = \[([^\]]*)\]", pagination)
check("and none of them is larger than the server will serve",
      sizes is not None
      and all(int(n.strip()) <= MAX_PER_PAGE for n in sizes.group(1).split(",")),
      f"the server clamps a page at {MAX_PER_PAGE}, so a bigger option is one "
      "that silently gives you something else")

check("the two ends of a list are one press away",
      'aria-label="Last page"' in pagination and "pageList" in pagination,
      "the oldest sale in a 172-page register was 171 presses away")

check("the run of pages is broken by a mark, not by a button",
      '"gap"' in pagination and 'className="pager-gap"' in pagination,
      "a gap is not a page, and making it clickable is a control nobody "
      "recognises")

check("the numbers and the caption are never both shown",
      ".pager-pos { display: none; }" in styles
      and re.search(r"@media \(max-width: 820px\) \{\s*\n\s*\.pager-pages \{ display: none; \}",
                    styles) is not None,
      "`1 2 … 13` and `Page 4 of 13` are the same fact twice")

check("a count of one does not read as a plural",
      "meta.total === 1 ? noun : many" in pagination,
      "the tables name their rows in the singular for the bulk bar, so the "
      "pager printed `4,292 sale`")

print()
print("THE TILL'S REGISTER IS A REGISTER")
print()

# Read off the router in DECLARATION order. `app.routes` cannot be used for
# this: `main.py` includes its sixty-one routers through a lazy wrapper, so the
# application's own route list holds wrappers rather than paths.
routes = [r.path for r in pos_router.router.routes if hasattr(r, "path")]
check("the paged history endpoint exists",
      "/api/pos/sales/history" in routes,
      "the screen was a `limit=50` with nothing saying it was a limit")

try:
    ordered = (routes.index("/api/pos/sales/history")
               < routes.index("/api/pos/sales/{sale_id}"))
except ValueError:
    ordered = False
check("and is declared BEFORE /sales/{sale_id}",
      ordered,
      "FastAPI matches in declaration order, so the other way round it tries "
      "to read 'history' as a sale id and answers 422 with a validation trace")

check("the screen asks for it, a page at a time",
      "/api/pos/sales/history?" in pos
      and "per_page" in pos
      and "limit=50" not in code("frontend/src/pages/POS.tsx"),
      "4,292 settled sales were being reported as fifty")

check("the count and the total come from the whole set, not the page",
      '"takings"' in read("backend/app/routers/pos_router.py")
      and "query.order_by(None).with_entities(" in read("backend/app/routers/pos_router.py"),
      "somebody narrowing to today and cash is asking what came in today, "
      "and summing the page gives a figure that changes when they turn over")

check("it is built on the governed table rather than by hand",
      "<DataTable<Sale>" in pos and 'className="pos-history"' in pos,
      "the density, the ticks, the export, the skeleton and the pager all "
      "come free, and behave the way the other nine registers behave")

check("narrowing it returns to the first page",
      re.search(r"setHistoryPage\(1\);\s*\n\s*\}, \[historySearch, historyWhen, "
                r"historyMethod, historyPer\]\);", pos) is not None,
      "filtering to today while reading page nine asks for page nine of two")

check("the search is debounced, because it now goes over the wire",
      "useDebounced(historyQ, 300)" in pos,
      "an eleven-character invoice number is eleven requests, and the last "
      "two of them race")

check("and the empty state names the filters that are on",
      "Nothing was taken ${" in pos and "paidBySays" in pos,
      "the commonest reason a register looks empty is a day chip nobody "
      "remembers pressing")

check("the day chips wear the class the segment control actually styles",
      'historyWhen === key ? "on" : ""' in pos
      and ".seg button.on" in styles,
      "`is-on` is styled on four other components and on nothing inside "
      "`.seg`, so the chip you had pressed looked exactly like the four you "
      "had not")

print()
print("AND THE DAYS ARE THE OPERATOR'S DAYS")
print()

check("the window is worked out on the browser's clock and sent as instants",
      "function historyRange(when: string)" in pos
      and "dayStart(new Date())" in pos
      and "toISOString()" in pos,
      "every timestamp this product stores is naive UTC and nothing records "
      "where the pharmacy stands; Harare is two hours ahead, so a server "
      "working out `today` drops the first two hours of trading")

check("the server believes the browser rather than guessing",
      "def _instant(text: str)" in read("backend/app/routers/pos_router.py")
      and "since" in pos and "until" in pos,
      "one clock writes the filter and the words in the Taken column, so "
      "they cannot disagree about which sales are today's")

check("an unreadable instant means unfiltered, not an error",
      re.search(r"except ValueError:\s*\n\s*return None",
                read("backend/app/routers/pos_router.py")) is not None,
      "a stale bookmark should show the till its sales, not a 422")

check("and the register opens on every day it has",
      'const [historyWhen, setHistoryWhen] = useState("");' in pos,
      "a register that opens on today is empty on a public holiday, on a new "
      "install, and on every evaluation copy whose data stops in the past — "
      "and an empty register cannot be told from a broken one")

print()
print("TAKEN SAYS WHEN, IN WORDS")
print()

check("`whenWords` exists beside the other formatters",
      "export function whenWords" in api_ts and "export function dayStart" in api_ts,
      "the column printed `1 Nov 2026, 09:46` on every row and made the "
      "reader do the subtraction")

for word in ("Today ${clock}", "Yesterday ${clock}", "Last week, "):
    check(f"it says {word.split(' ')[0].rstrip(',')!r}",
          word in api_ts)

check("a weekday inside the working week, because people say Tuesday",
      '{ weekday: "short" }' in api_ts,
      "nobody says `four days ago`")

check("a clock only where the time of day is the question",
      re.search(r"if \(days < 7\) return `\$\{safeFormat\(d, \{ weekday: \"short\" \}\)\} "
                r"\$\{clock\}`;", api_ts) is not None,
      "which shift, before or after the float was counted, whether this is "
      "the sale the customer is standing there about")

check("a date that has not happened yet is said plainly",
      'if (days === -1) return `Tomorrow ${clock}`;' in api_ts,
      "a post-dated sale, a clock two minutes out, a laptop whose battery "
      "died — none of them should render as `-1 days`")

check("and the whole timestamp is on the hover",
      "title={fmtDateTime(h.created_at)}" in pos,
      "a word is better to read and worse to quote down a telephone")

print()
print("AND THE SKELETON IS SHAPED LIKE THE ROW IT STANDS IN FOR")
print()

check("a column can say what its cells are shaped like",
      "export type CellShape" in skeleton and "shape?: CellShape;" in table,
      "every unsized column ghosted at a flat 70%, so a quantity ghosted as "
      "wide as a product name")

check("the governed table ghosts itself from its own columns",
      "shapes={columns.map(shapeOf)}" in table
      and 'widths={columns.map((c) => c.width ?? "70%")}' not in table,
      "a skeleton typed separately from the table it stands in for is a "
      "skeleton that drifts from it")

check("a figure ghosts at the end of its column, where the digits land",
      '"money": { w: "6ch", at: "right" }'.replace('"money"', "money")
      in skeleton or 'money:   { w: "6ch", at: "right" }' in skeleton,
      "ghosted on the left, it slid across its column when the figure "
      "arrived, which is the exact movement a skeleton is drawn to prevent")

check("a two-line cell ghosts as two lines",
      '"money-lines"' in skeleton and 'under: "9ch"' in skeleton,
      "ghosted as one, the whole table lifted when the rows landed")

check("and the awaiting-payment list says its shapes rather than its widths",
      'shapes={["code", "text", "when", "money-lines", "actions"]}' in pos,
      "its Due column holds a figure with the scheme's share and what has "
      "already been handed over underneath it")

print()
print("HOW THE MONEY CAME IN MEANS WHAT THE COLUMN SAYS")
print()

check("the filter reads both vocabularies",
      all("tenders" in spec and "stored" in spec for spec in HOW_PAID.values()),
      "the column answers from the tenders where a sale has them and from "
      "the stored word where it does not, so a filter reading one of those "
      "silently disagrees with the column beside it")

check("and every entry names at least one of them",
      all(spec["tenders"] or spec["stored"] for spec in HOW_PAID.values()),
      "an entry naming neither is an option that can never match")

check("a swipe counts as a card",
      "swipe" in HOW_PAID["card"]["stored"],
      "the word differs only because the till that wrote it called it what "
      "the merchant slip calls it")

check("and ecocash counts as mobile money",
      "ecocash" in HOW_PAID["mobile_money"]["stored"],
      "1,092 sales were invisible to a filter that only knew `mobile_money`")

check("the stored word is only believed where there are no tenders",
      "Sale.id.notin_(has_any)" in read("backend/app/routers/pos_router.py"),
      "the stored word on a split sale says `split` and on a scheme sale "
      "says `medical_aid`, neither of which is what the customer handed over")

check("split is not offered as a way of paying",
      "split" not in HOW_PAID,
      "it is the stored word for a sale two things paid for; the column "
      "never prints it, so a filter for it narrows by a word nobody can see")

check("and neither is `on account`, in a register of settled sales",
      '{ value: "account", label: "On account" },' not in pos
      and "NO \"ON ACCOUNT\" HERE" in pos,
      "every account sale is pending or credited, so the option could never "
      "match a row, and an option that always answers nothing reads as a "
      "fault in the filter")

print()
print("AND A PAYMENT IS NAMED, NOT CODED")
print()

check("a tender's words are decided in one place",
      "export function tenderWords" in how_paid_ts,
      "`t.instrument?.trim() || methodWords(t.method)` was written out three "
      "times, and all three were wrong the same way")

check("that place prefers the instrument's NAME",
      "t.instrument_name?.trim() || methodWords(t.method)" in how_paid_ts,
      "`instrument` holds a code — `cash_usd`, `ecocash` — and the label "
      "lives on the pharmacy's own instrument row")

check("and never falls back to the code",
      "t.instrument?.trim()" not in code("frontend/src/howPaid.ts"),
      "every sale settled with a recorded tender printed `cash_usd` in a "
      "column headed How")

for where in ("frontend/src/print.ts", "frontend/src/deviceAgent.ts"):
    check(f"the receipt in {Path(where).name} reads it from there too",
          "tenderWords(t)" in code(where)
          and "t.instrument?.trim()" not in code(where),
          "the receipt is the copy that leaves the building")

check("the server resolves the name rather than the client guessing it",
      "instrument_row" in read("backend/app/models.py")
      and "def instrument_name" in read("backend/app/models.py")
      and "instrument_name: str" in read("backend/app/schemas.py"),
      "the pharmacy names its own instruments, so a static map in TypeScript "
      "would be wrong for the first shop that adds a wallet")

check("and resolves it without a query per row",
      "selectinload(Sale.tenders).selectinload(SaleTender.instrument_row)"
      in read("backend/app/routers/pos_router.py"),
      "25 sales a page is 25 lazy loads, which is the N+1 the rest of that "
      "graph exists to avoid")

check("the teller's own cash-up reads the label it was always sent",
      "{i.label || METHOD_LABEL[i.method] || i.method}"
      in read("frontend/src/pages/Shifts.tsx"),
      "`instrument_totals` has sent the pharmacy's name for it all along and "
      "the screen printed the code instead, on the one panel a drawer is "
      "reconciled from")

print()
if __name__ == "__main__":
    _SCRATCH.unlink(missing_ok=True)
    print(f"  {passed} passed, {failed} failed\n")
    if failed:
        print("  A table that cuts a value off in silence, a list that reports "
              "fifty of four thousand, and a filter that answers with one "
              "percent of the matches all look like working software. That is "
              "what makes them worth a guard.")
        raise SystemExit(1)
    print("  every table clips out loud, pages the same way, and the till's "
          "register says how much there is, when it was taken, and how the "
          "money came in")
