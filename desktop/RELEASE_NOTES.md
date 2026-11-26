# Staff, names in capitals, and a quotation that looks like one

## Read this one first

**Names are now stored in capitals — everywhere, and from every direction.**

Product names, patient names, prescriber names, medical aid and funder names,
your companies and your suppliers. Type one in and the field shows capitals as
you type. Import a spreadsheet and it arrives in capitals too, which is the
part that matters: a rule that only lived in the forms would be undone by the
first file anybody loaded.

**What is deliberately left alone**, because getting these wrong is worse than
mixed case:

- **Email addresses.** The part before the @ is case-sensitive by the
  standard, and uppercasing one can stop mail arriving.
- **Codes and numbers** — NAPPI, barcodes, stock codes, AHFoZ and practice
  numbers, membership numbers. Those are somebody else's identifier and we
  echo them back exactly as given.
- **Strengths and pack sizes.** "500mg" is not "500MG". The m in mg, ml and
  mcg carries meaning, and a milli- that becomes a mega- is precisely the
  mistake this system exists to prevent. A product's *name* still goes into
  capitals whole, so you will see AMOXICILLIN 500MG CAPSULES — it is the
  separate strength field that is left as written.

Names already on file are **not** changed by installing this. That is a
separate run against your data, and it is deliberately not automatic.

---

## A Staff screen

Under **Administration → Staff**. Until now there was no way to add a member
of staff from inside the product at all — it needed somebody with a terminal.
Two things that fixes, and the second matters more:

- A pharmacist who starts on Monday can sign in on Monday.
- **Somebody who leaves can be switched off.** Their login used to stay live
  until somebody remembered to ask for it to be dealt with.

You never type their password. The system issues a strong one and shows it
once, for you to send on. It is shown in a panel you dismiss yourself rather
than a message that vanishes, because it genuinely cannot be looked up
afterwards — only replaced.

You can also **issue a new password** for somebody who has forgotten theirs.
Before this, the only way back in was a till PIN, so anybody who never set one
had no route at all and ended up with a second account — which is how two
logins come to belong to one pharmacist and the controlled register stops
being able to say which of them checked an item.

Changing somebody's name, their role, or which branch they work at is all on
the same screen. Each role now says what it is for and how many things it
permits, taken from the system itself rather than a list typed into the
screen.

---

## The quotation, properly laid out

Built against a real quotation one of you produced elsewhere and held up as
the standard. The old one was a title, a list and a total — correct, and
nothing a procurement office would respect.

- **Your letterhead and your logo** at the top, with the quotation number set
  large where it can be read off and quoted back on the telephone.
- **Sections with their own subtotals.** Put a heading in — "IV SOLUTIONS",
  "THEATRE CONSUMABLES" — and everything under it is totalled separately. A
  clinic budgeting per department can now answer "what are the IV fluids
  costing me", which is unanswerable from a flat list of forty lines.
- **Tax, where it applies.** Leave it empty and no tax line is printed at all.
  That is different from entering 0, which claims tax was considered and came
  to nothing.
- **What it is for**, in a few words, at the top. A procurement office files
  by subject, and a quotation with none is one of forty called Quotation.

The screen you build it on now shows the same sections and the same subtotals
in the same places, so what you are building looks like what you are sending.
The Word file and the PDF are checked against each other — before this, a
quotation with tax on it would have printed one total on the PDF and a
different one in Word.

---

## The top bar

Five different heights were in use along it, and not one had been chosen —
each control had simply ended up whatever its own contents came to. They are
all the same height now, and the chips share one corner. It is the kind of
thing you notice without being able to name it.

---

## Also

- **Care Xpress Southerton is now Care Xpress Lobengula**, which is what its
  code said and what your own system calls it.
- A subtotal label on a long quotation section no longer stacks three words
  deep in a narrow column.
- The issue date on a quotation is written out — "26 November 2026" — rather
  than printed as 2026-11-26 directly above a date that was written out.
