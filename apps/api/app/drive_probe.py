"""Check extraction from a known file in one approved Drive folder."""

import subprocess
from urllib.parse import quote

import httpx


class DriveProbeError(Exception):
    """The probe could not verify the file or extract its text."""


def read_document(client: httpx.Client, folder_id: str, file_id: str) -> str:
    """Use a Drive v3 client to read a direct child of the approved folder."""
    path = f"files/{quote(file_id, safe='')}"
    try:
        metadata = client.get(path, params={"fields": "id,parents,mimeType,trashed"})
        metadata.raise_for_status()
        file = metadata.json()
        if (
            not isinstance(file, dict)
            or file.get("id") != file_id
            or file.get("trashed") is not False
            or not isinstance(file.get("parents"), list)
            or folder_id not in file["parents"]
        ):
            raise DriveProbeError("File is unavailable in the approved folder.")

        if file.get("mimeType") == "application/vnd.google-apps.document":
            export = client.get(f"{path}/export", params={"mimeType": "text/plain"})
            export.raise_for_status()
            text = export.content.decode("utf-8-sig")
        elif file.get("mimeType") == "application/pdf":
            download = client.get(path, params={"alt": "media"})
            download.raise_for_status()
            result = subprocess.run(
                ["pdftotext", "-enc", "UTF-8", "-", "-"],
                input=download.content, capture_output=True, check=True, timeout=10,
            )
            text = result.stdout.decode("utf-8")
        else:
            raise DriveProbeError("Unsupported document type.")
    except (httpx.HTTPError, ValueError, OSError, subprocess.SubprocessError):
        raise DriveProbeError("Could not read document text.") from None
    if not text.strip():
        raise DriveProbeError("Document contains no extractable text.")
    return text.strip()
