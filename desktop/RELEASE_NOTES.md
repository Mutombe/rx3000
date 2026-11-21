# The paper reads itself

A prescription arrives on paper, in a patient's hand, and everything this
system knew about it was typed in by a dispenser: the patient, the prescriber,
three to six medicines, their quantities, their directions. That typing is the
slowest part of a dispensing and the place where a mistake reaches a patient.

There is already a phone paired to the counter. It can now be pointed at the
script instead.

**Photograph a script, and the counter fills itself.** The paired phone gains
a second camera mode beside the barcode scanner. Lay the script flat, press
Capture, check the picture, send it. The desktop leaves whatever page it was
on, goes to the dispensing console, and fills in the patient, the prescriber
and the lines — quantities and directions included.

**It is a proposal, never an answer.** Every line read off a photograph is
marked as read off a photograph until somebody touches it, and the mark goes
the moment a cell is edited. A medicine is matched to a row in *this*
pharmacy's catalogue or it is not matched at all: a name on its own is never
accepted, because 5mg and 10mg of the same tablet sit on the same shelf. A
medicine the catalogue could not place is named in words so it can be searched
for, rather than quietly leaving a script one line short.

**A patient is chosen only on a name *and* a date of birth.** Anything less
shows the candidates by name and waits. Two sisters on one medical aid share a
surname, a scheme and an address, and a name is not an identification.

**And it never takes a screen over.** An empty console fills itself. A console
with a patient or a line on it is *offered* the reading instead — put it on
this script, start a new one with it, or ignore it. Capture moves somebody
else's screen, and the person holding the phone cannot see what is on the
counter.

## The funder finally gets the prescription

A supporting document has always been a claim copy this system draws itself —
a faithful statement of what the pharmacy dispensed, and not the doctor's own
writing. Linking the real prescription was a separate job inside a one-hour
window, and at a counter nobody does a separate job. Sixteen documents at one
branch can no longer be filed at all.

A script photographed at the counter is on file before the claim is raised, so
it now goes to the funder *with* the claim, as soon as the claim is accepted or
short-paid. The claim copy still goes with it. Nothing is uploaded by hand and
nothing waits on anybody remembering.

## Smaller things in this build

- A photograph that cannot be read says why, in words, and shows whatever
  words it did manage to read, instead of leaving a console on skeletons.
- The waiting state is drawn only where values are about to land — the
  patient's field and the medicine, quantity and directions cells. Headings,
  column heads and the narrow columns a photograph does not decide are drawn
  at once.
- A capture the counter has been told about is written down before the frame
  goes out, so a dropped connection cannot send a dispenser to the console
  twice.
- The phone offers the shutter only where the pharmacy can actually read a
  photograph. Where it cannot, the camera is the scanner it always was.
- The phone still learns nothing. It sends a picture and is told it arrived —
  not the patient, not the medicines, not the words. Everything the reading
  produces is served to a signed-in dispenser at the counter and to nobody
  else.
