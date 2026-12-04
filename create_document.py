import time
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from datetime import datetime



class DocumentService:

    def create_email_preview(self, recipient: str, subject: str, body: str) -> str:
        """
        Create a Word document containing an email preview.

        Args:
            recipient: Email recipient
            subject: Email subject
            body: Email body

        Returns:
            Generated document path
        """

        try:
            doc = Document()

            # Document title
            heading = doc.add_heading("Email Preview", level=1)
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

            # Save document
            file_name = "email_preview_" + str(time.time()) + ".docx"
            doc.save(file_name)

            return file_name

        except Exception as e:
            raise RuntimeError(f"Document creation failed: {str(e)}")
