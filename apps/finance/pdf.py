"""Minimal zero-dependency PDF 1.4 generator for invoices and payment receipts."""

import textwrap


def _escape_pdf_text(text):
    cleaned = str(text).encode("cp1252", errors="replace").decode("cp1252")
    return cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_lines(lines, width=85):
    wrapped = []
    for raw_line in lines:
        text = str(raw_line)
        if not text:
            wrapped.append("")
            continue
        for paragraph in text.splitlines() or [""]:
            if not paragraph:
                wrapped.append("")
            else:
                wrapped.extend(
                    textwrap.wrap(
                        paragraph,
                        width=width,
                        break_long_words=True,
                        break_on_hyphens=False,
                    )
                )
    return wrapped


def render_text_pdf(title, lines):
    """Build a valid multi-page A4 PDF document with Helvetica text (WinAnsiEncoding)."""
    page_width = 595
    page_height = 842
    margin_x = 50
    top_y = 790
    line_height = 16
    lines_per_page = 42

    wrapped_lines = _wrap_lines(lines)
    chunks = [
        wrapped_lines[i : i + lines_per_page]
        for i in range(0, len(wrapped_lines), lines_per_page)
    ] or [[]]

    objects = []

    def add_object(data):
        objects.append(data)
        return len(objects)

    catalog_id = add_object(b"")  # placeholder
    pages_id = add_object(b"")  # placeholder
    font_regular_id = add_object(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    font_bold_id = add_object(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    )

    page_ids = []
    for page_index, page_lines in enumerate(chunks):
        commands = [
            "BT",
            "/F2 16 Tf",
            f"{margin_x} {top_y} Td",
            f"({_escape_pdf_text(title)}) Tj",
            "0 -26 Td",
            "/F1 10 Tf",
        ]
        if page_index > 0:
            commands.append(f"(Page {page_index + 1}) Tj")
            commands.append(f"0 -{line_height} Td")
        for line in page_lines:
            commands.append(f"({_escape_pdf_text(line)}) Tj")
            commands.append(f"0 -{line_height} Td")
        commands.append("ET")
        stream_bytes = "\n".join(commands).encode("cp1252", errors="replace")
        content_id = add_object(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
            + stream_bytes
            + b"\nendstream"
        )
        page_id = add_object(
            (
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 {page_width} {page_height}] "
                f"/Resources << /Font << /F1 {font_regular_id} 0 R /F2 {font_bold_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("latin-1")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = (
        f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("latin-1")
    )
    objects[pages_id - 1] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")
    )

    buffer = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(buffer))
        buffer.extend(f"{obj_num} 0 obj\n".encode("latin-1"))
        buffer.extend(body)
        buffer.extend(b"\nendobj\n")

    xref_pos = len(buffer)
    buffer.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buffer.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        buffer.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))

    buffer.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("latin-1")
    )
    return bytes(buffer)
