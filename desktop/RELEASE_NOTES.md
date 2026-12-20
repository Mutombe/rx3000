# 1.8.231

## Dispensary history filters by who dispensed it

The **Not collected** toggle has gone and a **Dispensed by** dropdown stands
in its place. A bag nobody came for already has its own screen — Will Call,
which is where somebody goes to chase one — so on this page that toggle was a
narrow nobody asked for.

Whose work a row is, on the other hand, is asked for constantly: a supervisor
checking a pharmacist's day, a query about who signed for a controlled
medicine, a locum's fortnight. The list offers the people who may dispense —
pharmacists, managers and admins — and the filter applies to the export as
well as the screen.

Nothing was needed on the server: `dispensed_by` has been a parameter on that
endpoint the whole time. Nothing on the screen had ever sent it.

## The coloured left edge is sharp and full height

Asked for: *"do you see how sharp cornered and full fledged and beautiful the
coloured left area of the notification items in the top nav … I want it to be
the same for the dispensary history left end colouring, both in the pages and
in the shortlist in the dispensary console."*

It is the same shape now — the notification bar's own rule, applied in both
places: **4px, square top and bottom, running the whole height of the row.**
Where several marked rows sit together they read as one continuous stripe,
which is what makes a run of shortfalls visible at a glance.

The one exception is the first and last row of the table, whose outer corner
follows the table's own curve. The table cannot clip its contents — doing so
silently cancels the pinned action column — so the bar is told about the
corner instead of being cut by it.
