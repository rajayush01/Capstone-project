"""Generate the fictional sample complaint documents in data/ (PDF, DOCX, TXT).

Run:  python scripts/generate_sample_data.py
Requires: reportlab, python-docx (see requirements-dev.txt)
"""
from pathlib import Path

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

DATA = Path(__file__).resolve().parent.parent / "data"
DATA.mkdir(exist_ok=True)
styles = getSampleStyleSheet()


def make_pdf(name: str, title: str, lines: list) -> None:
    doc = SimpleDocTemplate(str(DATA / name), pagesize=A4)
    story = [Paragraph(title, styles["Title"]), Spacer(1, 12)]
    for line in lines:
        story += [Paragraph(line, styles["Normal"]), Spacer(1, 6)]
    doc.build(story)


# 001 - delivery delay, resolved (PDF, structured form)
make_pdf("complaint_001.pdf", "NovaTech Retail - Customer Complaint Form", [
    "Case ID: CMP-1001 &nbsp;&nbsp; Date received: 04 Nov 2026",
    "Customer Name: Priya Sharma",
    "Email: priya.sharma@example.com",
    "Phone: +91 98765 43210",
    "Product/Service: NovaBook Air 14 laptop (Order NR-88213)",
    "Complaint Details: The laptop was ordered on 20 Oct 2026 with delivery promised by 27 Oct. "
    "It arrived on 3 Nov, seven days late. The customer says she missed a work deadline because of the delay.",
    "Resolution: Agent apologised and refunded the shipping charge of Rs 499 to the original payment method on 5 Nov.",
    "Escalation: Not required.",
    "Supporting Documents: Order confirmation and courier tracking screenshot attached.",
    "Status: Resolved. Customer confirmed the refund by phone.",
])

# 002 - billing double charge, escalated, unresolved (PDF)
make_pdf("complaint_002.pdf", "NovaTech Retail - Customer Complaint Form", [
    "Case ID: CMP-1002 &nbsp;&nbsp; Date received: 13 Nov 2026",
    "Customer Name: Rahul Verma",
    "Email: rahul.verma@example.com",
    "Phone: +91 91234 56780",
    "Product/Service: NovaCare annual protection plan",
    "Complaint Details: The customer was charged Rs 2,999 twice for the same plan on 12 Nov 2026. "
    "He is frustrated that the money is still not back in his account.",
    "Resolution: Support attempted a refund on 13 Nov but the payment gateway returned an error. No refund completed yet.",
    "Escalation: Escalated to the Finance Operations team on 14 Nov. Finance has not yet confirmed a refund date.",
    "Supporting Documents: Two bank SMS screenshots attached by customer.",
    "Status: Escalated, awaiting Finance response.",
])

# 003 - phone only, no email, broadband outage (TXT, free-form)
(DATA / "complaint_003.txt").write_text(
    """Subject: Internet keeps dropping!!

Hello,
My name is Anita Desai. For the last 3 days my NovaConnect broadband goes down every evening
for 2-3 hours. I work from home and this is affecting my job. I have restarted the router many
times. Please fix this soon. You can reach me on 90000 11122 (I do not use email much).

--- Support notes ---
Agent confirmed the complaint on 15 Nov. A technician visit was booked for 18 Nov.
Outcome of the visit is not recorded yet. No photos or documents provided.
Status: in progress
""", encoding="utf-8")

# 004 - damaged product, resolved + closed (DOCX with a table)
d = Document()
d.add_heading("NovaTech Retail - Complaint Record", level=1)
table = d.add_table(rows=0, cols=2)
table.style = "Table Grid"
for k, v in [
    ("Case ID", "CMP-1004"),
    ("Customer Name", "Mohammed Iqbal"),
    ("Email", "m.iqbal@example.com"),
    ("Phone", "+91 99887 76655"),
    ("Product/Service", "NovaSound Pro Bluetooth speaker"),
]:
    row = table.add_row().cells
    row[0].text, row[1].text = k, v
d.add_paragraph()
d.add_paragraph("Complaint Details: The speaker arrived with a cracked casing and the left channel produces no sound. "
                "The customer reported it within two days of delivery.")
d.add_paragraph("Resolution: A replacement unit was dispatched on 10 Nov and delivered on 13 Nov. "
                "The damaged unit was collected by the courier.")
d.add_paragraph("Escalation: None required.")
d.add_paragraph("Supporting Documents: Three photos of the damaged speaker attached.")
d.add_paragraph("Status: Closed. Customer confirmed the replacement works well.")
d.save(DATA / "complaint_004.docx")

# 005 - NOT a complaint: positive feedback + warranty question (TXT)
(DATA / "complaint_005.txt").write_text(
    """Customer Name: Sneha Kulkarni
Email: sneha.k@example.com

Hi team,
I just wanted to share some positive feedback. My NovaBook Air arrived quickly and the
packaging was lovely. The support chat helped me set it up in minutes - thank you!
One question: can I extend the warranty to three years, and how much would that cost?

Regards,
Sneha
""", encoding="utf-8")

# 006 - messy agent call notes, escalation demanded (PDF, unstructured)
make_pdf("complaint_006.pdf", "call notes - 17/11", [
    "caller - Mr. Fernandes (no email given). ph: 98 2222 3333",
    "app crashes at checkout, 'third time this week' he says. lost his cart each time",
    "very angry. wants to speak to a MANAGER, says will cancel account otherwise",
    "tried clearing cache - didnt help. nothing else done yet",
    "agent said someone will call back?? not logged anywhere",
])

# 007 - deliberately corrupt PDF to demonstrate file-level error handling
(DATA / "complaint_007_corrupt.pdf").write_bytes(b"%PDF-1.4\nthis file is intentionally corrupted for the error-handling demo")

print("Sample data written to", DATA)
for p in sorted(DATA.iterdir()):
    print(" -", p.name)
