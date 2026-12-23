# Google Classroom Read Probe

This unit reads published announcements, coursework, and course materials from one course through the Google Classroom API. It returns IDs, text, links, and the available source timestamps.

| File | Purpose |
|---|---|
| [app/classroom.py](app/classroom.py) | Fetches all pages and normalizes the three post types. |
| [app/main.py](app/main.py) | Exposes an internal endpoint for one course selected by server configuration. |
| [tests/test_classroom.py](tests/test_classroom.py) | Tests the endpoint with synthetic data and simulated Google responses. |

## Local Tests

Run this from `apps/api` with the required packages available.

```bash
python3 -B -m unittest discover -s tests -v
```

## Optional Live Probe

Set all three variables in the server process environment to enable the endpoint. Keep credential values outside the repository.

- `CLASSROOM_COURSE_ID` identifies a single course the school account is authorized to read.
- `CLASSROOM_ACCESS_TOKEN` is a temporary Google OAuth access token from the authorized school account. It needs the read scopes for announcements, coursework, and materials appropriate to that account's role.
- `CLASSROOM_PROBE_KEY` is a separate temporary key for the internal endpoint. Pass it in the `Authorization: Bearer` header.

When dependencies are available, `python3 -m uvicorn app.main:app --host 127.0.0.1` starts a local server. The endpoint is `GET /internal/classroom/posts`.

The reader keeps `creationTime`, `scheduledTime`, and `updateTime` separate. Verify which field represents publication on live posts before applying the 18:00 summary cutoff. OAuth renewal, synchronization across all four accounts, and section mappings are future work.
