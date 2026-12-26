"""Reading the file a reference list comes in: a Word document, Markdown or plain text, where only the References
section is wanted, or a .bib or .ris file, which is all references."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
HEADING = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\d+[.)]?\s*)?(references|reference list|bibliography|works cited|sources)\s*:?\s*$",
    re.IGNORECASE,
)
NEXT_SECTION = re.compile(r"^\s*(?:#{1,6}\s+\S|(?:appendix|appendices|acknowledg(?:e)?ments)\b)", re.IGNORECASE)


def docx_text(path: Path) -> str:
    """The paragraphs of a .docx, one per line. Reads the XML directly, so nothing extra needs installing."""
    with zipfile.ZipFile(path) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))
    return "\n".join("".join(t.text or "" for t in p.iter(f"{W}t")) for p in root.iter(f"{W}p"))


def references_section(text: str) -> str:
    """The text under the last References (or Bibliography, Works cited...) heading, up to the next heading or
    appendix. The whole text when there is no such heading, as in a file that is only a reference list."""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if HEADING.match(line)]
    if not starts:
        return text
    body = lines[starts[-1] + 1 :]
    end = next((i for i, line in enumerate(body) if NEXT_SECTION.match(line)), len(body))
    return "\n".join(body[:end])


def read(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return references_section(docx_text(path))
    text = path.read_text(encoding="utf-8", errors="replace")
    return text if suffix in (".bib", ".ris") else references_section(text)
