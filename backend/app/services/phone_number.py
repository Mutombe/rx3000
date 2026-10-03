"""One shape for a Zimbabwean mobile number, so one person is one account.

WHY THIS EXISTS AT ALL

The patient app's identity IS the phone number. That only works if the same
handset always produces the same string, and in this country it does not: the
same number is written 0772 123 456 at the counter, +263 772 123 456 on a
medical aid card, 263772123456 by an SMS gateway, and 077-212-3456 by somebody
being helpful. Stored as typed, that is four accounts for one person, four
sets of links, and a patient who signs in and cannot find their own repeats.

So every number entering the app goes through `normalise` first, and what is
stored is always the same: a plus, the country code, the subscriber digits.

WHY IT IS NOT A GENERAL PURPOSE LIBRARY

It is not trying to be libphonenumber. It knows Zimbabwe, because that is
where every patient of every pharmacy on this system is, and it refuses what
it does not recognise rather than guessing. A wrong guess here does not fail
loudly, it silently addresses somebody else's handset with a code that unlocks
a medical record, which is the one mistake this module exists to not make.

MATCHING AGAINST WHAT THE PHARMACY ALREADY HOLDS

`Patient.phone` is free text typed at a counter over years, in every one of the
shapes above. `same(a, b)` is therefore what the link lookup uses: it
normalises both sides and compares, so a patient whose record says 0772 123456
is found by an app account of +263772123456. Comparing the raw strings finds
nobody, which reads as "this pharmacy does not have you" to a patient who has
been going there for a decade.
"""
from __future__ import annotations

import re

#: Zimbabwe. The only country this system is sold in; see the module note on
#: why this is deliberately not a world wide implementation.
COUNTRY = "263"

#: The mobile prefixes in use, written as they appear after the country code.
#: 71 NetOne, 73 Telecel, 77 and 78 Econet. Landlines are not accepted: a code
#: sent to a landline is a code nobody receives, and the refusal should say so
#: at the keyboard rather than as a message that never arrives.
MOBILE = ("71", "73", "77", "78")

#: What a subscriber number is once the country code and any trunk zero are
#: off: a two digit network prefix and seven more digits.
LENGTH = 9


class NotAPhoneNumber(ValueError):
    """Refused, with the sentence to show the person who typed it."""


def digits(raw: str) -> str:
    """Everything that is not a digit, gone. Keeps nothing clever."""
    return re.sub(r"\D", "", raw or "")


def normalise(raw: str) -> str:
    """The one stored shape, or a refusal saying what is wrong with it.

    Accepts every shape a Zimbabwean number is written in and returns
    `+263XXXXXXXXX`. Refuses landlines and anything it cannot place, because
    the alternative is sending somebody's unlock code to a handset that is not
    theirs.
    """
    raw = (raw or "").strip()
    if not raw:
        raise NotAPhoneNumber("Enter your mobile number.")

    number = digits(raw)

    # 00263..., the international prefix dialled rather than typed as a plus.
    if number.startswith("00" + COUNTRY):
        number = number[2:]
    # 263772123456
    if number.startswith(COUNTRY):
        number = number[len(COUNTRY):]
    # 0772123456, the trunk zero somebody dials from inside the country.
    elif number.startswith("0"):
        number = number[1:]

    if len(number) != LENGTH or not number.isdigit():
        raise NotAPhoneNumber(
            "That is not a Zimbabwean mobile number. It should be nine "
            "digits after the 0, like 0772 123 456.")
    if not number.startswith(MOBILE):
        raise NotAPhoneNumber(
            "That looks like a landline. The code is sent by text, so it "
            "needs a mobile number.")
    return f"+{COUNTRY}{number}"


def tidy(raw: str) -> str:
    """Normalise where possible, and hand back the original where not.

    For the pharmacy's own records, which are full of numbers typed years ago
    and are not the app's to reject. Nothing is lost and nothing is guessed.
    """
    try:
        return normalise(raw)
    except NotAPhoneNumber:
        return (raw or "").strip()


def same(a: str, b: str) -> bool:
    """Whether two numbers, written any way at all, are one handset.

    Both sides normalised. Where a side cannot be normalised it is compared on
    its digits instead, so a record holding a number this module does not
    recognise still matches itself rather than matching nothing.
    """
    if not a or not b:
        return False
    try:
        return normalise(a) == normalise(b)
    except NotAPhoneNumber:
        left, right = digits(a), digits(b)
        # The last nine digits are the subscriber number whatever is in front
        # of them, which is what makes 0772123456 and 263772123456 one person.
        return bool(left) and left[-LENGTH:] == right[-LENGTH:]
