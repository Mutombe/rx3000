# The last row of the table, and a faster way to alter a script

## The totals row is a row of the table now

It was nine figures in a flex strip — gross, what the scheme pays, what the
patient pays, the levy, the above-rate charge, VAT, cost, and a margin with a
percentage after it — each cell as wide as its own text, pushed to the right,
lining up with nothing. Under a ten-column table.

**Three remain: Gross, Cost, Margin.** Margin is the amount; the percentage is
gone from here and stays on each line's own tag, where a proportion is about
one medicine and means something.

They sit on the table's own columns, from the same ten measurements every other
row reads:

| | |
|---|---|
| **Gross** | from the Medicine column to the Margin column's left border |
| **Cost** | exactly the Margin column |
| **Margin** | exactly the Action column |

The label goes above the figure, which is what lets a cell be as wide as its
column instead of as wide as its contents.

**The wide cell grows and shrinks with the table**, because it holds the two
columns that give room up; Cost and Margin hold their width exactly as the
headings above them do. Measured in a browser at two widths: every border lands
within 0px of the column above it, and Gross goes 818px → 1238px as the table
widens while the other two do not move.

This also meant moving the row *inside* the table. As a sibling it could not see
the column measurements at all, which is why it never lined up.

## Alter a script: find it, and it lands on the console

The dialog could change one line of one script: pick the line, type a quantity,
type a dosage, type a reason, enter a code. The console already does all of that
on every line at once, with the shelf figures, the interactions, the diagnosis
and the prices beside it — because that is the screen the work is done on.

So **the dialog's job is now to find the script**, and picking one puts it
straight onto the console.

Nothing is created: the same script, its own number, its own line ids. That last
part is the point — **no new Rx number, and nothing to say about lines not
belonging to a script.** It loads by the same path the worklist already uses.

### What this leaves out, said plainly

Changing a quantity or a dosage on the console does **not** yet write back to a
captured script. That is a recorded alteration — it wants a reason and a code,
and refuses to touch what has already been dispensed — and the console does not
send one yet. So the console is now the fast way to **find, re-check and
dispense** a script, and a correction that must be recorded against the script
itself still needs the alteration path.
