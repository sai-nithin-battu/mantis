"""Extract plain text from uploaded PDF documents with PyMuPDF."""

import warnings
from typing import Any

# The product standard is ``import fitz``. Newer PyMuPDF releases warn that
# this module name is deprecated; the API itself remains the one we call.
warnings.filterwarnings(
    "ignore",
    message=r"The `fitz` API is deprecated",
    category=FutureWarning,
)
import fitz  # noqa: E402


def extract_pages_from_pdf(file_bytes: bytes, filename: str) -> list[dict[str, Any]]:
    """Return one text record for each page of a PDF.

    Each record has the shape
    ``{"document_name": filename, "page_number": int, "text": str}``.
    Page numbers are 1-indexed.

    Args:
        file_bytes: Raw bytes of the uploaded PDF.
        filename: Document name copied onto every page record.

    Returns:
        Page records in document order.

    Raises:
        ValueError: The file is empty, encrypted, or not a readable PDF.
    """
    if not file_bytes or not file_bytes.strip(b"\x00 \t\r\n"):
        raise ValueError(f"'{filename}' is empty and cannot be analysed.")

    document: fitz.Document | None = None
    try:
        try:
            document = fitz.open(stream=file_bytes, filetype="pdf")
        except Exception as exc:
            raise ValueError(
                f"'{filename}' is corrupt or is not a valid PDF."
            ) from exc

        if document.needs_pass:
            raise ValueError(
                f"'{filename}' is encrypted and cannot be analysed."
            )
        if document.page_count < 1:
            raise ValueError(f"'{filename}' contains no pages to analyse.")

        pages: list[dict[str, Any]] = []
        for index in range(document.page_count):
            page = document.load_page(index)
            extracted = page.get_text("text")
            pages.append(
                {
                    "document_name": filename,
                    "page_number": index + 1,
                    "text": extracted if isinstance(extracted, str) else "",
                }
            )
        return pages
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(
            f"'{filename}' is corrupt and its pages could not be read."
        ) from exc
    finally:
        if document is not None:
            document.close()
