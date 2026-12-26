# Classroom Course Inventory

This read-only command collects visible course metadata from up to four authorized school accounts. It reads every page of the Classroom course list and never requests posts, rosters, enrollment codes, or Google Drive folders.

## Run locally

From `apps/api`, with the project's virtual environment available, run:

```bash
venv_dir="$(realpath ../../.venv)"
"$venv_dir/bin/python" -B -m app.classroom_inventory --accounts 4
```

Enter one temporary OAuth access token per account when prompted. Only the `https://www.googleapis.com/auth/classroom.courses.readonly` scope is needed. Mint each token using the intended school account. The order of entry defines account numbers 1 through 4 in the CSV. The command does not verify that the tokens came from different accounts.

By default the file is saved as `~/al-safwa-classroom-inventory.csv` and includes all course states returned by Google. Add `--active-only` to filter for active courses or `--output /path/to/new-file.csv` to choose a new destination. An existing output is never overwritten. If any account cannot be read, retry the inventory with a valid token. No CSV is created from a partial read.

## Review the mappings

- The CSV has one row per `course_id`. `accessible_accounts` lists which tokens returned the course. This is a list of visibility, and it does not establish ownership.
- `course_name`, `source_section`, and `course_state` come from Classroom. If the same course returns different metadata, the file keeps the first observed values and marks `metadata_conflict`.
- Fill in `grade`, `section`, and `subject` after reviewing each course. Rows begin with `review_status=pending`. Confirm which courses belong to the school and should be mapped.
- Import the `course_id` column as text in Excel or another spreadsheet editor to preserve the exact value. The export prefixes formula-like values with an apostrophe to prevent spreadsheet evaluation.
- Keep the CSV local and out of Git. Share only per-account counts and the final deduplicated count when reporting the result.

This file is a review worksheet. Applying approved mappings to the application database is a separate step.
