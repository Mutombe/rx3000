# The claim form reaches the pad from the dispensary too

## The gap

Four screens could print the claim form onto the bought stationery — the
dispensing register, a dispensing's page, the script list and a script's page.
**The dispensary could not.**

Its own button asked the server for `?paper=form`, which overrode
`claimform.paper` on the way out, so a pharmacy that had said it feeds a
pre-printed pad through its impact printer still got a PDF back. That PDF was
then handed to the Windows driver — the single path the character-stream route
exists to avoid. A driver may scale, and a form printed at 97% has every figure
in the wrong box while looking entirely normal.

Two screens, two copies of one decision, and they disagreed.

## Now there is one of it

`claimFormPrint.sendClaimForm` chooses between a page and a raw character
stream from what the server actually returned, and both screens ask it. The
server decides, from `claimform.paper`, and nothing on the client reads that
setting a second time. "Plain paper, this once" stays an explicit override.

## And the pad can finally be lined up

The ESC/P calibration pattern existed and had no route, so a pharmacy set up
for its impact printer could only print the **PDF** calibration sheet —
measured in millimetres, against a machine whose offsets are whole characters
and whole lines. Calibrating in the wrong unit is how a form ends up half a
column out for ever.

`claim-form/calibration` now follows the same setting the form does, so a
pharmacy cannot calibrate on one grid and print on the other.

## To print onto your own forms

1. **Settings → `claimform.paper` → `matrix`.**
2. **This till → Printers →** route a printer for claims.
3. Print the calibration pattern, hold it against a blank form, and set
   `claimform.escp_columns` and `claimform.escp_lines` — in whole characters
   and whole lines, which is the only unit the machine has.

Until step 1, the form prints whole on plain A4. That is still the default, and
it is the right default for a pharmacy that has not bought the stationery.
