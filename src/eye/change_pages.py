"""Bounded, session-local delivery of an MCP comparison."""

from dataclasses import dataclass
from secrets import token_urlsafe

from .compact import header, tokens
from .net import EyeError
from .read import Document


def fragment(row, offset, room):
    """Split only an oversized entry, keeping its sign and whole Unicode characters."""
    start = 2 + offset  # Skip the sign and space, which repeat on every page.
    low, high = 0, min(len(row) - start, room * 8)
    while low < high:
        size = (low + high + 1) // 2
        if tokens(row[:2] + row[start : start + size] + "\n") <= room:
            low = size
        else:
            high = size - 1
    if not low:
        raise EyeError("Increase budget to fit the citation and a change fragment")
    next_offset = offset + low if start + low < len(row) else 0
    return row[:2] + row[start : start + low] + "\n", next_offset


def page(delta, budget, position):
    """Return cited text and the next (block index, character offset), if any."""
    heading = header(delta, 1) + "\n" + delta.blocks[0] + "\n"
    left = budget - tokens(heading)
    if left < 0:
        raise EyeError("Increase budget to fit the change summary")
    index, offset = position
    lines = []
    note = ""
    while index < len(delta.blocks):
        row = delta.blocks[index]
        cost = tokens(row + "\n") if not offset else None
        if cost is not None and cost <= left:
            lines.append(row + "\n")
            left -= cost
            index += 1
        elif lines:
            break
        else:
            part, offset = fragment(row, offset, left)
            lines.append(part)
            status = "continues" if offset else "ends here"
            note = f"Note: Split entry {index} {status}. Its sign repeats on each page.\n"
            if not offset:
                index += 1
            break
    text = heading + "".join(lines)
    if tokens(text) > budget:
        raise EyeError("Increase budget to fit the change page")
    return text + note, (index, offset) if index < len(delta.blocks) else None


@dataclass
class Pending:
    baseline: list[str]
    current: list[str]
    delta: Document
    budget: int
    focus: str
    position: tuple[int, int] | None = (1, 0)
    cursor: str = ""
    last_cursor: str = ""
    last_reply: str = ""
    ack: str = ""

    def reply(self, continuation):
        if continuation is not None:
            if self.cursor:
                continuation["cursor"] = self.cursor
            elif self.ack:
                continuation["ack"] = self.ack
        return self.last_reply

    def advance(self, continuation=None):
        text, self.position = page(self.delta, self.budget, self.position)
        self.last_cursor = self.cursor
        self.cursor = ""
        if self.position:
            self.cursor = token_urlsafe(16)
            text += f"Note: More changes. Repeat eye_changes with cursor={self.cursor}\n"
        elif self.last_cursor:
            self.ack = token_urlsafe(16)
            text += f"Note: Accept these changes by calling eye_changes with ack={self.ack}\n"
        self.last_reply = text
        return self.reply(continuation)


def resume(history, url, pages, args, continuation=None):
    """A continuation never fetches the document or changes another comparison."""
    cursor = args.get("cursor")
    ack = args.get("ack")
    if cursor and ack:
        raise EyeError("Use cursor or ack, not both")
    for key, pending in history.items():
        if key[:2] != (url, pages) or not isinstance(pending, Pending):
            continue
        if cursor not in (pending.cursor, pending.last_cursor) and ack != pending.ack:
            continue
        if args.get("budget", pending.budget) != pending.budget or (
            args.get("focus", pending.focus) != pending.focus
        ):
            raise EyeError("Keep the original budget and focus or start a new comparison")
        if ack:
            history[key] = pending.current
            history.move_to_end(key)
            return "Baseline updated for this MCP session.\n"
        if cursor == pending.last_cursor:
            return pending.reply(continuation)
        return pending.advance(continuation)
    raise EyeError("Unknown or expired cursor or ack. Start a new eye_changes comparison.")
