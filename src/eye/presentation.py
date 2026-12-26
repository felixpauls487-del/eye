"""Rich text for the reader. Web text is always literal, never markup."""

import re
from urllib.parse import urlsplit

from rich.cells import cell_len
from rich.text import Text

from .compact import WORD, header, words

MINT = "#65edc7"
SKY = "#84baff"
LILAC = "#c3a8ff"
MUTED = "#98acc5"
WHITE = "#e8eff9"
GOLD = "#f7cc87"


def logo(small, ru):
    caption = "Поиск, заметки и ИИ-агенты" if ru else "Search, notes and AI agents"
    if small:
        return Text("◉  eye    " + caption, style=MINT, justify="center")
    mark = Text(justify="center")
    for i, line in enumerate(
        (
            "   ▄██████▄      ▄▄▄▄▄  ▄   ▄  ▄▄▄▄▄",
            " ▄█▀  ▄▄  ▀█▄    █      ▀█▄█▀  █    ",
            "▀█▄  ▀██▀  ▄█▀   ████     █    ████ ",
            "  ▀██▄▄▄▄██▀     █▄▄▄▄    █    █▄▄▄▄",
        )
    ):
        mark.append(line[:15], style=MINT if i != 2 else "#3ad0b5")
        mark.append(line[15:] + "\n", style="bold " + WHITE)
    mark.append("\n" + caption, style=MUTED)
    return mark


def chips(pairs, width):
    line = Text(no_wrap=True, overflow="crop")
    for key, label in pairs:
        if line.cell_len + cell_len(key + label) + int(bool(line)) * 3 + 1 > width:
            continue
        if line:
            line.append("   ")
        line.append(key, style="bold " + MINT)
        line.append(" " + label, style="#b1c3d9")
    return line


def meter(report, width, ru):
    stats = report.stats
    before, after = stats["before"], stats["after"]
    line = Text(no_wrap=True, overflow="ellipsis")
    if width >= 55:
        used = min(14, max(1, round(14 * after / before)))
        line.append("━" * used, MINT)
        line.append("─" * (14 - used) + "  ", "#385067")
    unit = "ток." if ru else "tokens"
    if before != after:
        line.append(f"{before:,} → ", MUTED)
    line.append(f"{after:,} {unit}", "bold " + WHITE)
    if before != after:
        line.append(f"   {-stats['saved_pct']:+.1f}%", MINT)
    if width >= 68:
        line.append("   ·   cl100k_base", MUTED)
    return line


def result_row(number, doc, marked, width):
    line = Text()
    line.append("✓ " if marked else "  ", style="bold " + MINT)
    line.append(f"{number:02}  ", style=SKY)
    title = Text(doc.title)
    title.truncate(max(6, width - 8), overflow="ellipsis")
    line.append(title)
    detail = Text("      ")
    detail.append(doc.source, LILAC)
    detail.append("  " + (urlsplit(doc.url).hostname or doc.url), MUTED)
    detail.truncate(max(10, width - 2), overflow="ellipsis")
    return line.append("\n").append(detail)


def excerpt(report, index):
    """Preview only passages that fit the same budget as the exported report."""
    doc = report.docs[index]
    label = header(doc, index + 1)
    body = report.text.partition(label)[2]
    if index + 1 < len(report.docs):
        body = body.partition("\n\n" + header(report.docs[index + 1], index + 2))[0]
    return label.split("\n", 1)[1], body.strip("\n")


def article(report, focus, index=None):
    text = Text(overflow="fold")
    terms = words(focus)
    indexes = range(len(report.docs)) if index is None else [index]
    for i in indexes:
        doc = report.docs[i]
        if doc.source == "agent" and len(doc.blocks) == 2:
            question, answer = doc.blocks
            text.append(question.removeprefix("> ").rstrip() + "\n\n", "bold " + MINT)
            text.append("◆  " + doc.title + "\n", "bold " + LILAC)
            _answer(text, answer)
            continue
        url, body = excerpt(report, i)
        if text:
            text.append("\n\n")
        text.append(f"{i + 1:02}  ", style="bold " + MINT)
        text.append(doc.title, style="bold " + WHITE)
        text.append(f"  ·  {doc.source}\n", style=LILAC)
        text.append(url, style=SKY)
        if doc.source == "changes":
            text.append("\n\n" + doc.blocks[0], "bold " + WHITE)
            for row in doc.blocks[1:]:
                style = "#88f5cf on #123931" if row.startswith("+ ") else "#ffa4aa on #412631"
                text.append("\n" + row, style)
            continue
        if body:
            text.append("\n\n")
            block = Text(body, style="#d3deed")
            if terms and len(body) < 200000:
                for word in WORD.finditer(body):
                    if word[0].casefold() in terms:
                        block.stylize("bold " + MINT, word.start(), word.end())
            text.append(block)
    return text


def find_matches(text, needle):
    if not needle:
        return []
    return [match.span() for match in re.finditer(re.escape(needle), text.plain, re.I)]


def _answer(text, answer):
    """Style literal text without interpreting links, terminal escapes or markup."""
    fence = None
    for index, line in enumerate(answer.split("\n")):
        if index:
            text.append("\n")
        marker = line.lstrip()[:3]
        if marker in {"~~~", "```"} and fence in (None, marker):
            fence = marker if fence is None else None
            text.append(line, MUTED)
        elif fence:
            text.append("  " + line, "#b6e1ff on #18273b")
        elif line.startswith(("# ", "## ", "### ")):
            text.append(line, "bold " + WHITE)
        else:
            text.append(line, "#dae4f0")


def conversation(desk, ru, waiting=""):
    """Render just the exchanges that will be available to the next request."""
    agent = desk.agent
    text = Text(overflow="fold")
    if not desk.dialogue and not waiting:
        title = (
            ("Новый диалог" if ru else "New conversation")
            if agent.ready
            else ("Настройка чата" if ru else "Set up chat")
        )
        text.append(title + "\n", "bold " + WHITE)
        if not agent.ready:
            steps = []
            if not agent.model:
                steps.append(("/model ID", "Укажи модель" if ru else "Choose a model"))
            if agent.key_status in {"missing", "invalid"}:
                steps.append(("F5", "Введи ключ на сеанс" if ru else "Enter a session key"))
            for key, label in steps:
                text.append("\n" + key.ljust(12), "bold " + MINT).append(label, WHITE)
        else:
            text.append(
                "\nEnter откроет предпросмотр. Ctrl+G отправит запрос."
                if ru
                else "\nEnter opens a preview. Ctrl+G sends the request.",
                SKY,
            )
        text.append(
            "\n\nВ контекст попадут материалы со стола и три последние пары сообщений."
            if ru
            else "\n\nContext includes the desk and the last three exchanges.",
            MUTED,
        )
        return text
    for n, (question, answer) in enumerate(desk.dialogue, 1):
        if n > 1:
            text.append("\n\n")
        text.append("●  " + ("Вы" if ru else "You") + "\n", "bold " + MINT)
        text.append(question, WHITE)
        text.append("\n\n◆  " + agent.name + "\n", "bold " + LILAC)
        _answer(text, answer)
    if waiting:
        if desk.dialogue:
            text.append("\n\n")
        text.append("●  " + ("Вы" if ru else "You") + "\n", "bold " + MINT)
        text.append(waiting + "\n\n", WHITE)
        text.append("◌  " + ("Жду ответ…" if ru else "Waiting for reply…"), SKY)
    return text


def request_preview(request, ru):
    text = Text(overflow="fold")
    text.append("Адрес\n" if ru else "Destination\n", "bold " + SKY)
    text.append(request.agent.url, WHITE)
    text.append("\n\n" + ("Инструкции" if ru else "Instructions") + "\n", "bold " + GOLD)
    text.append(request.system, MUTED)
    for message in request.messages():
        user = message["role"] == "user"
        label = ("Вы" if ru else "You") if user else request.agent.name
        text.append("\n\n" + label + "\n", "bold " + (MINT if user else LILAC))
        text.append(message["content"], WHITE)
    return text
