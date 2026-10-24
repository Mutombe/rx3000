"""The backlog of uncoded medicines, decided from one list.

A code is only worth anything on a medicine that leaves the shelf, and it is
worth most on one a funder has already answered. So the queue is ordered by
that and not by the catalogue, and the decision writes the product's own code
because the national book's answer is one number for every funder.

Against a snapshot of the local database:

  - the queue leaves out medicines a funder can already identify
  - a medicine the book has nothing for is left out until asked for
  - one that has been on a claim comes before one that has only been sold
  - every row says in words what it carries now, never a blank
  - taking a code puts it on the medicine, and the row leaves the queue
  - a code that cannot be a drug code is refused, and says why

  python tests/test_coding_the_shelf_in_one_pass.py
"""
import sys

from snapshot_app import client, execute, sql


def queue(c, **params):
    said = c.get("/api/code-review/queue", params=params)
    assert said.status_code == 200, said.text
    return said.json()


def run():
    c = client()

    stocked = c.get("/api/dispensing/products?route=prescription&limit=40").json()
    assert len(stocked) >= 3, "need a few products"
    coded, uncoded, unknown = stocked[0], stocked[1], stocked[2]

    # A medicine a funder can already identify.
    execute("update products set nappi_code = '020852' where id = ?", (coded["id"],))
    # One the book names: borrow a description the book actually holds, so the
    # match is the real matcher's and not a fixture's idea of one.
    book = sql("select code, description from drug_codes "
               "where active = 1 and description != '' limit 1")
    assert book, "the local snapshot has no code book to match against"
    execute("update products set name = ?, nappi_code = '' where id = ?",
            (book[0][1], uncoded["id"]))
    # And one the book cannot name at all.
    execute("update products set name = ?, nappi_code = '' where id = ?",
            ("ZZQX HOUSEHOLD SUNDRY", unknown["id"]))

    rows = queue(c, limit=200, include_unknown=False)["rows"]
    ids = [r["product_id"] for r in rows]
    assert coded["id"] not in ids, "a medicine a funder can identify is not waiting"
    print("ok    the queue leaves out medicines a funder can already identify")

    assert unknown["id"] not in ids, "the book has nothing for it, so not offered"
    withall = queue(c, limit=400, include_unknown=True)["rows"]
    assert unknown["id"] in [r["product_id"] for r in withall], \
        "asked for, it appears"
    print("ok    a medicine the book has nothing for is left out until asked for")

    assert uncoded["id"] in ids, f"{book[0][1]} is in the book and should be waiting"
    mine = next(r for r in rows if r["product_id"] == uncoded["id"])
    assert mine["codes"], mine
    print("ok    one the book names is offered, with the codes it offers")

    # Ordered: anything on a claim before anything merely sold.
    claims = [r["claims"] for r in rows]
    assert claims == sorted(claims, reverse=True), claims[:12]
    print("ok    the ones a funder has already answered come first")

    for row in rows:
        assert row["has_said"].strip(), row
        assert "carries" in row["has_said"], row["has_said"]
    print("ok    every row says in words what it carries now")

    # A code that cannot be a drug code.
    refused = c.put(f"/api/code-review/{uncoded['id']}", json={"code": "4913"})
    assert refused.status_code == 400, refused.text
    assert "six digits" in refused.json()["detail"], refused.json()
    nothing = c.put(f"/api/code-review/{uncoded['id']}", json={"code": ""})
    assert nothing.status_code == 400, nothing.text
    print("ok    a code that cannot be a drug code is refused, and says why")

    # Taking one.
    taken = c.put(f"/api/code-review/{uncoded['id']}", json={"code": "020852"})
    assert taken.status_code == 200, taken.text
    assert taken.json()["code"] == "020852", taken.json()
    held = sql("select nappi_code from products where id = ?", (uncoded["id"],))
    assert held[0][0] == "020852", held
    print("ok    taking a code puts it on the medicine itself")

    again = queue(c, limit=200)["rows"]
    assert uncoded["id"] not in [r["product_id"] for r in again], \
        "a decided medicine has left the queue"
    print("ok    and the row leaves the queue")

    progress = queue(c, limit=1)["progress"]
    for key in ("products", "usable", "waiting", "decidable"):
        assert isinstance(progress[key], int), progress
    assert progress["usable"] >= 1, progress
    print("ok    the progress counted is the shelf, not the page")


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:                  # noqa: BLE001
        import os
        import traceback
        traceback.print_exc()
        print("FAIL", exc)
        sys.stdout.flush()
        os._exit(1)
    print("\nall passed")
