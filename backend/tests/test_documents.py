"""Text extraction from PDF, Word and text files, and the passages endpoint."""

import hashlib
import io
import logging
import uuid
import zipfile
import zlib

import pytest
from conftest import CSV
from pypdf import PdfReader, PdfWriter
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app import rebuild_passages
from app.config import Settings
from app.database.models import DocumentPassage, ProcessingStatus, ProjectFile
from app.database.repositories import FileRepository
from app.ingestion.docx_text import extract_docx
from app.ingestion.errors import ParseError
from app.ingestion.passages import (
    MAX_PASSAGE_CHARACTERS,
    Block,
    build_passages,
    extract_txt,
)
from app.ingestion.pdf_text import extract_pdf

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SETTINGS = Settings(_env_file=None)
IMAGE = "image"


# Building documents


def make_pdf(*pages, catalog=b"", compress=False):
    """Each page is a list of (x, y, size, text[, "bold"]) items, or IMAGE."""
    objects = [b"", b""]  # catalog and page tree, filled in at the end
    objects += [
        b"<</Type/Font/Subtype/Type1/BaseFont/%s/Encoding/WinAnsiEncoding>>" % name
        for name in (b"Helvetica", b"Helvetica-Bold")
    ]
    objects.append(
        b"<</Type/XObject/Subtype/Image/Width 1/Height 1/ColorSpace/DeviceGray"
        b"/BitsPerComponent 8/Length 1>>stream\n0\nendstream"
    )
    kids = []
    for items in pages:
        content, images = b"", b""
        for item in items:
            if item == IMAGE:
                content += b"q 600 0 0 700 0 0 cm /I Do Q\n"
                images = b"/XObject<</I 5 0 R>>"
                continue
            x, y, size, text, *bold = item
            content += b"BT /F%d %d Tf %d %d Td (%s) Tj ET\n" % (
                2 if bold else 1,
                size,
                x,
                y,
                text.encode("cp1252"),
            )
        extra = b""
        if compress:
            content, extra = zlib.compress(content), b"/Filter/FlateDecode"
        objects.append(
            b"<</Length %d%s>>stream\n%s\nendstream" % (len(content), extra, content)
        )
        objects.append(
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents %d 0 R"
            b"/Resources<</Font<</F1 3 0 R/F2 4 0 R>>%s>>>>" % (len(objects), images)
        )
        kids.append(b"%d 0 R" % len(objects))
    objects[0] = b"<</Type/Catalog/Pages 2 0 R%s>>" % catalog
    objects[1] = b"<</Type/Pages/Kids[%s]/Count %d>>" % (b" ".join(kids), len(kids))

    data, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return data + (
        b"xref\n0 %d\n0000000000 65535 f \n%strailer<</Size %d/Root 1 0 R>>\n"
        b"startxref\n%d\n%%%%EOF"
        % (len(objects) + 1, table, len(objects) + 1, len(data))
    )


def lines(*texts, top=700):
    return [(50, top - 14 * i, 10, text) for i, text in enumerate(texts)]


def encrypt(pdf, user_password, algorithm):
    writer = PdfWriter(clone_from=io.BytesIO(pdf))
    writer.encrypt(user_password, "owner-password", algorithm=algorithm)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
M = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
STYLES = f"""<w:styles {W}>
<w:style w:styleId="H1"><w:name w:val="heading 1"/></w:style>
<w:style w:styleId="Mine"><w:name w:val="My Title"/><w:basedOn w:val="H1"/></w:style>
<w:style w:styleId="Lvl"><w:name w:val="Lab"/><w:pPr><w:outlineLvl w:val="2"/></w:pPr>
</w:style><w:style w:styleId="Body"><w:name w:val="Normal"/></w:style></w:styles>"""


def run(text, properties=""):
    return (
        f'<w:r><w:rPr>{properties}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'
    )


def para(content, style=None):
    content = content if content.startswith("<") else run(content)
    properties = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{properties}{content}</w:p>"


def make_docx(body, main="word/document.xml", prefix="", media=False, **parts):
    """``parts`` are related files, such as ``footnotes`` or ``header``."""

    def relationships(links):
        return "<Relationships>%s</Relationships>" % "".join(
            f'<Relationship Id="r{i}" Type="{REL}/{kind}" Target="{target}"/>'
            for i, (kind, target) in enumerate(links)
        )

    parts = {"styles": STYLES, **parts}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("_rels/.rels", relationships([("officeDocument", main)]))
        archive.writestr(
            main,
            f"{prefix}<w:document {W} {M} {MC}><w:body>{body}</w:body></w:document>",
        )
        archive.writestr(
            f"word/_rels/{main.split('/')[1]}.rels",
            relationships([(kind, f"{kind}.xml") for kind in parts]),
        )
        for kind, xml in parts.items():
            archive.writestr(f"word/{kind}.xml", xml)
        if media:
            archive.writestr("word/media/image1.png", b"x")
    return buffer.getvalue()


# Reading results


def pdf(*pages, settings=SETTINGS, **options):
    return extract_pdf(io.BytesIO(make_pdf(*pages, **options)), settings)


def docx(body, settings=SETTINGS, **options):
    return extract_docx(io.BytesIO(make_docx(body, **options)), settings)


def txt(text, settings=SETTINGS):
    return extract_txt(io.BytesIO(text.encode()), settings)


def text_of(document):
    return "".join(p.text for p in document.passages)


def codes(document):
    return [issue.code for issue in document.issues]


def failure(extract, *args, **kwargs):
    with pytest.raises(ParseError) as error:
        extract(*args, **kwargs)
    return error.value.code


def upload_one(env, name, data, mime):
    response = env.upload((name, data, mime))
    assert response.status_code == 201, response.json()
    return response.json()["accepted"][0]


def get_passages(env, file_id, project=None, **params):
    project = project or env.project_id
    return env.client.get(
        f"/api/projects/{project}/files/{file_id}/passages", params=params
    )


def saved_passages(env, file_id):
    with env.app.state.session_factory() as session:
        return [
            (p.file_version, p.position, p.page, p.line, p.section, p.text)
            for p in session.scalars(
                select(DocumentPassage)
                .where(DocumentPassage.file_id == uuid.UUID(file_id))
                .order_by(DocumentPassage.position)
            )
        ]


# Passages


def test_long_text_is_split_without_losing_anything():
    blocks = [
        Block("Methods\n", is_heading=True),
        *(Block(f"Sentence number {n} of the text.\n") for n in range(400)),
        Block("word " * 1000 + "\n"),  # one very long paragraph
        Block("x" * 4500 + "\n"),  # without any space to split at
        Block("\n \n"),
    ]
    passages, section = build_passages(blocks)

    assert "".join(p.text for p in passages) == "".join(b.text for b in blocks)
    assert all(len(p.text) <= MAX_PASSAGE_CHARACTERS + 3 for p in passages)
    assert {p.section for p in passages} == {"Methods"} == {section}


def test_large_table_is_split_between_rows_only():
    row = "a" * 700 + "\t" + "b" * 700 + "\n"
    passages, _ = build_passages(
        [Block("Before\n"), Block(row * 3, is_table=True), Block("After\n")]
    )
    assert [p.text for p in passages] == ["Before\n", row, row, row, "After\n"]


# PDF


def test_pdf_records_pdf_pages_not_printed_ones():
    document = pdf(
        lines("Plants were grown indoors.", "Page 21"),
        lines("They were watered daily.", "Page 22"),
        catalog=b"/PageLabels<</Nums[0<</S/D/St 21>>]>>",
    )
    assert [(p.page, p.text.splitlines()[0]) for p in document.passages] == [
        (1, "Plants were grown indoors."),
        (2, "They were watered daily."),
    ]
    assert document.summary()["page_count"] == 2
    assert document.issues == []


def test_pdf_headings_continue_over_pages():
    document = pdf(
        [
            (50, 750, 9, "Plant Journal 12"),
            (50, 720, 16, "Effects of light on growth"),
            (50, 680, 10, "2. Methods", "bold"),
            *lines("Thirty plants were grown for six weeks.", top=660),
            (50, 640, 10, "Group", "bold"),
            (50, 626, 10, "Control plants had no added light."),
        ],
        [(50, 750, 9, "Plant Journal 13"), *lines("Height was measured daily.")],
        lines("References", "1. Smith J. Plants. 2020."),
    )
    assert [(p.page, p.section) for p in document.passages] == [
        (1, None),
        (1, "2. Methods"),  # headings in a row start one passage
        (2, "2. Methods"),
        (3, "References"),
    ]


def test_repeated_page_header_is_kept_but_is_not_a_heading():
    def page(number, text):
        return [(50, 760, 14, f"Plant Journal, page {number}"), *lines(text)]

    document = pdf(
        page(1, "Plants were grown indoors in pots."),
        page(2, "They were watered once every day."),
    )
    assert {p.section for p in document.passages} == {None}
    assert text_of(document).count("Plant Journal") == 2


def test_pdf_powers_are_not_read_as_plain_numbers():
    document = pdf(
        [
            (50, 700, 10, "Density was 10"),
            (116, 704, 6, "3"),
            (122, 700, 10, "cells and SO"),
            (180, 697, 6, "4"),
            (184, 704, 6, "2-"),
            (190, 700, 10, "was added"),
        ]
    )
    text = text_of(document)
    assert "10^3" in text
    assert "103" not in text
    assert "4^2-" in text


def test_scanned_pdf_fails_and_mixed_pdf_is_flagged():
    assert failure(pdf, [IMAGE], [IMAGE]) == "scanned_document"

    long_line = "Plants were grown indoors for six weeks. " * 4
    document = pdf(
        lines(long_line), [IMAGE], [IMAGE, (50, 20, 8, "Downloaded copy")], []
    )
    pages = {issue.code: issue.pages for issue in document.issues}
    assert pages == {"pages_without_text": [2, 4], "pages_mostly_images": [3]}


def test_blank_pdf_is_empty_not_scanned():
    assert failure(pdf, [], []) == "empty_document"


@pytest.mark.parametrize("algorithm", ["RC4-128", "AES-256"])
def test_password_protected_pdf(algorithm):
    original = make_pdf(lines("Plants were grown."))
    locked = io.BytesIO(encrypt(original, "secret", algorithm))
    assert failure(extract_pdf, locked, SETTINGS) == "password_protected"

    # Protected against editing only: it opens without a password.
    readable = io.BytesIO(encrypt(original, "", algorithm))
    assert "Plants were grown." in text_of(extract_pdf(readable, SETTINGS))


def test_cut_off_page_content_is_flagged():
    data = make_pdf(
        lines("The first page is fine."),
        lines(*(f"Plant {n} was {n * 7919 % 100} cm tall." for n in range(40))),
        compress=True,
    )
    # Damage the second page's compressed text, keeping the file's length.
    start = data.rindex(b"stream\n", 0, data.rindex(b"endstream")) + 7
    end = data.rindex(b"\nendstream")
    middle = (start + end) // 2
    damaged = data[:middle] + b"\x00" * (end - middle) + data[end:]

    document = extract_pdf(io.BytesIO(damaged), SETTINGS)
    pages = {issue.code: issue.pages for issue in document.issues}
    assert pages.get("partly_unreadable_pages") == [2]


def test_shortened_content_stream_is_flagged():
    """Decompressing this gives part of the text and no error at all."""
    compressor = zlib.compressobj()
    start = compressor.compress(b"BT /F1 10 Tf 50 700 Td (Plants were grown.) Tj ET\n")
    start += compressor.flush(zlib.Z_SYNC_FLUSH)  # the rest never arrives
    writer = PdfWriter(clone_from=io.BytesIO(make_pdf(lines("x"), compress=True)))
    contents = writer.pages[0]["/Contents"].get_object()
    contents._data = start
    buffer = io.BytesIO()
    writer.write(buffer)
    document = extract_pdf(buffer, SETTINGS)
    assert text_of(document).strip() == "Plants were grown."
    assert codes(document) == ["partly_unreadable_pages"]


def test_missing_pages_are_flagged():
    data = make_pdf(lines("Plants were grown.")).replace(b"/Count 1", b"/Count 9")
    assert codes(extract_pdf(io.BytesIO(data), SETTINGS)) == ["file_may_be_incomplete"]

    # A later revision was cut off, so only the earlier one can be read.
    cut_off = make_pdf(lines("Plants were grown.")) + b"\n" + b"9 0 obj <<>>\n" * 200
    document = extract_pdf(io.BytesIO(cut_off), SETTINGS)
    assert codes(document) == ["file_may_be_incomplete"]


def test_page_that_cannot_be_read_is_flagged(monkeypatch):
    from app.ingestion import pdf_text

    original, calls = pdf_text._read_page, []

    def read(page):
        calls.append(page)
        if len(calls) == 2:
            raise RuntimeError("secret text")
        return original(page)

    monkeypatch.setattr(pdf_text, "_read_page", read)
    document = pdf(lines("One."), lines("Two."), lines("Three."))
    assert [(i.code, i.pages) for i in document.issues] == [("unreadable_pages", [2])]
    assert [p.page for p in document.passages] == [1, 3]


def test_pdf_form_fields_are_flagged():
    document = pdf(lines("Name:"), catalog=b"/AcroForm<</Fields[3 0 R]>>")
    assert codes(document) == ["form_fields_not_read"]


def test_two_column_text_is_read_in_stored_order():
    """Documents a known limitation: columns stored line by line are mixed."""
    left, right = ["Thirty plants", "were grown"], ["Soil pH was", "kept at 6.5"]
    items = [
        item
        for i in range(2)
        for item in ((50, 700 - 14 * i, 10, left[i]), (320, 700 - 14 * i, 10, right[i]))
    ]
    document = pdf(items)
    words = " ".join(text_of(document).split())
    assert words == "Thirty plants Soil pH was were grown kept at 6.5"


# Word


def test_docx_headings_paragraphs_and_tables():
    table = "<w:tbl>%s</w:tbl>" % "".join(
        "<w:tr>%s</w:tr>" % "".join(f"<w:tc>{para(cell)}</w:tc>" for cell in row)
        for row in (["Group", "n"], ["Control", "15"])
    )
    document = docx(
        para("Plant study", "Mine")
        + para("Thirty plants were grown.")
        + para("Methods", "H1")
        + para("Height was measured.", "Body")
        + table
        + para("Sampling", "Lvl")
        + para("Every day.")
    )
    assert [(p.section, p.text) for p in document.passages] == [
        ("Plant study", "Plant study\nThirty plants were grown.\n"),
        ("Methods", "Methods\nHeight was measured.\n"),
        ("Methods", "Group\tn\nControl\t15\n"),
        ("Sampling", "Sampling\nEvery day.\n"),
    ]
    assert all(p.page is None for p in document.passages)  # Word has no fixed pages
    assert document.issues == []


def test_docx_merged_cells_keep_columns_aligned():
    wide = f'<w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>{para("Both")}</w:tc>'
    row = f"<w:tr>{wide}<w:tc>{para('n')}</w:tc></w:tr>"
    assert text_of(docx(f"<w:tbl>{row}</w:tbl>")) == "Both\t\tn\n"


def test_docx_tracked_changes():
    document = docx(
        para(
            run("Sample size was ")
            + "<w:del><w:r><w:delText>20</w:delText></w:r></w:del>"
            + f"<w:ins>{run('30')}</w:ins>"
            + run(" plants.")
        )
    )
    assert text_of(document) == "Sample size was 30 plants.\n"
    assert codes(document) == ["tracked_changes"]


def test_docx_powers_content_controls_breaks_and_text_boxes():
    raised = '<w:vertAlign w:val="superscript"/>'
    box = f"<w:txbxContent>{para('In a box')}</w:txbxContent>"
    document = docx(
        para(run("10") + run("-", raised) + run("3", raised) + run(" cells"))
        + f"<w:sdt><w:sdtContent>{para('In a control')}</w:sdtContent></w:sdt>"
        + para("<w:r><w:t>a</w:t><w:tab/><w:t>b</w:t><w:br/><w:t>c</w:t></w:r>")
        + para(
            run("Beside") + f"<w:r><mc:AlternateContent><mc:Choice>{box}</mc:Choice>"
            f"<mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r>"
        )
    )
    assert text_of(document) == (
        "10^-3 cells\nIn a control\na\tb\nc\nBeside\nIn a box\n"
    )


def test_docx_notes_are_linked_to_their_place():
    notes = "".join(
        f'<w:footnote w:id="{i}">{para(text)}</w:footnote>'
        for i, text in ((0, "separator"), (7, "Except plant 4."))
    )
    document = docx(
        para(run("All survived.") + '<w:r><w:footnoteReference w:id="7"/></w:r>'),
        footnotes=f"<w:footnotes {W}>{notes}</w:footnotes>",
    )
    assert [(p.section, p.text) for p in document.passages] == [
        (None, "All survived.[footnote 1]\n"),
        ("Footnotes", "Footnotes\n[footnote 1] Except plant 4.\n"),
    ]


def test_docx_content_that_is_not_read_is_flagged():
    document = docx(
        para(run("Growth is ") + "<m:oMath><m:r><m:t>a+b</m:t></m:r></m:oMath>")
        + para('<w:r><w:sym w:font="Symbol" w:char="F06D"/></w:r>')
        + "<w:altChunk/>",
        header=f"<w:hdr {W}>{para('Draft 2')}</w:hdr>",
        comments=f"<w:comments {W}>{para('Check this')}</w:comments>",
    )
    assert "Growth is [equation]" in text_of(document)
    assert codes(document) == [
        "equations_not_read",
        "headers_footers_not_read",
        "comments_not_read",
        "embedded_content_not_read",
        "unreadable_characters",
    ]


def test_docx_with_unusual_main_part_and_strict_namespace():
    body = para("Plants were grown.")
    assert text_of(docx(body, main="word/document2.xml")) == "Plants were grown.\n"

    strict = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(make_docx(body))) as source,
        zipfile.ZipFile(strict, "w") as target,
    ):
        for name in source.namelist():
            data = source.read(name).replace(
                b"http://schemas.openxmlformats.org/wordprocessingml/2006/main",
                b"http://purl.oclc.org/ooxml/wordprocessingml/main",
            )
            target.writestr(name, data)
    assert text_of(extract_docx(strict, SETTINGS)) == "Plants were grown.\n"


def test_empty_and_image_only_docx():
    assert failure(docx, para(" ")) == "empty_document"
    assert failure(docx, para(" "), media=True) == "scanned_document"


def test_malicious_docx_xml_is_blocked(env):
    attack = make_docx(para("&e;"), prefix='<!DOCTYPE x [<!ENTITY e "boom">]>')
    record = upload_one(env, "a.docx", attack, DOCX_MIME)
    assert record["processing_status"] == "failed"
    assert record["processing_error_code"] == "file_unreadable"


# Plain text


def test_txt_lines_and_headings():
    document = txt("Methods\r\nPlants were grown.\r\n\r\nResults\r\nThey grew.")
    assert [(p.line, p.section, p.text) for p in document.passages] == [
        (1, "Methods", "Methods\r\nPlants were grown.\r\n\r\n"),
        (4, "Results", "Results\r\nThey grew."),
    ]
    assert failure(txt, " \n\t\n") == "empty_document"


# Limits


def test_documents_over_a_limit_are_refused_whole():
    small = Settings(_env_file=None, max_document_characters=20, max_document_pages=1)
    exact = "x" * 20
    assert text_of(txt(exact, small)) == exact
    assert failure(txt, exact + "x", small) == "document_too_large"
    assert failure(docx, para(exact), settings=small) == "document_too_large"
    assert failure(pdf, lines(exact + "x"), settings=small) == "document_too_large"
    assert failure(pdf, lines("a"), lines("b"), settings=small) == "document_too_large"


# Uploads


def documents():
    """name -> (bytes, MIME type, expected status, expected error code)"""
    good = lines("Plants were grown.")
    return {
        "good.pdf": (make_pdf(good), PDF_MIME, "completed", None),
        "good.docx": (make_docx(para("Grown.")), DOCX_MIME, "completed", None),
        "good.txt": (b"Plants were grown.", "text/plain", "completed", None),
        "scan.pdf": (make_pdf([IMAGE]), PDF_MIME, "failed", "scanned_document"),
        "blank.pdf": (make_pdf([]), PDF_MIME, "failed", "empty_document"),
        "blank.docx": (make_docx(para(" ")), DOCX_MIME, "failed", "empty_document"),
        "locked.pdf": (
            encrypt(make_pdf(good), "secret", "AES-256"),
            PDF_MIME,
            "failed",
            "password_protected",
        ),
        "broken.pdf": (b"%PDF-1.7 rubbish", PDF_MIME, "failed", "file_unreadable"),
    }


@pytest.mark.parametrize("name", documents())
def test_upload_result_and_original_is_unchanged(env, name):
    data, mime, status, code = documents()[name]
    record = upload_one(env, name, data, mime)
    assert (record["processing_status"], record["processing_error_code"]) == (
        status,
        code,
    )

    def check_original():
        [stored] = env.stored_files()
        assert stored.read_bytes() == data
        assert record["sha256"] == hashlib.sha256(data).hexdigest()

    check_original()
    response = get_passages(env, record["id"])
    assert response.status_code == 200
    body = response.json()
    assert body["processing_error_code"] == code
    assert bool(body["passages"]) == (status == "completed")

    before = saved_passages(env, record["id"])
    rebuilt = rebuild_passages.main([record["id"]], env.settings)
    assert rebuilt == (0 if status == "completed" else 1)
    assert saved_passages(env, record["id"]) == before
    check_original()


@pytest.mark.parametrize(
    "name, data, mime",
    [
        ("a.pdf", b"not a pdf", PDF_MIME),
        ("a.docx", b"\xd0\xcf\x11\xe0 encrypted by Word", DOCX_MIME),
    ],
)
def test_wrong_content_is_rejected_at_upload(env, name, data, mime):
    response = env.upload((name, data, mime))
    assert response.status_code == 422
    assert response.json()["rejected"][0]["error"]["code"] == "invalid_signature"
    assert env.stored_files() == []


def test_xlsx_renamed_to_docx_is_rejected(env, xlsx_bytes):
    response = env.upload(("a.docx", xlsx_bytes, DOCX_MIME))
    assert response.json()["rejected"][0]["error"]["code"] == "invalid_signature"


def test_each_version_has_its_own_passages(env):
    ids = [
        upload_one(env, "notes.txt", text, "text/plain")["id"]
        for text in (b"First draft.", b"Second draft.")
    ]
    assert [saved_passages(env, i) for i in ids] == [
        [(1, 1, None, 1, None, "First draft.")],
        [(2, 1, None, 1, None, "Second draft.")],
    ]


def test_passages_that_cannot_be_saved_leave_a_failed_record(env, monkeypatch):
    def fail(*_args, **_kwargs):
        raise OperationalError("insert", {"text": "secret"}, Exception("down"))

    monkeypatch.setattr(FileRepository, "save_with_passages", fail)
    record = upload_one(env, "a.txt", b"Plants were grown.", "text/plain")
    assert record["processing_status"] == "failed"
    assert record["parse_summary"] is None
    assert "secret" not in str(record)


def test_failed_save_undoes_the_whole_change(env, monkeypatch):
    record = upload_one(env, "a.txt", b"Plants were grown.", "text/plain")
    before = saved_passages(env, record["id"])
    with env.app.state.session_factory() as session:
        file = session.get(ProjectFile, uuid.UUID(record["id"]))
        with pytest.raises(Exception):
            FileRepository(session).save_with_passages(
                file, [{"page": None, "line": 1, "section": None, "text": None}]
            )
    assert saved_passages(env, record["id"]) == before


def test_document_text_is_never_logged(env):
    # Not caplog, which also sees loggers that write nothing in real use.
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    logging.getLogger().addHandler(handler)
    broken = make_pdf(lines("Confidential plants")).replace(b"xref\n0", b"xrex\n0")
    upload_one(env, "secret-name.pdf", broken, PDF_MIME)
    upload_one(env, "secret-name.txt", b"Confidential plants", "text/plain")
    logging.getLogger().removeHandler(handler)
    messages = [r.getMessage() for r in records]
    assert any("Parsing failed" in m for m in messages)
    assert not any("onfidential" in m or "secret-name" in m for m in messages)
    assert not any(r.name.startswith("pypdf") for r in records)


# Passages endpoint


def test_passages_endpoint(env):
    data = make_pdf(*(lines(f"Page text {n}.") for n in range(5)), [IMAGE])
    record = upload_one(env, "a.pdf", data, PDF_MIME)
    body = get_passages(env, record["id"], limit=2, offset=1).json()

    assert body["total"] == 5
    assert [(p["position"], p["page"]) for p in body["passages"]] == [(2, 2), (3, 3)]
    assert set(body["passages"][0]) == {
        "id",
        "position",
        "page",
        "line",
        "section",
        "text",
    }
    assert body["file_version"] == 1
    assert body["extraction_version"] == 1
    assert [(i["code"], i["pages"]) for i in body["issues"]] == [
        ("pages_without_text", [6])
    ]
    assert "storage" not in str(body)
    assert get_passages(env, record["id"], limit=0).status_code == 422
    assert get_passages(env, record["id"], limit=201).status_code == 422


def test_passages_endpoint_access(env, other_project):
    record = upload_one(env, "a.txt", b"Plants were grown.", "text/plain")
    url = f"/api/projects/{env.project_id}/files/{record['id']}/passages"
    assert env.client.get(url, headers={"X-User-Id": "mallory"}).status_code == 403

    for response in (
        get_passages(env, record["id"], project=other_project),
        get_passages(env, uuid.uuid4()),
    ):
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "file_not_found"
    for method in ("post", "put", "patch", "delete"):
        assert getattr(env.client, method)(url).status_code == 405


def test_data_files_have_no_passages(env):
    record = upload_one(env, "a.csv", CSV, "text/csv")
    response = get_passages(env, record["id"])
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "not_a_document"


# Rebuilding


def test_rebuild_adds_passages_to_older_text_files(env, capsys):
    record = upload_one(env, "a.txt", b"Plants were grown.", "text/plain")
    upload_one(env, "a.csv", CSV, "text/csv")
    before = saved_passages(env, record["id"])
    with env.app.state.session_factory() as session:
        # As left by the version before passages existed.
        session.query(DocumentPassage).delete()
        file = session.get(ProjectFile, uuid.UUID(record["id"]))
        file.parse_summary = {"encoding": "utf-8-sig", "character_count": 18}
        session.commit()
    assert get_passages(env, record["id"]).json()["extraction_version"] is None

    assert rebuild_passages.main([], env.settings) == 0
    assert saved_passages(env, record["id"]) == before
    assert get_passages(env, record["id"]).json()["extraction_version"] == 1
    assert "1 rebuilt, 0 failed" in capsys.readouterr().out


def test_failed_rebuild_keeps_existing_passages(env):
    record = upload_one(env, "a.txt", b"Plants were grown.", "text/plain")
    before = saved_passages(env, record["id"])

    tiny = env.settings.model_copy(update={"max_document_characters": 5})
    assert rebuild_passages.main([record["id"]], tiny) == 1

    [stored] = env.stored_files()  # this test's own temporary copy
    stored.chmod(0o600)
    stored.write_bytes(b"Altered.")
    assert rebuild_passages.main([record["id"]], env.settings) == 1

    assert saved_passages(env, record["id"]) == before
    assert env.records()[0].processing_status is ProcessingStatus.COMPLETED


def test_generated_pdfs_are_valid():
    """Guards the helper above, which the other tests rely on."""
    reader = PdfReader(io.BytesIO(make_pdf(lines("a"), [IMAGE])), strict=True)
    assert len(reader.pages) == 2
