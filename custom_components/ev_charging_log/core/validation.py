"""Reading typed values and checking them against the rest of the log."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .models import Record


class ReplyError(ValueError):
    """A reply that cannot be used. The text is shown to the owner."""


@dataclass
class Problem:
    """A value that looks wrong."""

    field: str
    message: str
    # Another field whose change can cause the same problem.
    other: str | None = None


def _percent(text: str) -> float:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise ReplyError(f"'{text}' is not a battery %") from None
    if not 0 <= value <= 100:
        raise ReplyError(f"Battery {value:g}% is not between 0 and 100")
    return value


def _clean(text: str) -> str:
    return re.sub(r"%|\bkm\b", " ", text, flags=re.IGNORECASE).strip()


def parse_start_reply(text: str) -> tuple[int, float]:
    """Read km and battery %, for example '45210 34' or '45.210 34%'.

    Separators inside the km are thousands separators when the two numbers are
    set apart by a space or semicolon; without one, the separator itself
    divides km from %.
    """
    cleaned = _clean(text)
    parts = [p for p in re.split(r"[\s;]+", cleaned) if p]
    if len(parts) == 1:
        parts = [p for p in re.split(r"[,/]", cleaned) if p]
    if len(parts) != 2:
        raise ReplyError("Reply with km and battery %, e.g. 45210 34")
    km = parts[0].rstrip(".,")
    if not re.fullmatch(r"\d+|\d{1,3}([.,]\d{3})+", km, flags=re.ASCII):
        raise ReplyError(f"'{km}' is not a km reading")
    km = re.sub(r"[.,]", "", km)
    return int(km), _percent(parts[1])


def parse_end_reply(text: str) -> float:
    """Read a battery %, for example '80' or '80 %'."""
    cleaned = _clean(text)
    if not cleaned or len(cleaned.split()) != 1:
        raise ReplyError("Reply with the battery %, e.g. 80")
    return _percent(cleaned)


def check(
    record: Record, previous: Record | None, following: Record | None
) -> list[Problem]:
    """Check a record's typed values.

    The neighbours are the nearest earlier and later records that have a km.
    """
    problems = []
    for name, label in (("start_pct", "Start"), ("end_pct", "End")):
        value = getattr(record, name)
        if value is not None and not 0 <= value <= 100:
            problems.append(
                Problem(name, f"{label} {value:g}% is not between 0 and 100")
            )
    if record.pct_gained is not None and record.pct_gained < 0:
        problems.append(
            Problem(
                "end_pct",
                f"End {record.end_pct:g}% is below the start {record.start_pct:g}%",
                "start_pct",
            )
        )
    if record.km is not None:
        if record.km < 0:
            problems.append(Problem("km", f"km {record.km} is negative"))
        elif previous and previous.km is not None and record.km < previous.km:
            problems.append(
                Problem(
                    "km", f"km {record.km} is below the previous {previous.km}", "start"
                )
            )
        elif following and following.km is not None and record.km > following.km:
            problems.append(
                Problem(
                    "km", f"km {record.km} is above the next {following.km}", "start"
                )
            )
    return problems
