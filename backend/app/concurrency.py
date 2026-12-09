"""One counter at a time where two at once would corrupt something.

Three terminals dispensing on a busy morning found three ways to break the
books, none of which a single request can show:

  * Twenty scripts for the last ten units, pressed together, sent five out
    while the shelf fell by three. Stock is read into Python, reduced and
    written back, so two requests reading 10 both wrote 9.
  * One script pressed from several terminals went out more than once: each
    request looked, saw no dispensing yet, and dispensed.
  * Document numbers are the highest issued plus one, so two requests read the
    same highest and the second insert broke the unique index — a 500 on an
    ordinary sale.

Each is a read followed by a write that assumes nothing changed in between.
`serialise` makes that true for the rest of the transaction, and `lock_product`
re-reads a medicine's stock under that guarantee.

The lock is released by the commit or rollback that ends the request, never by
hand, so a failure part-way cannot leave it held.

  PostgreSQL  a transaction-scoped advisory lock on a key, so only work on the
              same thing waits: the same script, the same medicine, the same
              pharmacy's run of invoice numbers. Different pharmacies on one
              database never wait for each other.
  SQLite      the database's own write lock, taken at the start of the
              transaction (BEGIN IMMEDIATE). SQLite has one writer at a time
              whatever is done, so this only makes it wait at the start of the
              work instead of failing, or silently losing an update, halfway.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import tenancy


def _in_order(key: str):
    """A total order over lock keys that reads the trailing number as a number.

    `sorted` on the raw strings puts "product:10" before "product:2", which is
    still a consistent order and so still deadlock-free - any fixed order is.
    But the rule this product states, and guards, is LOWEST ID FIRST, and a
    rule that is true of the code and false of the sentence describing it is
    how the next person reading either one gets it wrong.
    """
    head, _, tail = key.rpartition(":")
    return (head, 0, int(tail), "") if tail.isdigit() else (head, 1, 0, tail)


def serialise(db: Session, key: str) -> None:
    """Hold the lock for `key` until this transaction ends."""
    serialise_all(db, [key])


def serialise_all(db: Session, keys) -> None:
    """Hold the locks for every one of `keys`, IN ONE ROUND TRIP.

    WHY THIS EXISTS. A lock is a statement, and on the hosted database a
    statement is about 95ms whatever it asks for. A six-medicine basket took
    six of them to lock six rows - nearly 600ms of a cashier's wait spent
    saying "mine" six times - and that cost is invisible on a laptop, because
    SQLite has no advisory locks at all and takes its one write lock once.

    `pg_advisory_xact_lock` is a function, so it can be applied to a set:
    every key goes down in a single statement and the transaction comes back
    holding all of them. The locks themselves are unchanged - same keys, same
    scope, same release at commit or rollback.

    AND THE ORDER IS STILL FIXED, which is the half that prevents a deadlock.
    `ORDER BY` inside the subquery decides the order the function is applied
    in, so two baskets naming the same two medicines cannot each hold what the
    other is waiting for. Sorting here as well as in the caller is deliberate:
    this is the function that must not be able to produce an arbitrary order,
    whoever calls it. `pg_advisory_xact_lock` does not time out and no
    `lock_timeout` is set anywhere, so a deadlock here is one that sits there.
    """
    wanted = sorted({str(k) for k in keys if str(k)}, key=_in_order)
    if not wanted:
        return
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        raw = db.connection().connection.dbapi_connection
        # Already writing means the write lock is already held; beginning again
        # would be refused ("cannot start a transaction within a transaction").
        # SQLite has ONE writer whatever is asked for, so the set makes no
        # difference here - which is exactly why the cost above cannot be
        # measured locally.
        if not raw.in_transaction:
            raw.execute("BEGIN IMMEDIATE")
    elif dialect == "postgresql":
        shop = tenancy.current_pharmacy_id() or 0
        scoped = [f"{shop}:{key}" for key in wanted]
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(k, 0)) "
                 "FROM (SELECT unnest(CAST(:keys AS text[])) AS k "
                 "      ORDER BY 1) AS taken"),
            {"keys": scoped})


def lock_product(db: Session, product):
    """The medicine's stock, re-read under a lock, ready to be changed.

    The object passed in may have been loaded before anybody else's change was
    committed; its counts are refreshed in place, so every caller holding it
    sees the current figure rather than the one it read earlier.
    """
    if product is None or product.id is None:
        return product
    serialise(db, f"product:{product.id}")
    # This request's own changes go down first, so the re-read includes them.
    db.flush()
    db.refresh(product)
    return product


def lock_product_ids(db: Session, product_ids) -> list[int]:
    """Take every medicine's lock BEFORE reading any of them.

    `lock_products` below exists for a caller that is already holding the
    rows: it locks, then re-reads, because what it is holding may predate
    somebody else's commit. A caller that knows only the ids - which is what
    arrives in a request body - can do better than that, and read them once,
    under the lock, instead of reading them twice.

    Worth one round trip a basket, and the reason it is safe is the same
    reason the re-read was needed: the lock is what makes "nothing changed
    since I looked" true, so looking afterwards needs no second look.

    Sorted, for the same reason as below: two baskets holding the same two
    medicines in opposite orders could otherwise each hold what the other is
    waiting for, and `pg_advisory_xact_lock` does not time out.
    """
    ids = sorted({int(p) for p in product_ids if p})
    # ONE STATEMENT FOR THE WHOLE BASKET. A lock a medicine was a round trip a
    # medicine; see `serialise_all`.
    serialise_all(db, [f"product:{pid}" for pid in ids])
    # This request's own changes go down first, so anything read afterwards
    # includes them - the same guarantee `lock_products` gets from its flush.
    if ids:
        db.flush()
    return ids


def lock_products(db: Session, products) -> list:
    """Several medicines at once: every lock, then ONE flush and ONE re-read.

    WHY, AND WHAT IT IS WORTH.

    `lock_product` does three things per medicine - take the lock, flush, and
    re-read that one row. A six-medicine script called it six times, so the
    flush and the re-read happened six times each: twelve round trips, about
    1.1 seconds on the hosted database at 95ms, for work that only has to
    happen once. The LOCKS used to cost one statement each as well, because
    each is a different key and that is the whole point of them - and they
    now go down together in one, with the keys and their order unchanged.
    See `serialise_all`.

    AND IT TAKES THEM IN A FIXED ORDER, WHICH FIXES SOMETHING ELSE.

    Sorted by product id, deliberately. `lock_product` was called in the order
    the lines happened to be in, so two dispensings of the same two medicines
    in opposite orders could each hold what the other was waiting for -
    `pg_advisory_xact_lock` does not time out and no `lock_timeout` is set, so
    that is a deadlock that sits there. A consistent order makes it
    impossible: whoever gets the lowest id first gets all of them.

    FAIL-SAFE BY DESIGN. A caller that uses this and then does NOT pass
    `already_locked` to the stock walk simply locks twice - slower, still
    correct. The opposite arrangement, where the walk assumed somebody else
    had locked, would lose a stock update the first time a caller forgot.
    """
    rows = [p for p in products if p is not None and p.id is not None]
    if not rows:
        return []
    seen, ordered = set(), []
    for p in sorted(rows, key=lambda r: r.id):
        if p.id not in seen:
            seen.add(p.id)
            ordered.append(p)
    # ONE STATEMENT, not one a medicine. The locks are identical and so
    # is their order; see `serialise_all`.
    serialise_all(db, [f"product:{p.id}" for p in ordered])
    # Once, not once per medicine: this request's own changes go down, then
    # every locked row comes back in a single statement. `populate_existing`
    # because these objects are already in the identity map - without it the
    # query returns the cached copies and the re-read does nothing at all.
    db.flush()
    from .models import Product

    (db.query(Product)
       .filter(Product.id.in_([p.id for p in ordered]))
       .populate_existing()
       .all())
    return ordered
