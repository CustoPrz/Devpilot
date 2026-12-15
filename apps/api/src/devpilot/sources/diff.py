"""Compute unified-diff hunks with old/new line numbers."""

import difflib
import re

from devpilot.sources.models import DiffLine, Hunk, LineKind

_HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def compute_hunks(old: str, new: str, context: int = 3) -> list[Hunk]:
    raw = difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=context)
    hunks: list[Hunk] = []
    old_no = new_no = 0
    for line in raw:
        if line.startswith(("---", "+++")):
            continue
        match = _HUNK_HEADER.match(line)
        if match:
            o_start, o_len, n_start, n_len = match.groups()
            hunks.append(
                Hunk(
                    old_start=int(o_start),
                    old_len=int(o_len) if o_len is not None else 1,
                    new_start=int(n_start),
                    new_len=int(n_len) if n_len is not None else 1,
                    lines=[],
                )
            )
            # For an empty side difflib reports start 0; the next line is number 1.
            old_no, new_no = max(int(o_start), 1), max(int(n_start), 1)
            continue
        kind: LineKind = line[0]  # type: ignore[assignment]
        text = line[1:]
        if kind == "+":
            hunks[-1].lines.append(DiffLine(kind=kind, old_no=None, new_no=new_no, text=text))
            new_no += 1
        elif kind == "-":
            hunks[-1].lines.append(DiffLine(kind=kind, old_no=old_no, new_no=None, text=text))
            old_no += 1
        else:
            hunks[-1].lines.append(DiffLine(kind=" ", old_no=old_no, new_no=new_no, text=text))
            old_no += 1
            new_no += 1
    return hunks


def render_hunks(hunks: list[Hunk]) -> str:
    """Text form for models: every line carries its head-side number so references are exact."""
    out: list[str] = []
    for h in hunks:
        out.append(f"@@ -{h.old_start},{h.old_len} +{h.new_start},{h.new_len} @@")
        for line in h.lines:
            number = f"{line.new_no:>4}" if line.new_no is not None else "    "
            out.append(f"{number} {line.kind} {line.text}")
    return "\n".join(out)


def parse_patch(patch: str) -> list[Hunk]:
    """Parse the per-file unified diff GitHub returns (`patch`), keeping line numbers.

    "\\ No newline at end of file" markers are ignored; anything before the first hunk header
    is ignored, so a malformed patch yields fewer hunks rather than wrong line numbers.
    """
    hunks: list[Hunk] = []
    old_no = new_no = 0
    for line in patch.splitlines():
        match = _HUNK_HEADER.match(line)
        if match:
            o_start, o_len, n_start, n_len = match.groups()
            hunks.append(
                Hunk(
                    old_start=int(o_start),
                    old_len=int(o_len) if o_len is not None else 1,
                    new_start=int(n_start),
                    new_len=int(n_len) if n_len is not None else 1,
                    lines=[],
                )
            )
            old_no, new_no = int(o_start), int(n_start)
            continue
        if not hunks or not line or line.startswith("\\"):
            if hunks and not line:
                # An empty context line can lose its leading space in transit.
                hunks[-1].lines.append(DiffLine(kind=" ", old_no=old_no, new_no=new_no, text=""))
                old_no += 1
                new_no += 1
            continue
        kind, text = line[0], line[1:]
        if kind == "+":
            hunks[-1].lines.append(DiffLine(kind="+", old_no=None, new_no=new_no, text=text))
            new_no += 1
        elif kind == "-":
            hunks[-1].lines.append(DiffLine(kind="-", old_no=old_no, new_no=None, text=text))
            old_no += 1
        elif kind == " ":
            hunks[-1].lines.append(DiffLine(kind=" ", old_no=old_no, new_no=new_no, text=text))
            old_no += 1
            new_no += 1
    return hunks
