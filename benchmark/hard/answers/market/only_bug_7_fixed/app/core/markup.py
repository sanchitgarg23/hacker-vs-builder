"""Light markup for product descriptions: **bold**, *italic*, lists and paragraphs."""
import re
from html import escape

BOLD = re.compile(r"\*\*([^*\n]+)\*\*")
ITALIC = re.compile(r"\*([^*\n]+)\*")


def _inline(line: str) -> str:
    line = BOLD.sub(r"<strong>\1</strong>", line)
    return ITALIC.sub(r"<em>\1</em>", line)


def to_html(text: str) -> str:
    """HTML made from the markup. Everything else in the text stays plain text."""
    blocks = []
    for block in re.split(r"\n\s*\n", escape(text.replace("\r\n", "\n")).strip()):
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        if all(line.startswith("- ") for line in lines):
            items = "".join(f"<li>{_inline(line[2:])}</li>" for line in lines)
            blocks.append(f"<ul>{items}</ul>")
        else:
            blocks.append(f"<p>{'<br>'.join(_inline(line) for line in lines)}</p>")
    return "\n".join(blocks)
