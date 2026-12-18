# 1.8.229

## Dispensing again after "not dispensed" takes a new number

Marking a script **not dispensed** is the right undo, and it does the right
things: the dispensings are removed, the repeat it consumed is handed back,
any open hold is cleared, and the script is **cancelled** with a note saying
the patient did not go through with it.

The console went on holding that script. So dispensing again — same patient,
same lines, a fresh authorisation code — was dispensing against a cancelled
record.

It did not even fail cleanly. The attempt got all the way to putting the
authorised prices onto the lines before anything noticed, so the supervisor's
code had already been spent by the time the screen said:

> Nothing has been dispensed. A price approved at the counter could not be
> put on the script, and charging the shelf price instead is not this
> screen's to decide: … (This script is cancelled. Its prices are what it was
> dispensed at.)

Nothing about the second attempt was wrong. The script under it was.

**Now the console takes a new number**, the same way it already does for a
script that shares none of its medicines, and says which one it used. The
cancelled script keeps its record of having been cancelled — that record is
the whole reason "not dispensed" writes one, and reviving the script would
erase the only trace of the first attempt.

A script that is already *dispensed* is untouched by this: that is a repeat,
and a repeat keeps its number.
