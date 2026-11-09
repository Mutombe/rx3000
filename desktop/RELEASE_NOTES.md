# What NH263 sent back, on the screen that asked them

## Their own words were parsed, and then dropped

Every call this pharmacy makes to NH263 comes back carrying their text:
`messages[].description` on a member lookup, `message` on a biometric verify,
one informational message per file on a document upload. Each of those was
read, used to pick a colour and a sentence, and thrown away.

`nexus_biometric` is the clearest case. It had built

    "their_message": said

on both the match and the refusal path since the call was first written, and
nothing on any screen had ever read the key. So the one screen that proves
NH263's section 4 VERIFY was called showed *"First Mutual matched this print,
97%"* — this product's sentence about their answer — while their vault's own
words sat in a dictionary nobody rendered.

A sentence of ours about their answer is the right thing to put in front of
somebody at a counter. It is the wrong thing to put in front of NH263: a
conformance test is answered with what their platform returned, and a
paraphrase of it proves nothing about the call that was made.

## Five screens now show their sentence, attributed

One component draws it, the same way everywhere: who sent it, their text
unedited, and the transaction reference it arrived under.

- the **member standing** mark and the funder's record panel;
- the **fingerprint** result after a verify;
- a **supporting document** accepted by their store;
- a **claim** reversal, which now records their confirmation as theirs rather
  than as a note of ours;
- the **claim capture** result, which already did this and keeps doing it.

It refuses to draw twice: nothing is shown when their text is empty, and
nothing is shown when their sentence and ours say the same thing, so no screen
repeats itself. Long answers are cut with the rest a keypress away, and the
text can be selected and copied, which is what a screenshot for a conformance
pack is usually followed by.

A check reads the source rather than the screen: any value this software names
`their_*` must either reach a screen or carry a written reason for staying on
the server. Four do carry one — a whole raw envelope is not a thing to print
at a counter. The check refuses to pass if that reason is missing, and it
proves itself by hiding a message from every screen and confirming it notices.

## A document this pharmacy refuses no longer sounds like NH263 refusing it

A supporting document in the wrong format is stopped here, against the formats
they publish, and never leaves the building. The screen said so in a way that
read as though the switch had rejected it. It now says plainly that this
pharmacy checked the file against their accepted formats and did not send it,
and that NH263 have not seen it.

## A switch that lets their negative member checks fail

Four of NH263's conformance checks are meant to be refused, and three of them
were quietly being passed — by this product, not by their platform. A
membership number is trimmed before it goes on the wire, a wrong dependant
code is retried under the two common ones, and a reply that names the wrong
beneficiary is matched against the policy's own roster and asked again under
the right code. Each of those is the correct thing to do at a counter, and
each of them answers a question NH263 wanted to see unanswered.

So the remediation can now be stood down for the length of a test run: the
code on the card is the only one asked, the number goes across exactly as it
was typed, spaces and all, and no roster matching is attempted. The funder's
refusal is then what reaches the screen, under their name, with their
reference. The member panel says in amber that this is what is happening, so
nobody reads one of those refusals as an ordinary day.

It cannot be switched on against a real funder: it requires both the setting
and a connection to NH263's rehearsal address, and refuses to engage without
the second.
