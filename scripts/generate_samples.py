"""Write the three sample financial PDFs used by the one-click audit.

Run from the repository root:

    python scripts/generate_samples.py
"""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "sample_docs"


def _document(title: str, paragraphs: list[str]) -> bytes:
    """Render a short A4 PDF. Sentences are kept on their own paragraphs."""
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(18, 18, 18)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(0, 8, title)
    pdf.ln(3)
    pdf.set_font("Helvetica", size=11)
    for paragraph in paragraphs:
        pdf.multi_cell(0, 6, paragraph)
        pdf.ln(2)
    return bytes(pdf.output())


def generate_samples(output_dir: Path = OUTPUT_DIR) -> list[Path]:
    """Create the contract, the Q3 invoice, and the procurement policy."""
    output_dir.mkdir(parents=True, exist_ok=True)
    documents: dict[str, tuple[str, list[str]]] = {
        "vendor_contract.pdf": (
            "Master Services Agreement",
            [
                "Between Northline Ceramics Ltd (the Client) and Hart & Field Consulting Ltd (the Supplier).",
                "Effective date: 1 April 2026. Governing law: England and Wales.",
                "The Supplier's hourly rate is £120/hr.",
                "Payment terms are Net 30 from the invoice date.",
                "The cap on travel expenses is £5,000 per engagement.",
                "Invoices must quote this agreement and must not exceed the contracted rate or the travel cap.",
                "This agreement is the master services agreement for consulting supplied during the 2026 financial year.",
            ],
        ),
        "invoice_q3.pdf": (
            "Tax invoice INV-2026-Q3-014",
            [
                "Supplier: Hart & Field Consulting Ltd. Client: Northline Ceramics Ltd.",
                "Period: 1 July 2026 to 30 September 2026.",
                "Hours worked: 180.",
                "Hourly rate billed: £145/hr.",
                "Professional fees: £26,100.",
                "Payment terms are Net 15 from the invoice date.",
                "Travel expenses: £6,800.",
                "Invoice total: £32,900.",
                "A late fee of 4% per month applies to overdue balances.",
                "Please remit to the supplier's client account. This invoice was issued on 2 October 2026.",
            ],
        ),
        "procurement_policy.pdf": (
            "Northline Ceramics Ltd Procurement Policy",
            [
                "Policy reference PROC-2026-04. Effective 1 March 2026. Owner: Finance.",
                "CFO approval is required for any single invoice over £25,000.",
                "Late fees above 2% are banned.",
                "Travel costs must stay within the cap stated in the governing contract.",
                "Suppliers must bill the contracted hourly rate and the contracted payment terms.",
                "A buyer who cannot match an invoice to the contract must return it before payment.",
            ],
        ),
    }
    written: list[Path] = []
    for filename, (title, paragraphs) in documents.items():
        path = output_dir / filename
        path.write_bytes(_document(title, paragraphs))
        written.append(path)
    return written


def main() -> None:
    paths = generate_samples()
    for path in paths:
        print(f"Wrote {path.relative_to(ROOT)} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
