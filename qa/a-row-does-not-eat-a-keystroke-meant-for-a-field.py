"""A container that activates on a key does not steal it from a control inside.

WHAT THIS IS ABOUT, and it took five rounds to find:

    "In the directions field in the dispensary console field, there is still no
    freedom to type at all, I TOLD YOU... WTF MAN, how many times do we have to
    discuss something for you actually do it"

    "i see the capital letter but after i type any rando word i still cant have
    a space... THE DIRECTIONS FIELD IS STILL FAILING TO DO FREETYPING AND DOING
    SPACES, ITS STILL TOO RIGID"

The space bar was never broken in `SigInput`. The row around it was a
`role="button"` with `tabIndex={0}`, so it activated on Space the way a button
should:

    onKeyDown={(e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); ... }
    }}

Every cell editor on that row - directions, quantity, repeats, days, money -
sits INSIDE that div. A space typed into one of them was handled correctly by
the field, bubbled up to the row, and was cancelled there. The character never
arrived and the row toggled instead. Enter did the same thing.

FOUR FIXES WENT INTO `SigInput` AND NONE OF THEM COULD HAVE WORKED, because
the field was never the thing refusing. A harness that renders the field on its
own cannot see it either - there is no row above it to bubble to - so the fault
was invisible from both of the places that kept being looked at. It was found
by reading the ancestor, not the control.

THE RULE. A keyboard activation handler on a container must ignore keys that
came from inside it:

    if (e.target !== e.currentTarget) return;

WHAT IS GUARDED. Every `onKeyDown` in the front end that activates on Space or
Enter and sits on an element carrying `role` and `tabIndex` - that is, a
container pretending to be a button - must carry that check. A control's own
handler (an `<input>`, `<button>`, `<textarea>`) is not a container and is left
alone, because there is nothing inside it to steal from.

Run: python -E qa/a-row-does-not-eat-a-keystroke-meant-for-a-field.py [--plant]
"""
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend/src"

wrong: list[str] = []


def handler_body(text: str, at: int) -> str:
    """The whole of `onKeyDown={...}`, by matching its braces.

    A FIXED WINDOW WAS NOT GOOD ENOUGH, and the plant proved it. The first
    version read a generous 2400 characters after `onKeyDown=` - and the
    explanation written above the fix in `Dispense` is itself longer than
    that, so the `e.key === " "` it guards fell outside the window. The check
    found nothing, passed, and went on passing with the rule deleted. A guard
    that reads a window instead of the thing itself is not a guard.
    """
    open_brace = text.find("{", at)
    if open_brace < 0:
        return ""
    depth, i, n = 0, open_brace, len(text)
    while i < n:
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[at:i + 1]
        i += 1
    return text[at:]


def without_comments(body: str) -> str:
    """The code only.

    AND THE PLANT CAUGHT THIS ONE TOO. The first version asked whether the
    handler body contained `e.target !== e.currentTarget` - and the
    explanation written above the fix NAMES that expression in prose. So with
    the rule deleted the words were still there, the check was satisfied by a
    comment, and the guard passed on a row that ate every space. A check that
    reads the explanation instead of the code tests nothing.
    """
    body = re.sub(r"/\*.*?\*/", " ", body, flags=re.S)
    return "\n".join(re.sub(r"//.*$", "", ln) for ln in body.splitlines())


def container_handlers(text: str, rel: str):
    """Each (line, body, tag) where a container activates on Space or Enter."""
    for hit in re.finditer(r"onKeyDown=", text):
        start = hit.start()
        body = handler_body(text, start)
        activates = re.search(r'e\.key === " "|e\.key === "Enter"', body)
        if not activates:
            continue
        # The opening tag this handler belongs to: scan back to the `<`.
        head = text.rfind("<", 0, start)
        if head < 0:
            continue
        tag = text[head:start]
        # A real control looks after itself; there is nothing inside an
        # `<input>` for it to steal a key from.
        name = re.match(r"<(\w+)", tag)
        if name and name.group(1).lower() in {
                "input", "textarea", "button", "select", "option"}:
            continue
        # A container pretending to be a control is the shape that bites: it
        # is focusable AND it answers to a key.
        if "tabIndex" not in tag or "role=" not in tag:
            continue
        line = text.count("\n", 0, start) + 1
        yield line, body, tag


def check():
    for path in sorted(SRC.rglob("*.tsx")):
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for line, body, tag in container_handlers(text, rel):
            if "e.target !== e.currentTarget" in without_comments(body):
                continue
            klass = re.search(r'className="([^"]{0,60})', tag)
            wrong.append(
                f"{rel}:{line} activates on Space or Enter and does not "
                f"ignore keys from inside it"
                + (f" (<{klass.group(1)}>)" if klass else "")
                + ".\n    Add `if (e.target !== e.currentTarget) return;` "
                f"first. Without it, every space and every Enter typed into "
                f"any field inside this element is cancelled here - which is "
                f"what ate the directions field for the life of the product "
                f"and took five rounds to find, because the field was never "
                f"the thing refusing.")


def plant() -> int:
    """Take the rule off the dispensary row, as it was until today."""
    target = SRC / "pages/Dispense.tsx"
    was = target.read_text(encoding="utf-8", newline="")
    good = "if (e.target !== e.currentTarget) return;"
    if was.count(good) < 1:
        print("PLANT CANNOT BE SET - the line it removes is not there:")
        print("  " + good)
        return 1
    try:
        target.write_text(was.replace(good, "// planted", 1),
                          encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - a row that eats a dispenser's spaces "
                  "passed this guard:")
            print((done.stdout or done.stderr or "")[-700:])
            return 1
        print("plant caught:")
        for ln in (done.stdout or "").splitlines():
            if ln.strip().startswith("frontend/"):
                print("  " + ln.strip()[:150])
                break
        return 0
    finally:
        target.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    check()
    if wrong:
        print(f"\nFAIL  {len(wrong)} container(s) stealing keys from the "
              f"fields inside them\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   no container steals a keystroke meant for a field inside it")
