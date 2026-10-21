**The fingerprint reader is read properly now**

A till with SecuGen's driver installed, their service running and the reader
plugged in was told by RX5000 that there was no reader — while SecuGen's own
test page scanned a finger on the same machine. Both faults were ours.

RX5000 asked for the reader on the port SecuGen's manual documents, and the
version of their service they ship today listens on a different one, so
nothing was there to answer. And it asked without the one thing their licence
check insists on, which their service refuses the whole request over, before
the sensor is ever touched.

Nothing has to be set up for this. A till reads the port out of what SecuGen's
own installer left on the machine, and tries the published ones after that. A
reader that works in SecuGen's test page now works in the dispensary.

**And when something really is missing, it says which**

"No fingerprint reader is plugged into this till" is now a different sentence
from "SecuGen's service is not running on this machine" — and that service is
not a Windows service: it starts when somebody signs in, so signing out and in
again is usually what brings it back. A licence that has expired or was pasted
wrong says so in those words. Every one of these appears both in This Till and
in the fingerprint window at the counter.

**This Till will take a test print**

Settings, then This Till, then Test the reader. It says what the reader is,
what quality the print came out at, and that the print was sent nowhere and
kept nowhere. That is the whole chain checked without starting a claim for a
real member, and it is worth doing once on every counter machine.

**A till with no reader keeps its printers**

Asking SecuGen's service about a reader that is not plugged in takes it over
two seconds to answer. RX5000 waited barely one for the whole of a till's
hardware — printers, cash drawer, card terminal and reader — so a till with the
reader unplugged reported that none of it was there. Receipt and label printers
on such a till went quiet for a reason that had nothing to do with them.
