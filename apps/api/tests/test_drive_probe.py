import unittest
from pathlib import Path

import httpx

from app.drive_probe import DriveProbeError, read_document


FOLDER = "demo-folder"
DOC = "application/vnd.google-apps.document"
PDF = "application/pdf"


class DriveProbeTests(unittest.TestCase):
    def probe(self, mime_type, content, *, parents=(FOLDER,), trashed=False, status=200):
        requests = []
        self.requests = requests

        def handle(request):
            self.assertEqual(request.method, "GET")
            requests.append((request.url.path, dict(request.url.params)))
            if len(requests) == 1:
                self.assertEqual(requests[0], (
                    "/drive/v3/files/demo-file", {"fields": "id,parents,mimeType,trashed"}
                ))
                return httpx.Response(200, json={
                    "id": "demo-file", "parents": list(parents),
                    "trashed": trashed, "mimeType": mime_type,
                })
            return httpx.Response(status, content=content)

        with httpx.Client(base_url="https://drive.invalid/drive/v3/",
                          transport=httpx.MockTransport(handle)) as client:
            return read_document(client, FOLDER, "demo-file")

    def test_google_doc_text_export(self):
        sentence = "The demo library opens at nine."
        self.assertEqual(self.probe(DOC, sentence.encode()), sentence)
        self.assertEqual(self.requests[1:], [
            ("/drive/v3/files/demo-file/export", {"mimeType": "text/plain"})
        ])

    def test_pdf_download_and_text_extraction(self):
        pdf = Path(__file__).with_name("fixtures") / "demo-notice.pdf"
        self.assertEqual(self.probe(PDF, pdf.read_bytes()), "The demo book club meets on Sunday.")
        self.assertEqual(self.requests[1:], [("/drive/v3/files/demo-file", {"alt": "media"})])

    def test_outside_folder_or_trashed_file_never_fetches_content(self):
        for parents, trashed in [(("other-folder",), False), ((FOLDER,), True)]:
            with self.subTest(parents=parents, trashed=trashed):
                with self.assertRaises(DriveProbeError):
                    self.probe(DOC, b"", parents=parents, trashed=trashed)
                self.assertEqual(len(self.requests), 1)

    def test_failed_download_blank_export_and_invalid_pdf_report_failure(self):
        for mime_type, data, status in [(DOC, b"", 403), (DOC, b" ", 200), (PDF, b"invalid", 200)]:
            with self.subTest(mime_type=mime_type, status=status):
                with self.assertRaises(DriveProbeError):
                    self.probe(mime_type, data, status=status)
