"""Every endpoint that lists products reports what is in the reader's branch.

THE BUG THIS EXISTS FOR. `list_products_paged` - the browse list behind the
products page - worked out the reader's branch, used it to filter the search
and to find their hidden products, and then never asked how much of anything
was in that branch. `ProductOut.here` is not a column, so `model_validate`
left it null and the screen drew nought for every row, at every branch, for
everyone, for as long as paging had existed. A 424-line delivery went onto
the Kwekwe shelf and the screen that exists to show it said nothing had
arrived.

Its sibling `list_products` had filled the same field for months, with a
comment above it explaining why. ONE OF TWO ENDPOINTS WAS FIXED. That is the
shape of fault this guard is for, so it checks every product-listing
endpoint there is rather than the one that was broken - a third one written
next year is covered the day it is written.

WHY BOTH FIGURES. `here` is what can be handed over; `here_undated` is what
is present and cannot go out yet. Reporting only the first is how a shelf
holding 287,935 undated units reads as an empty one - which is the incident
that put the comment in the sibling in the first place.
"""
import ast
import io
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROUTER = HERE.parent / "backend" / "app" / "routers" / "stock_router.py"
PLANT = "--plant" in sys.argv

#: An endpoint is a product LIST if it returns many products. Named rather
#: than guessed, because `product_variants` returns products too and is a
#: different question - it reports alternatives, not what is in stock.
LISTS = ("list_products", "list_products_paged")

#: What a row of such a list has to carry.
FIGURES = ("here", "here_undated")


def _assignments(tree: ast.Module, function: str) -> set[str]:
    """The attribute names the function sets on a row, however it loops."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if not (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == function):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Assign):
                for target in inner.targets:
                    if isinstance(target, ast.Attribute):
                        found.add(target.attr)
            elif isinstance(inner, ast.Subscript):
                pass
    return found


def _calls(tree: ast.Module, function: str) -> set[str]:
    """The functions it calls, so "asked the branch service" is checkable."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if not (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == function):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Call):
                f = inner.func
                if isinstance(f, ast.Attribute):
                    found.add(f.attr)
                elif isinstance(f, ast.Name):
                    found.add(f.id)
    return found


def check(source: str) -> list[str]:
    tree = ast.parse(source)
    names = {n.name for n in ast.walk(tree)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    faults = []
    for function in LISTS:
        if function not in names:
            faults.append(
                f"{function} is gone from stock_router. If it was renamed, "
                f"name the new one in LISTS - an endpoint this guard cannot "
                f"find is an endpoint it is not checking.")
            continue
        sets = _assignments(tree, function)
        missing = [f for f in FIGURES if f not in sets]
        if missing:
            faults.append(
                f"{function} never sets {', '.join(missing)} on its rows. "
                f"These are not columns, so the response model leaves them "
                f"null and every row on the screen reads 0 - a full shelf "
                f"drawn as an empty one, with nothing looking wrong.")
        called = _calls(tree, function)
        if "on_hand_many" not in called:
            faults.append(
                f"{function} never calls on_hand_many, so whatever it is "
                f"putting in those fields did not come from asking the "
                f"branch what it holds.")
    return faults


def main() -> int:
    source = io.open(ROUTER, encoding="utf-8", newline="").read()

    if PLANT:
        # THE PLANT IS THE ORIGINAL BUG: take the fill out of the paged list
        # and leave the sibling alone, which is exactly the state that shipped.
        start = source.index("    # WHAT IS ACTUALLY ON THE SHELF.")
        end = source.index("    if include_hidden:", start)
        planted = source[:start] + source[end:]
        faults = check(planted)
        if not faults:
            print("  PLANT NOT CAUGHT: the fill was removed from "
                  "list_products_paged and this guard still passed.")
            return 1
        print("  plant caught:")
        for f in faults:
            print(f"    - {f}")
        return 0

    faults = check(source)
    if faults:
        print("  A PRODUCT LIST DOES NOT SAY WHAT IS ON THE SHELF\n")
        for f in faults:
            print(f"    - {f}\n")
        return 1
    print(f"  ok: all {len(LISTS)} product list(s) fill "
          f"{' and '.join(FIGURES)} from the branch's own stock")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
