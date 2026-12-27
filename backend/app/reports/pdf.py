"""Prints the sections of a report as a PDF."""

import io
import unicodedata
from collections.abc import Iterable, Iterator
from functools import cache
from itertools import groupby
from threading import Lock
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate

_MARGIN = 56
_PADDING = 6
_LABEL_WIDTH = 150
_FONT, _BOLD = "Vera", "VeraBd"  # embedded, and part of ReportLab
_INK, _MUTED, _GREEN = HexColor("#1f2937"), HexColor("#6b7280"), HexColor("#176633")

# Not in that font. Every PDF reader has these in its Symbol font.
_SYMBOLS = frozenset(
    "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαβγδεζηθικλμνξοπρςστυφχψωϑϒϕϖ"
    "←↑→↓↔⇐⇑⇒⇓⇔∀∃∈∉∋∏∗∝∠∧∨∩∪∫∴∼≅≡⊂⊃⊄⊆⊇⊕⊗⊥"
)
_LOWERED = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋", "0123456789+−")
_RAISED = str.maketrans("⁰⁴⁵⁶⁷⁸⁹⁺⁻", "0456789+−")
# Two background jobs can write at the same time, and ReportLab shares its fonts.
_lock = Lock()
_MISSING_NOTE = (
    "Some characters are not available in the font of this PDF and appear as a question "
    "mark. The preview in TruSample shows them."
)


def _style(name: str, **options) -> ParagraphStyle:
    size = options.pop("fontSize", 9)
    return ParagraphStyle(
        name,
        **{
            "fontName": _FONT,
            "fontSize": size,
            "leading": size * 1.45,
            "textColor": _INK,
            "spaceAfter": 3,
            "bulletFontName": _FONT,
            "bulletFontSize": size,
            **options,
        },
    )


_HEADING = {"fontName": _BOLD, "keepWithNext": 1}
_TITLE = _style("title", fontSize=18, fontName=_BOLD, spaceAfter=6)
_HEADINGS = {
    1: _style("h1", fontSize=13, spaceBefore=18, textColor=_GREEN, **_HEADING),
    2: _style("h2", fontSize=10.5, spaceBefore=13, **_HEADING),
    3: _style("h3", fontSize=9, spaceBefore=6, **_HEADING),
}
_BODY = _style("body")
_FACT = _style("fact", leftIndent=_LABEL_WIDTH, bulletColor=_MUTED)
_ITEM = _style("item", leftIndent=14, bulletIndent=2, bulletColor=_GREEN)


def render_pdf(title: str, footer: str, sections: Iterable[dict]) -> bytes:
    with _lock:
        return _render(title, footer, sections)


def _render(title: str, footer: str, sections: Iterable[dict]) -> bytes:
    _register_fonts()
    story = [_Text(title, _TITLE), *_lay_out(sections)]
    if any(flowable.is_incomplete for flowable in story):
        story.append(_Text(_MISSING_NOTE, _BODY))
    target = io.BytesIO()
    document = SimpleDocTemplate(
        target,
        pagesize=A4,
        # ReportLab adds this padding itself.
        leftMargin=_MARGIN - _PADDING,
        rightMargin=_MARGIN - _PADDING,
        topMargin=_MARGIN,
        bottomMargin=_MARGIN,
        title=title,
        author="TruSample",
    )
    document.build(story, canvasmaker=_numbered(footer))
    return target.getvalue()


class _Text(Paragraph):
    """Shows any text exactly as it is. Nothing in it counts as markup."""

    is_incomplete = False

    def __init__(self, text: str = "", style: ParagraphStyle = _BODY, *args, **options):
        # ReportLab itself calls this for the parts of a paragraph that is split.
        if isinstance(text, str) and text:
            text, self.is_incomplete = _to_markup(text)
        super().__init__(text, style, *args, **options)


def _lay_out(sections: Iterable[dict]) -> Iterator[_Text]:
    for section in sections:
        yield _Text(section["title"], _HEADINGS[section["level"]])
        for paragraph in section.get("paragraphs", ()):
            yield _Text(paragraph, _BODY)
        for fact in section.get("facts", ()):
            yield _Text(fact["value"] or "\xa0", _FACT, bulletText=fact["label"])
        for item in section.get("items", ()):
            yield _Text(item, _ITEM, bulletText="•")


def _to_markup(text: str) -> tuple[str, bool]:
    """The text for ReportLab, and whether a character could not be printed."""
    text = " ".join(unicodedata.normalize("NFC", text).split()) or "\xa0"
    parts, is_incomplete = [], False
    for kind, characters in groupby(text, _kind_of):
        run = "".join(characters)
        if kind == "missing":
            run, is_incomplete = "?" * len(run), True
        elif kind == "sub":
            run = run.translate(_LOWERED)
        elif kind == "super":
            run = run.translate(_RAISED)
        run = escape(run)
        if kind == "symbol":
            run = f'<font name="Symbol">{run}</font>'
        elif kind in ("sub", "super"):
            run = f"<{kind}>{run}</{kind}>"
        parts.append(run)
    return "".join(parts), is_incomplete


@cache
def _kind_of(character: str) -> str:
    if ord(character) in pdfmetrics.getFont(_FONT).face.charToGlyph:
        return "text"
    if character in _SYMBOLS:
        return "symbol"
    if ord(character) in _LOWERED:
        return "sub"
    return "super" if ord(character) in _RAISED else "missing"


def _register_fonts() -> None:
    known = pdfmetrics.getRegisteredFontNames()
    for name in (_FONT, _BOLD):
        if name not in known:
            pdfmetrics.registerFont(TTFont(name, f"{name}.ttf"))


def _numbered(footer: str) -> type[Canvas]:
    """A canvas that prints the footer once the number of pages is known."""

    class NumberedCanvas(Canvas):
        def __init__(self, *args, **options):
            super().__init__(*args, **options)
            self._pages: list[dict] = []

        def showPage(self) -> None:
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self) -> None:
            for number, page in enumerate(self._pages, start=1):
                self.__dict__.update(page)
                self.setFont(_FONT, 7.5)
                self.setFillColor(_MUTED)
                self.drawString(_MARGIN, 30, footer)
                self.drawRightString(
                    A4[0] - _MARGIN, 30, f"Page {number} of {len(self._pages)}"
                )
                super().showPage()
            super().save()

    return NumberedCanvas
