import time
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import RGBColor

ROOT = Path(__file__).resolve().parent
DRAFTS_DIR = ROOT / "drafts"   # saved drafts (git-ignored)


class DocumentService:

    def create_email_preview(self, recipient: str, subject: str, body: str) -> str:
        """
        Create a Word document containing an email preview (saved in the project folder).

        Returns:
            Generated document path
        """
        return self._save("Email Preview", recipient, subject, body,
                          ROOT / f"email_preview_{time.time()}.docx")

    def save_draft(self, recipient: str, subject: str, body: str) -> str:
        """
        Save an email draft as a Word document in the drafts folder.

        Returns:
            Generated document path
        """
        DRAFTS_DIR.mkdir(exist_ok=True)
        name = f"draft_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.docx"
        return self._save("Email Draft", recipient or "(not set yet)", subject, body, DRAFTS_DIR / name)

    def _save(self, title: str, recipient: str, subject: str, body: str, path: Path) -> str:
        try:
            doc = Document()

            # Document title
            heading = doc.add_heading(title, level=1)
            heading.alignment = WD_ALIGN_PARAGRAPH.CENTER

            # Email details
            table = doc.add_table(rows=0, cols=2)
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER

            email_details = [
                ("To", recipient),
                ("Subject", subject),
                ("Body", body)
            ]

            for key, value in email_details:
                cells = table.add_row().cells
                cells[0].text = key
                cells[1].text = value

                # Format labels
                for run in cells[0].paragraphs[0].runs:
                    run.bold = True
                    run.font.color.rgb = RGBColor(31, 78, 121)

            # Generated timestamp
            doc.add_paragraph()
            timestamp = doc.add_paragraph(
                f"Generated on: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}"
            )
            timestamp.alignment = WD_ALIGN_PARAGRAPH.RIGHT

            # Save document (absolute path: the same folder whichever directory you start the app from)
            doc.save(path)
            return str(path)

        except Exception as e:
            raise RuntimeError(f"Document creation failed: {str(e)}")
