import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from typing import List, Dict, Any, Optional
import logging
import os
from pathlib import Path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class EmailService:
    def __init__(self, config: Dict[str, Any]):
        self.smtp_host = config.get("smtp_host", "smtp.gmail.com")
        self.smtp_port = config.get("smtp_port", 587)
        self.use_tls = config.get("use_tls", True)
        self.sender_email = config.get("sender_email", "")
        self.sender_password = config.get("sender_password", "")
        self.recipient_emails = config.get("recipient_emails", [])
        self.subject_template = config.get("subject_template", "物流异常周报 - {date}")

        logger.info(f"EmailService initialized with host: {self.smtp_host}")

    def send_report_email(
        self,
        markdown_content: str,
        attachment_paths: List[str],
        date_str: Optional[str] = None
    ) -> Dict[str, Any]:
        if date_str is None:
            from datetime import datetime
            date_str = datetime.now().strftime("%Y-%m-%d")

        subject = self.subject_template.format(date=date_str)

        message = MIMEMultipart("alternative")
        message["Subject"] = subject
        message["From"] = self.sender_email
        message["To"] = ", ".join(self.recipient_emails)

        html_content = self._convert_markdown_to_html(markdown_content)
        message.attach(MIMEText(html_content, "html", "utf-8"))

        for attachment_path in attachment_paths:
            if os.path.exists(attachment_path):
                self._attach_file(message, attachment_path)

        try:
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                if self.use_tls:
                    server.starttls()

                if self.sender_password:
                    server.login(self.sender_email, self.sender_password)

                server.sendmail(
                    self.sender_email,
                    self.recipient_emails,
                    message.as_string()
                )

            logger.info(f"Email sent successfully to {len(self.recipient_emails)} recipients")
            return {
                "success": True,
                "recipients": self.recipient_emails,
                "subject": subject
            }

        except Exception as e:
            logger.error(f"Failed to send email: {e}")
            return {
                "success": False,
                "error": str(e)
            }

    def _convert_markdown_to_html(self, markdown_content: str) -> str:
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>
                body {{
                    font-family: Arial, sans-serif;
                    line-height: 1.6;
                    max-width: 800px;
                    margin: 0 auto;
                    padding: 20px;
                    background-color: #f5f5f5;
                }}
                .header {{
                    background-color: #2c3e50;
                    color: white;
                    padding: 20px;
                    border-radius: 5px;
                    margin-bottom: 20px;
                }}
                .section {{
                    background-color: white;
                    padding: 20px;
                    margin-bottom: 20px;
                    border-radius: 5px;
                    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                }}
                .metric {{
                    display: inline-block;
                    background-color: #3498db;
                    color: white;
                    padding: 10px 20px;
                    margin: 5px;
                    border-radius: 5px;
                    text-align: center;
                }}
                table {{
                    width: 100%;
                    border-collapse: collapse;
                    margin-top: 10px;
                }}
                th, td {{
                    border: 1px solid #ddd;
                    padding: 12px;
                    text-align: left;
                }}
                th {{
                    background-color: #34495e;
                    color: white;
                }}
                tr:nth-child(even) {{
                    background-color: #f2f2f2;
                }}
                .recommendation {{
                    background-color: #fff3cd;
                    padding: 15px;
                    margin: 10px 0;
                    border-left: 4px solid #ffc107;
                    border-radius: 5px;
                }}
            </style>
        </head>
        <body>
        """

        lines = markdown_content.split('\n')
        in_table = False
        table_rows = []

        for line in lines:
            if line.startswith('## '):
                html += f'<div class="section"><h2>{line[3:]}</h2>'
            elif line.startswith('### '):
                html += f'<h3>{line[4:]}</h3>'
            elif line.startswith('**') and line.endswith('**'):
                html += f'<p><strong>{line[2:-2]}</strong></p>'
            elif line.startswith('| '):
                cells = [cell.strip() for cell in line.split('|')[1:-1]]
                if '指标' in cells or '异常类别' in cells:
                    in_table = True
                    table_rows = []
                    html += '<table><thead><tr>'
                    for cell in cells:
                        html += f'<th>{cell}</th>'
                    html += '</tr></thead><tbody>'
                elif in_table and not line.startswith('|---'):
                    table_rows.append(cells)
                elif not in_table:
                    html += '<tr>'
                    for cell in cells:
                        html += f'<td>{cell}</td>'
                    html += '</tr>'
            elif line.startswith('*...'):
                html += f'<p><em>{line}</em></p></div>'
                in_table = False
            elif line.strip() == '' and in_table:
                for row in table_rows:
                    html += '<tr>'
                    for cell in row:
                        html += f'<td>{cell}</td>'
                    html += '</tr>'
                html += '</tbody></table></div>'
                in_table = False
            elif line.startswith('- **'):
                parts = line[4:].split('**:', 1)
                if len(parts) == 2:
                    html += f'<p><strong>{parts[0]}</strong>: {parts[1]}</p>'
            elif line.startswith('- '):
                html += f'<li>{line[2:]}</li>'
            elif line.startswith('###'):
                pass
            else:
                if not in_table:
                    html += f'<p>{line}</p>'

        if in_table:
            for row in table_rows:
                html += '<tr>'
                for cell in row:
                    html += f'<td>{cell}</td>'
                html += '</tr>'
            html += '</tbody></table></div>'

        html += """
        <div class="section">
            <p><em>本报告由物流异常归因Agent自动生成</em></p>
        </div>
        </body>
        </html>
        """

        return html

    def _attach_file(self, message: MIMEMultipart, filepath: str):
        try:
            with open(filepath, 'rb') as attachment:
                part = MIMEBase('application', 'octet-stream')
                part.set_payload(attachment.read())

            encoders.encode_base64(part)

            filename = os.path.basename(filepath)
            part.add_header(
                'Content-Disposition',
                f'attachment; filename= {filename}'
            )
            message.attach(part)
            logger.info(f"Attached file: {filename}")

        except Exception as e:
            logger.error(f"Failed to attach file {filepath}: {e}")

    def validate_config(self) -> Dict[str, Any]:
        validation_result = {
            "is_valid": True,
            "errors": []
        }

        if not self.smtp_host:
            validation_result["is_valid"] = False
            validation_result["errors"].append("SMTP host is not configured")

        if not self.sender_email:
            validation_result["is_valid"] = False
            validation_result["errors"].append("Sender email is not configured")

        if not self.sender_password:
            validation_result["is_valid"] = False
            validation_result["errors"].append("Sender password is not configured")

        if not self.recipient_emails:
            validation_result["is_valid"] = False
            validation_result["errors"].append("No recipient emails configured")

        return validation_result

    def test_connection(self) -> Dict[str, Any]:
        try:
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                if self.use_tls:
                    server.starttls()
                server.login(self.sender_email, self.sender_password)

            return {
                "success": True,
                "message": "SMTP connection test successful"
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"SMTP connection test failed: {str(e)}"
            }