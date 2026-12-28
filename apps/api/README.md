# School Assistant API

This folder holds the FastAPI backend and the phase one feasibility tools. Everything here runs against synthetic data or simulated Google responses unless a section says otherwise.

| File | Purpose |
|---|---|
| [app/classroom.py](app/classroom.py) | Fetches all pages and normalizes the three Classroom post types for one course. |
| [app/main.py](app/main.py) | Registers the Classroom probe, and the homework and lesson answers, when configured. |
| [app/classroom_probe.py](app/classroom_probe.py) | Reuses the reader to check one course per school account and report counts locally. |
| [app/classroom_inventory.py](app/classroom_inventory.py) | Exports a local CSV of visible courses across up to four accounts for mapping review. |
| [app/drive_probe.py](app/drive_probe.py) | Reads text from a Google Doc or text-based PDF in one approved Drive folder. |
| [app/homework.py](app/homework.py) | Defines the school days, the periods of a day's and a week's summary, and the reply format, and builds the first demo's answers. |
| [app/posts.py](app/posts.py) | Answers homework and lesson questions from the stored posts, and knows which classes missed their latest read. |
| [app/archive.py](app/archive.py) | The administrator's archive: the posts of a section and week, worked out from the stored posts and the holidays. |
| [app/sync.py](app/sync.py) | Reads the published posts of the linked classes from Classroom and stores them. |
| [app/sync_demo.py](app/sync_demo.py) | Runs the same read on invented classes from a JSON file, without contacting Google. |
| [app/homework_demo.py](app/homework_demo.py) | Opt-in local app with three synthetic homework scenarios. |
| [app/homework_demo.html](app/homework_demo.html) | Demo page that fetches and displays the homework answer. |
| [app/client_demo.py](app/client_demo.py) | Opt-in local app that serves the built [web client](../client/README.md) with real sign-in, families, and stored posts. It tells browsers to ask for a newer page on every visit. |
| [app/db.py](app/db.py) | Creates the database engine from `DATABASE_URL` and hides bound values from logs. |
| [app/models.py](app/models.py) | Defines the reader, sync, user, session, nonce, audit, term, holiday, section, student, family, class, enrollment, post, and message tables. |
| [app/crypto.py](app/crypto.py) | Encrypts OAuth secrets before storage and creates the owner-only key file. |
| [alembic/](alembic/) | Database migrations. [0001_reader_accounts.py](alembic/versions/0001_reader_accounts.py) creates the reader, OAuth state, and sync tables. [0002_sign_in_and_sessions.py](alembic/versions/0002_sign_in_and_sessions.py) creates the user, session, sign-in nonce, and audit tables. [0003_students_and_families.py](alembic/versions/0003_students_and_families.py) creates the term, section, student, and family tables. [0004_class_invites_and_enrollment.py](alembic/versions/0004_class_invites_and_enrollment.py) creates the class link and enrollment tables. [0005_class_posts.py](alembic/versions/0005_class_posts.py) creates the post table. [0006_teacher_messages.py](alembic/versions/0006_teacher_messages.py) adds the teachers of classes and creates the message tables. [0007_announcement_topics.py](alembic/versions/0007_announcement_topics.py) separates announcements from the lessons. [0008_holidays.py](alembic/versions/0008_holidays.py) creates the holiday table. |
| [app/google_oauth.py](app/google_oauth.py) | Reads the Web client file, builds the consent URL with PKCE, checks scopes and identity, and calls Google's token and revoke endpoints. |
| [app/reader_accounts.py](app/reader_accounts.py) | Links each reader account once, stores its encrypted refresh token, refreshes access tokens, and serves the local admin routes. |
| [app/classes.py](app/classes.py) | Imports class links, codes, and teachers from Excel, and keeps each family's enrollment progress. |
| [app/messages.py](app/messages.py) | Messages between families and the teachers of their children: who may read and write, the routes, and what the administrator sees. |
| [app/class_file.py](app/class_file.py) | Prepares the class links Excel file from the linked accounts for review. |
| [app/sync_measure.py](app/sync_measure.py) | Measures one read-only pass over every active course of the linked accounts and stores counts only in `sync_run`. |
| [app/auth.py](app/auth.py) | Verifies Google sign-in, issues and checks the assistant's sessions, and serves the sign-in and session administration routes. |
| [app/names.py](app/names.py) | Unifies spelling variants of student names and of email addresses, and turns them into keyed hashes. |
| [app/student_list.py](app/student_list.py) | Sets the current term and imports its student list from Excel, for the dashboard and a local command. Keeps the term's holidays for the dashboard. |
| [app/families.py](app/families.py) | Family invitation links: the joining rules, their routes, and administration for the dashboard and a local command. |
| [app/admin.py](app/admin.py) | Administrator routes for the term, holidays, the student list, families, class links, the last read of posts, the archive, and conversations. |
| [app/retention.py](app/retention.py) | Local command that deletes records whose retention period is over. |
| [app/backup.py](app/backup.py) | Local command that saves encrypted backups of the database and restores one of them. |
| [app/users.py](app/users.py) | Local command that lists signed-in users with masked emails and makes one the administrator. |
| [app/signin_demo.html](app/signin_demo.html) | Opt-in local page for checking Google sign-in and session extensions. |
| [tests/](tests/) | Synthetic tests for every module above. [tests/fixtures/demo-notice.pdf](tests/fixtures/demo-notice.pdf) is a one-page synthetic PDF. |

## Run the API Suite

Run this from `apps/api` using the project's virtual environment.

```bash
venv_dir="$(realpath ../../.venv)"
"$venv_dir/bin/python" -B -m unittest discover -s tests -v
```

The Drive PDF test needs the Poppler `pdftotext` executable on the system path. The database tests need the local `al_safwa_test` database. They are skipped when it is unavailable, and they refuse any database whose name does not end in `_test`.

## Local Database

PostgreSQL runs on the same machine and accepts connections only from `localhost`. The databases `al_safwa_dev` and `al_safwa_test` belong to the local user, who connects through the system account without a password.

Apply migrations from `apps/api`:

```bash
DATABASE_URL="postgresql+psycopg:///al_safwa_dev" "$venv_dir/bin/python" -m alembic upgrade head
```

Create the token encryption key once. The command writes `~/.config/al-safwa/reader-token.key` with owner-only permissions, never prints the key, and never replaces an existing key file:

```bash
"$venv_dir/bin/python" -m app.crypto generate-key
```

The application reads the key from `READER_TOKEN_KEY`, or else from the file named by `READER_TOKEN_KEY_FILE`, or else from the default path. It refuses a key file that other users can read. Losing the key means relinking the reader accounts.

## Google Sign-in and Sessions

Sign-in is on when `SIGNIN_CLIENT_ID` holds the Web client ID of the sign-in project. It needs `DATABASE_URL` and the token key, like linking, and the [name lookup key](#import-the-term-student-list). Apply the migrations first with `alembic upgrade head`.

| Route | Access | Purpose |
|---|---|---|
| `POST /auth/nonce` | Anyone | One-time value for the next Google sign-in, valid for 10 minutes. |
| `POST /auth/google` | Valid Google ID token | Signs in. `client` is `web` for a cookie or `android` for a token in the response. |
| `POST /auth/sign-out` | Signed in | Ends the current session. |
| `GET /me` | Signed in | Role, name, and session expiry. |
| `GET /children` | Signed in | ID and full name of each child confirmed in the user's family in the running term. |
| `GET /children/{id}/homework` and `/lessons` | Signed in | Published posts of a confirmed child's section, by subject, with the time of the last update and the subjects that could not be checked. Both answers also list the `exams` and `announcements` of the same period. Each post has a list of `subjects`, because one announcement can be published for several, and the `summary_date` of the school day it belongs to. A day without school answers for the week. Its first and last day are in `week`, and the name of a holiday is in `holiday`. On a school day, `?period=week` asks for the same answer. |
| `GET /messages/status` | Signed in | Whether the account teaches, and its counts of new messages. A teacher's first request connects the account to the classes that name its email. |
| `GET /children/{id}/teachers` | Signed in | The teachers of a confirmed child's subjects. |
| `GET` and `POST /children/{id}/teachers/{class_id}/messages` | Signed in | Reads the family's conversation about a subject, or adds a message. |
| `GET /teacher/conversations` | Teacher | The conversations of the classes that the account teaches. |
| `GET` and `POST /teacher/conversations/{id}` | Teacher | Reads one conversation, or adds an answer. |
| `POST /family/invitation` | Signed in | What an invitation link needs next. Children's names appear only to a member. |
| `POST /family/name` | Signed in | Joins the family or adds a child by full name. |
| `GET /admin/sessions` | Administrator | Active sessions with masked emails. |
| `POST /admin/sessions/extend` | Administrator | `{"user_id": 3, "days": 30}` or `{"until": "2027-06-30"}` for all parents. Never past one year from the Google sign-in. |
| `POST /admin/users/{id}/revoke-sessions` | Administrator | Ends all of a user's sessions. |
| `POST /admin/users/{id}/disable` | Administrator | Disables the user and ends their sessions. |

The dashboard routes are `/admin/term`, `/admin/students/check`, `/admin/students/import`, `/admin/students/find`, `/admin/last-read`, and those under `/admin/holidays`, `/admin/classes`, `/admin/families`, and `/admin/conversations`. `GET /admin/archive` lists the sections and weeks of the archive, and `GET /admin/archive/{section_id}/{first}` returns the week that starts on this Sunday, such as `2026-12-27`. All need the administrator. An Excel file is sent as the raw request body and is never stored. A refusal has status 409 and a short code instead of a message.

Parent sessions last 120 days and administrator and staff sessions 12 hours. Teachers have parent sessions, and the `/teacher` routes also need a Google sign-in from the last 30 days. A web request that changes state with the session cookie must come from an origin in `SIGNIN_ORIGINS`, which defaults to `http://localhost:8000`.

Check sign-in locally with the opt-in page. Open it at `http://localhost:8000/signin-demo`, not `127.0.0.1`, because Google accepts only the origins listed in the client.

```bash
SIGNIN_CLIENT_ID="$(cat ~/.config/al-safwa/signin-client-id)" SIGNIN_DEMO=1 \
  DATABASE_URL="postgresql+psycopg:///al_safwa_dev" \
  "$venv_dir/bin/python" -m uvicorn app.main:app_from_environment --factory --host 127.0.0.1 --port 8000 --no-access-log
```

After the first sign-in, make that account the administrator from a second terminal, then sign in again:

```bash
DATABASE_URL="postgresql+psycopg:///al_safwa_dev" "$venv_dir/bin/python" -m app.users list
DATABASE_URL="postgresql+psycopg:///al_safwa_dev" "$venv_dir/bin/python" -m app.users promote 1
```

[tests/test_auth.py](tests/test_auth.py) signs fake ID tokens with a test key and verifies them with the real `google-auth` code.

## Import the Term Student List

The administrator can do this in the [dashboard](../client/README.md) or with the commands below.

Use invented names until the owner approves real student data. The Excel file is an `.xlsx` workbook with one filled sheet, one heading row, and three columns in this order. The grade and section may instead share the second column, such as `KG2 B` or `5 B`:

| Column | Content |
|---|---|
| 1. Full name | At least four parts. Letters only, no numbers. |
| 2. Grade | `KG1`, `KG2`, or a number from 1 to 12. |
| 3. Section | For example `B`. The letters `A` to `E` are the same sections as the first five Arabic letters. |

The headings may be in any language. Create the name lookup key once. Losing it means importing the list again:

```bash
"$venv_dir/bin/python" -m app.crypto generate-key --path ~/.config/al-safwa/name-lookup.key
```

Set the term, then check and import the file from `apps/api`:

```bash
export DATABASE_URL="postgresql+psycopg:///al_safwa_dev"
"$venv_dir/bin/python" -m app.student_list term "Fake term" 2027-01-31 2027-06-15
"$venv_dir/bin/python" -m app.student_list check students.xlsx
"$venv_dir/bin/python" -m app.student_list import students.xlsx
```

One problem row stops the whole import, and rows are reported by number without names. `import` shows the changes and saves them only after `yes`. The file replaces the current term's list: a student missing from it is deleted and leaves the family. A student whose name is unique keeps the family link after moving to another section. When several students share a name, a changed section counts as a new student, so a family never passes to the wrong child.

## Import Class Links

Use the [dashboard](../client/README.md) after importing the student list. The `.xlsx` file has one heading row and the columns below in this order. The grade and section may share the first column. Columns 6 to 8 are optional.

| Column | Content |
|---|---|
| 1. Grade, 2. Section | A section that has students in the current list. Its letter may be Latin or Arabic in either file. |
| 3. Subject | Families follow the order of the rows. Write `All subjects`, in Arabic or English, for a class that covers everything, as in kindergarten. The chat then shows its posts without a subject. |
| 4. Invite link | Starts with `https://classroom.google.com/c/`. |
| 5. Class code | 5 to 12 English letters and numbers. |
| 6. Class name | A reminder. It is ignored. |
| 7. Teacher name | Families see it. |
| 8. Teacher email | The address of the teacher's Google account. Only the administrator sees it. |

The email column is found by its addresses, and the column before it holds the teacher's name, so the class name may be left out. A class without an email has no teacher to write to. A file without any email keeps the stored teachers.

The file replaces the current term's class links. Families keep their progress for subjects that stay. This needs migration `0006`.

The linked reader accounts can prepare this file. The command only reads from Google. The rows that need the owner come first. A yellow cell is missing a value. Two orange rows are the same section and subject, and only one of them can be uploaded. The owner completes or deletes these rows and checks the others before the upload. The teacher columns stay empty, because the accounts have no permission to read who teaches a class. Running it on real classes needs the owner's approval:

```bash
ADMIN_SETUP_KEY="$(cat ~/.config/al-safwa/admin-setup.key)" DATABASE_URL="postgresql+psycopg:///al_safwa_dev" \
  "$venv_dir/bin/python" -m app.class_file ~/class-links.xlsx
```

The file holds class names and join codes. Keep it out of Git and messages, and delete it after the upload.

## Messages Between Families and Teachers

Messages need migration `0006` and a [class links file](#import-class-links) with teachers. The [phase 3 plan](../../docs/implementation/PHASE_3_PLAN.md#36-teachers-and-messages) has the rules and known limits. Real families may use them only after the points in [Before real use](../../docs/implementation/PHASE_3_PLAN.md#before-real-use).

To try them locally with invented classes:

1. Write one of your own Google accounts as the teacher's email in the class links file, and upload the file in the [dashboard](../client/README.md).
2. Sign in with that account in a private window. It opens on the messages from families.
3. In the normal window, sign in as a member of a family with a child in that class, and write to the teacher.

The administrator's openings are stored in `audit_event` as `open_conversation`, with the number of the conversation.

## Read and Store Classroom Posts

The chat answers from posts stored in the database, never from Google directly. The answers need migration `0008`. The read needs the [class links](#import-class-links), because a link decides the section and subject of a class. Posts of other courses are never requested. The [phase 4 plan](../../docs/implementation/PHASE_4_PLAN.md) has the rules.

Reading the school's real posts needs the owner's approval first. Run from `apps/api`:

```bash
ADMIN_SETUP_KEY="$(cat ~/.config/al-safwa/admin-setup.key)" DATABASE_URL="postgresql+psycopg:///al_safwa_dev" \
  "$venv_dir/bin/python" -m app.sync
```

The command prints counts only, including the posts that it does not store: posts for chosen students, attendance lists, and questions about absences. The exit code is 0 when every linked class was read, 3 when the others cannot be read by any account, 1 when another attempt may help, and 2 when nothing could start. A class that cannot be read keeps its stored posts. Answers say that they could not be checked 30 minutes after a missed read time: 08:30, 14:30, and 18:05 every day. On the school's computer a [timer](../../deploy/README.md) starts the read.

### Try it without Google

`app.sync_demo` runs the same read on invented classes. The JSON file uses Google's names, and only the title or text of a post is required:

```json
{"courses": [{
  "name": "Mathematics 5 B", "alternateLink": "https://classroom.google.com/c/FAKE501",
  "announcements": [{"text": "The mathematics exam is on Sunday."}],
  "courseWork": [{"title": "Exercises 1 to 4"}],
  "courseWorkMaterial": [{"title": "Fractions worksheet"}]
}]}
```

```bash
DATABASE_URL="postgresql+psycopg:///al_safwa_dev" "$venv_dir/bin/python" -m app.sync_demo ~/classroom-fake.json
```

The chat shows this material as a lesson, the coursework as homework, and the announcement under the exams. The class links must hold the same course links. A post without `creationTime` appears in the answers shown at that moment. Running the same file on another day publishes its posts again. Add `"creationTime": "2027-02-01T19:00:00+03:00"` to try a post published after 18:00. Post links in the answers are invented and open no real post.

## Manage Family Links

The [dashboard](../client/README.md) does the same work as these commands, and can also remove a child confirmed by mistake.

Set the term and import its list first. Run from `apps/api` with `DATABASE_URL` set. `create` and `replace-link` print a link once, because only its hash is stored. Links start with `PUBLIC_URL`, which defaults to `http://localhost:8000`.

```bash
"$venv_dir/bin/python" -m app.families create 2 --label "Fake family"
"$venv_dir/bin/python" -m app.families list
```

| Command | Purpose |
|---|---|
| `create SEATS [--label TEXT]` | New family with one seat per child. It may have as many accounts as its seats plus two. |
| `list` | Counts, lock state, and accounts with masked emails. |
| `replace-link FAMILY` | New link. The old one stops working, and members stay. |
| `unlock FAMILY` | Accepts names again after three wrong attempts. |
| `seats FAMILY SEATS` | Changes the number of children. |
| `remove-member FAMILY USER` | Removes an account. Replace the link too, or it can join again. |
| `find-student NAME` and `link-child FAMILY STUDENT` | Links the right student when two share a full name. |
| `carry-over` | Moves families to the current term by exact full name, and lists the families to review. |

## Delete Records After Their Retention Period

Run from `apps/api` with `DATABASE_URL` set. `check` deletes nothing. `delete` shows the same counts and deletes only after `yes`, or at once with `--yes`. Deleted records can be restored only from a backup.

```bash
"$venv_dir/bin/python" -m app.retention check
"$venv_dir/bin/python" -m app.retention delete
```

| Record | Due |
|---|---|
| Student list, its families, their messages, and class links | 120 days after the term ends, or when every family has moved to a later term. |
| Account | 365 days after its last Google sign-in. |
| Audit event | 365 days after it was recorded. |
| Classroom posts | When their term has ended or another term is current. |

On the school's computer this runs [every night](../../deploy/README.md) after the backup. To delete one account on request, use the [dashboard](../client/README.md).

## Save and Restore a Backup

The command needs PostgreSQL's own `pg_dump` and `pg_restore`, a key, and a folder. Create the key once, and keep a copy of it away from the computer:

```bash
"$venv_dir/bin/python" -m app.crypto generate-key --path ~/.config/al-safwa/backup.key
mkdir ~/al-safwa-backups
export DATABASE_URL="postgresql+psycopg:///al_safwa_dev" BACKUP_DIR=~/al-safwa-backups
"$venv_dir/bin/python" -m app.backup create
"$venv_dir/bin/python" -m app.backup restore ~/al-safwa-backups/FILE
```

`create` deletes the backups in the folder that are 30 days old, and saves a new one. `restore` fills the empty database that `DATABASE_URL` names. A database with tables, a damaged file, and a wrong key are refused, and nothing changes. The names and messages in a backup also need the token key and the name lookup key. The [deployment guide](../../deploy/README.md#restore-a-backup) has the steps for the running site.

## Link the Reader Accounts

The routes below exist when `ADMIN_SETUP_KEY` or `SIGNIN_CLIENT_ID` is set. With sign-in on, every route except the Google callback needs an administrator session. Without sign-in, they answer only clients on `127.0.0.1` and need `ADMIN_SETUP_KEY` as a bearer token. The Google callback always answers only `127.0.0.1`.

| Route | Purpose |
|---|---|
| `POST /admin/reader-accounts/{1-4}/link` | Returns a Google consent URL valid for 10 minutes. |
| `GET /admin/reader-accounts/callback` | Google returns here. Accepts the account only with exactly the required scopes and a refresh token. |
| `GET /admin/reader-accounts` | Lists number, label, status, and times. Never returns tokens. |
| `DELETE /admin/reader-accounts/{1-4}` | Revokes the token at Google and removes the account. |

Create the admin key once, readable only by its owner:

```bash
( umask 077; "$venv_dir/bin/python" -c "import secrets; print(secrets.token_urlsafe(32))" > ~/.config/al-safwa/admin-setup.key )
```

Start the server from `apps/api`. `--no-access-log` keeps the one-time Google code in the callback URL out of the terminal log.

```bash
ADMIN_SETUP_KEY="$(cat ~/.config/al-safwa/admin-setup.key)" DATABASE_URL="postgresql+psycopg:///al_safwa_dev" \
  "$venv_dir/bin/python" -m uvicorn app.main:app_from_environment --factory --host 127.0.0.1 --port 8000 --no-access-log
```

In a second terminal, request a consent URL for account 1, then open it in a browser signed in as that school account. Repeat for accounts 2 to 4.

```bash
curl -s -X POST -H "Authorization: Bearer $(cat ~/.config/al-safwa/admin-setup.key)" \
  http://127.0.0.1:8000/admin/reader-accounts/1/link
curl -s -H "Authorization: Bearer $(cat ~/.config/al-safwa/admin-setup.key)" \
  http://127.0.0.1:8000/admin/reader-accounts
```

If an account is rejected for its permissions, approve every requested permission on the consent screen. If Google returns no refresh token, remove the app's access in that Google account's security settings and link again. A Google account already linked under another number is refused. Its existing grant is left untouched.

## Measure a Full Classroom Read

Run this only with the school's authorization. It reads every active course of the linked accounts once and keeps counts only. Each request names the fields it needs, so Google returns no post text, titles, links, or course names.

```bash
ADMIN_SETUP_KEY="$(cat ~/.config/al-safwa/admin-setup.key)" DATABASE_URL="postgresql+psycopg:///al_safwa_dev" \
  "$venv_dir/bin/python" -m app.sync_measure
```

Add `--accounts 1 2` to measure a subset. The command prints course and post counts by account, type, and state, timestamp counts, posts created in the last 7 and 30 days, durations, and requests by HTTP status. The same counts are stored in one `sync_run` row. The IDs of unreadable courses are stored only in that row and are never printed. The exit code is 0 for `succeeded`, 1 for `partial` or `failed`, and 2 when `ADMIN_SETUP_KEY` is missing. [tests/test_sync_measure.py](tests/test_sync_measure.py) covers the command with simulated Classroom responses.

## Google Classroom Read Probe

[app/classroom.py](app/classroom.py) reads published announcements, coursework, and course materials from one course through the Google Classroom API. It returns IDs, text, links, and the available source timestamps. [tests/test_classroom.py](tests/test_classroom.py) tests the endpoint with synthetic data and simulated Google responses.

### Optional live endpoint

Set all three variables in the server process environment to enable the endpoint. Keep credential values outside the repository.

- `CLASSROOM_COURSE_ID` identifies a single course the school account is authorized to read.
- `CLASSROOM_ACCESS_TOKEN` is a temporary Google OAuth access token from the authorized school account. It needs the read scopes for announcements, coursework, and materials appropriate to that account's role.
- `CLASSROOM_PROBE_KEY` is a separate temporary key for the internal endpoint. Pass it in the `Authorization: Bearer` header.

From `apps/api`, `"$venv_dir/bin/python" -m uvicorn app.main:app_from_environment --factory --host 127.0.0.1` starts a local server. The endpoint is `GET /internal/classroom/posts`.

The reader keeps `creationTime`, `scheduledTime`, and `updateTime` separate. This probe predates the [stored posts](#read-and-store-classroom-posts), which decide the publication time.

## Check Multiple Accounts Locally

From `apps/api`, use the project's virtual environment. Select one course per account. Use an OAuth access token issued to the corresponding account.

```bash
venv_dir="$(realpath ../../.venv)"
"$venv_dir/bin/python" -B -m app.classroom_probe --accounts 4
```

The default is three accounts. Pass `--accounts` with a value from 1 to 4. Enter the course ID and access token for each account in the requested order. Input is hidden in the terminal. The probe prints aggregate counts only. It continues if an account fails and returns an error status when any read fails. A successful empty read does not confirm every post type exists in that course.

## Classroom Course Inventory

[app/classroom_inventory.py](app/classroom_inventory.py) collects course metadata from up to four accounts and writes one CSV row per course for mapping review. It never reads posts or rosters, and it creates no CSV when any account fails. See [CLASSROOM_INVENTORY.md](CLASSROOM_INVENTORY.md) for the command, the required scope, and the review steps. Keep the generated CSV outside the repository.

## Offline Drive Feasibility Check

[app/drive_probe.py](app/drive_probe.py) checks direct folder membership and trash status before requesting content. It reads a plain-text Docs export or a text-based PDF using the local `pdftotext` executable. [tests/test_drive_probe.py](tests/test_drive_probe.py) supplies synthetic metadata and downloads entirely in memory.

From the repository root, run only the Drive tests with:

```bash
PYTHONPATH=apps/api .venv/bin/python -B -m unittest discover -s apps/api/tests -p test_drive_probe.py -v
```

Live Drive authorization, shared drive folders, and scanned PDFs remain unverified.

## Local Homework Answers

This is the first version of the answers, kept for its demo. With families, the answers come from the [stored posts](#read-and-store-classroom-posts) and use the same summary period.

`GET /children/{child_id}/homework` is available when a local caller builds the app with `create_app(homework=...)` and supplies a `HomeworkAnswers` instance with synthetic data. The bearer token identifies a synthetic parent. The server resolves the selected child's section from that parent's configured grants before reading assignments. The default server leaves this route disabled.

The response contains a status (`found`, `empty`, or `unverified`), a message, and an assignment list. The lists for exams and announcements stay empty here. The response labels the summary with `summary_date`. Each item includes its title, source link, original school-local publication date (`published_on`), and the summary's date. The synthetic source receives a section and a publication interval, with an inclusive start and exclusive end. The [summary rules](../../docs/workflows/DAILY_AND_WEEKLY_SUMMARIES.md) decide the interval. This demo knows no holidays and no weeks. Future posts remain hidden.

[tests/test_homework.py](tests/test_homework.py) checks the day rules with invented holidays, and exercises the endpoint with synthetic grants, assignments, and read failures.

### Open the synthetic homework demo

From the repository root on Ubuntu, run:

```bash
.venv/bin/python -B -m uvicorn app.homework_demo:app --app-dir apps/api --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/>. Select Maya for a published assignment with a local source, Omar for an empty read, or Lina for a failed read. Click **Ask about homework**. Press Ctrl+C in the terminal to stop the server. [tests/test_homework_demo.py](tests/test_homework_demo.py) checks the demo scenarios and confirms the default app excludes the demo routes.
