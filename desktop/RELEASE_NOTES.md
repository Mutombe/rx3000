# 1.8.235

## The IBT notes and receipts download as PDFs again

They always were PDFs. They arrived **unnamed**, which is not the same thing
and looks exactly like a broken file.

`Content-Disposition` — the header that carries a download's filename — is
not a "simple" response header, so a browser hides it from the application
unless the API explicitly exposes it. This API never did, and **every front
end here is cross-origin to it**. So the filename always came back empty and
the download fell through to its last resort: the button's own label with
the spaces hyphenated.

An inter-branch transfer note therefore saved as **`the-IBT-note`** — no
extension. Windows will not open that, and it reads as a corrupt or unknown
file rather than as a naming fault.

The API exposes the header now, so **every** download in the product gets the
proper name the server already chose — `IBT-20261217-0001-note.pdf`. The
exports that escaped this were the ones whose own screen happened to pass a
filename as well; the transfer screens now pass one too, so a proxy that
strips the header cannot bring it back.

## And the note itself reads properly

Three things on the page were confusing, and all three were real:

- **The first fact had a line under it and the five below it did not.** The
  notes block was using the shared table style, which rules under row 0
  because every other table in the product has a heading there. This one
  does not — it is a list of pairs, and none of them is a heading.
- **The signature strip was one continuous rule with five captions under
  it**, which reads as a single field somebody has annotated rather than as
  five places to sign. Five separate rules now, each over its own label.
- **`Cost`, `Retail` and `Nett` sat together unlabelled**, and the first two
  are per unit while the third is the line total. The only way to find that
  out was to divide. They read **Cost ea** and **Retail ea** now.
