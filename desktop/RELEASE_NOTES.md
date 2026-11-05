# Document uploads appear in the switch log

## They were never written down

Every other call to a funder leaves a row in the switch log — a claim, a member
lookup, a fingerprint check, an enrolment, a reversal. **A document upload left
none.** It posted to the funder and recorded nothing, so the one place a
pharmacy looks to answer "what did we send them and what did they say" had no
trace of the prescription that went up within the hour. The evidence existed
only on the upload queue, which reads as a queue.

**One row per attempt now**, whatever became of it: stored, not stored, refused
in the funder's own words with their code, or failed before it reached anybody.
Each row carries the claim number, the funder's transaction number, the file
name, its format, its type, its size and its SHA-256 — and their storage key
where they confirmed one.

The file itself is deliberately not kept on the row. The digest is what answers
"you say you sent the prescription, prove it", and a megabyte of PDF per upload
would fill the column to say the same thing.

## A file in the wrong format is an attempt too

The format is read from the file's own bytes, not from its name, so a PNG saved
as `prescription.pdf` is turned back here before any call is made — NH263 take
PDF and JPEG and nothing else. That refusal used to exist only on the upload
queue, so on the switch log the attempt had simply never happened.

It is a row now, marked **not sent** rather than refused, because nothing
reached a wire: there is no HTTP status and no answer from anybody. The
distinction is the point. A funder refusing a document and this software
refusing it on their behalf are different events, and a pharmacist is entitled
to see which one happened.

**Document filed** is a kind you can filter the log by, and uploads now show in
the funder calls listed on the dispensing they belong to, beside the claim.
