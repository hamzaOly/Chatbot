# Verification Record

[Test plan](TEST_PLAN.md) · [Phase 2 plan](../implementation/PHASE_2_PLAN.md) · [Project reference](../../PROJECT_MASTER_REFERENCE.md)

This record separates what has been checked from what is only planned or assumed. Update it whenever a check runs. Never record tokens, client secrets, school records, names, emails, or phone numbers here. Record counts and outcomes only.

| Status | Meaning |
|---|---|
| Live | Checked against the real Google service or a real device. |
| Simulated | Checked by automated tests with synthetic data or simulated Google responses. |
| Reported | Stated by another project or person and not yet checked in this repository. |
| Documented | Taken from official Google documentation and not yet observed in this project. |
| Unverified | Not checked yet. |

For each new entry, record the date, commit, environment, method, result, and any known issue.

## Current Status

Recorded on 2026-12-26 at commit `9cde9fd`. Environment: Ubuntu, Python 3.14.4, FastAPI 0.168.4, httpx 0.29.0, Poppler `pdftotext`.

| ID | Item | Status | Evidence |
|---|---|---|---|
| V-01 | The Classroom reader reads all three post types, follows pages, skips drafts, and rejects posts from another course or a repeated page token. | Simulated | [test_classroom.py](../../apps/api/tests/test_classroom.py), 7 tests |
| V-02 | The multi-account probe prints counts only and continues after one account fails. | Simulated | [test_classroom_probe.py](../../apps/api/tests/test_classroom_probe.py), 2 tests. No live run recorded. |
| V-03 | The course inventory merges by course ID, flags conflicts, protects spreadsheet cells, and writes no file after a partial read. | Simulated | [test_classroom_inventory.py](../../apps/api/tests/test_classroom_inventory.py), 7 tests. Not run live. |
| V-04 | The Drive probe checks folder membership and trash status before reading, and extracts text from a Docs export and a text-based PDF. | Simulated | [test_drive_probe.py](../../apps/api/tests/test_drive_probe.py), 4 tests. Real `pdftotext` on a synthetic PDF. |
| V-05 | The homework endpoint resolves the section from the parent's grants, excludes other sections, and denies unknown parents and unlinked children. | Simulated | [test_homework.py](../../apps/api/tests/test_homework.py) |
| V-06 | Sunday through Wednesday posts at or after 18:00 move to the next summary, and the summary switches at 09:00. | Simulated | [test_homework.py](../../apps/api/tests/test_homework.py) |
| V-07 | On Friday before 09:00 the final Thursday summary is shown, including Thursday posts until midnight. | Simulated | [test_homework.py](../../apps/api/tests/test_homework.py). The test also fails under the previous rule, as intended. |
| V-08 | A failed read returns `unverified` and is not confused with a successful empty read. | Simulated | [test_homework.py](../../apps/api/tests/test_homework.py), 11 tests in total |
| V-09 | The local demo serves its three scenarios, and the default app excludes the demo routes. | Simulated | [test_homework_demo.py](../../apps/api/tests/test_homework_demo.py), 2 tests |
| V-10 | Full API suite. | Simulated | 108 tests passed on 2026-12-26 after the 2.5 sign-in code. 87 passed after 2.4, 75 after 2.3, 49 after 2.2, and 33 before it. |
| V-11 | The four reader accounts are personal Gmail accounts, each linked through its own OAuth consent. | Reported | The owner's Classroom Manager project. |
| V-12 | The reader accounts teach 292 active courses. | Reported | Classroom Manager's first roster sync. Sync duration was not measured. |
| V-13 | Google expires refresh tokens after 7 days for External apps in Testing. Production removes this limit. Unverified published apps allow up to 100 users with sensitive scopes. | Documented | [Manage App Audience](https://support.google.com/cloud/answer/15549945), [OAuth 2.0 overview](https://developers.google.com/identity/protocols/oauth2), checked 2026-12-26 |
| V-14 | Token encryption round-trips, rejects a wrong key or damaged value, and keeps secrets and keys out of text form. The key file is owner-only, never replaced, never printed, and rejected when others can read it. | Simulated | [test_crypto.py](../../apps/api/tests/test_crypto.py), 10 tests |
| V-15 | Migration `0001` matches the models, rolls back and reapplies, and enforces account numbers 1 to 4, unique accounts, and valid statuses. Only ciphertext reaches the database, and SQL logs hide bound values. | Simulated | [test_database.py](../../apps/api/tests/test_database.py), 6 tests on local PostgreSQL 18.7. The log test fails when `hide_parameters` is removed, as intended. |
| V-16 | Migration `0001` is applied to `al_safwa_dev`. | Live | 2026-12-26. Alembic reports revision `0001`. The three tables are present. |
| V-17 | Reader linking accepts only local admin requests with the key, and keeps only a state hash and an encrypted PKCE verifier. It consumes each state once and rejects expired or cancelled states without calling Google. It accepts exactly the required scopes plus one older alias, and requires a refresh token and a verified identity. It refuses one Google account under two numbers without revoking its working grant. Refresh marks only the failing account for reconnection. Lists, responses, and logs never contain tokens. | Simulated | [test_reader_accounts.py](../../apps/api/tests/test_reader_accounts.py), 18 tests, and [test_google_oauth.py](../../apps/api/tests/test_google_oauth.py), 8 tests. Breaking the revoke guard, the scope check, or the loopback check makes the matching tests fail. |
| V-18 | The four reader accounts are linked to the assistant's own Web client. Each is a different Google account, holds exactly the five required scopes, and renews an access token from its stored refresh token. | Live | 2026-12-26 at commit `87cd48a`, local server and `al_safwa_dev`. Each account approved once through the unverified app warning. The database holds four distinct Google accounts, all `linked`, and no pending states. A refresh succeeded for each account. Only statuses and lengths were printed. No Classroom data was read. |
| V-19 | The measurement command requests only IDs, states, and timestamps, reads each active course once through an account that teaches it when possible, and moves to the next account after 403 or 404. It retries 429, 5xx, and network errors four times, honoring `Retry-After` up to 60 seconds. It continues past an account that needs reconnection, stores counts and a final status in `sync_run`, marks an interrupted run `failed`, and never prints course IDs. | Simulated | [test_sync_measure.py](../../apps/api/tests/test_sync_measure.py), 12 tests. Removing the field list, the teacher preference, the 403 fallback, or the course ID guard in the report makes the matching tests fail. Live run in V-20. |
| V-20 | First live measurement of all four accounts: 297 unique active courses, all read. 8 courses are visible to two accounts and 289 to one. Posts: 7,912 published and 31 draft announcements, 3,347 published and 18 draft coursework items, 4,843 published and 18 draft materials. All 16,169 posts carry `creationTime` and `updateTime`; none carries `scheduledTime`. 93 published posts were created in the last 7 days and 2,770 in the last 30. The full read took 8 minutes 9 seconds with 899 requests, all HTTP 200, and no retries. | Live | 2026-12-26 at commit `832bb69`, `sync_run` row 1 in `al_safwa_dev`, status `succeeded`. Only counts were requested, stored, and printed. Measured at the end of the term: the owner deletes the term's classes and posts after exams, so the next term starts from zero. No list needed a second page, so live pagination is still untested. |
| V-21 | The sign-in project `al-safwa-signin` is separate from the reader project, External, published to Production, and asks only for `openid`, `email`, and `profile`. It has one Web client with `http://localhost` and `http://localhost:8000` as JavaScript origins and no redirect URI. Its Audience page states that the 100-user cap applies only to unapproved sensitive or restricted scopes. | Live | 2026-12-26, checked from the owner's screenshot of the Audience page. The client ID is stored in `~/.config/al-safwa/signin-client-id`, outside the repository. The public privacy policy gained a sign-in section the same day. No sign-in has run yet. |
| V-22 | Sign-in verifies the Google ID token's signature, audience, issuer, expiry, verified email, and a one-time nonce, and refuses a web sign-in from another origin. Parent sessions last 120 days and administrator sessions 12 hours. Only the administrator extends parent sessions, never past one year from the Google sign-in, and each extension is audited without emails. Sign-out, revocation, and disabling take effect on the next request. Cookie requests that change state need the assistant's origin. Only hashes of session tokens and nonces are stored, emails and names are encrypted, and tokens never reach responses or logs except the Android sign-in reply. The reader routes need the administrator role when sign-in is on, and homework follows the session and current grants. Migration `0002` matches the models and enforces roles, statuses, clients, unique tokens, and cascades. | Simulated | [test_auth.py](../../apps/api/tests/test_auth.py), 20 tests, signing fake ID tokens with a test key and verifying them with the real `google-auth` code, and [test_database.py](../../apps/api/tests/test_database.py). Removing the nonce check, the one-year cap, the origin check, the 12-hour administrator limit, the verified email check, the revocation check, or the parent-only extension rule makes the matching tests fail. Live run in V-23. |
| V-23 | Live sign-in with real Google accounts through the local sign-in page. The first account signed in as a parent with a 120-day session. The local `promote` command made it administrator and revoked its session, so the next request returned 401; after signing in again it was administrator with a 12-hour session. Two more accounts signed in as parents, and their administrator requests returned 403. The administrator extended one parent by 365 days: the reply was 1 extended and 1 capped, the session now ends exactly one year after its Google sign-in, and one audit event records the actor, the target, and the counts. Sign-out revoked each session on the server, and the next request returned 401. | Live | 2026-12-26 at commit `3ab687d`, against `al_safwa_dev` after migration `0002` was applied. Three Google accounts, all the owner's. Checked from the owner's screenshots and from database rows showing only IDs, roles, times, and audit details. Not run live: the Android reply, extension of all parents or until a date, revoking or disabling a user from the administrator routes, and refusal of another origin. |

## Open Items

| ID | Item | Planned check |
|---|---|---|
| U-01 | Which Classroom timestamp represents publication: `creationTime` or `scheduledTime`. | The 2.4 run found no `scheduledTime` on any of 16,169 posts, including 67 drafts. Either teachers do not schedule posts, or the field is cleared on publication. Next: a teacher schedules one test post, and the measurement runs again before and after it publishes. |
| U-02 | Course coverage across the four accounts and the unique course count from this repository's tools. | Closed 2026-12-26: 297 unique active courses, all readable (V-20). Classroom Manager reported 292; the difference is not explained yet. |
| U-03 | Full sync duration and Classroom quota use. | Closed 2026-12-26: 8 minutes 9 seconds for a full end-of-term read, 899 requests, no 429 responses (V-20). |
| U-04 | `classroom.coursework.students.readonly` works for all four accounts. | All four accounts granted it at linking on 2026-12-26 (V-18). Reads are checked in Phase 2.4. |
| U-05 | Refresh tokens still work more than 7 days after linking in Production. | P2-06 on 2027-01-03, eight days after linking |
| U-06 | Google sign-in and session storage work on the Android APK. | Phase 2.6, T-01 |
| U-07 | Pilot parents can open original Classroom links with their own accounts. | Pilot, T-02 |
| U-08 | The Drive scope and a live read of the approved folder. | Phase 5 |
| U-09 | Text extraction from scanned PDFs. | Phase 5 |
| U-10 | The weekly summary, holiday handling, and posts published on Friday or Saturday. | Not implemented. The holiday rule still needs the owner's decision. |
| U-11 | Four-part names typed by parents match the term student list despite spacing and common Arabic spelling variants, without accepting a different name part. | Phase 3 with synthetic names, then the pilot |
| U-12 | Class invite links open the join screen in the Classroom app on Android and iPhone, and joining by class code with the plus (+) button works for personal Gmail accounts. | Pilot, T-07 |
| U-13 | Which Google account joins the classes, the parent's or the child's. | Owner decision. See the open questions in Sign-in and Invitations. |
| U-14 | The sign-in project's user cap counter stays at 0 after real parent sign-ins, confirming that basic scopes are not capped. | Three accounts signed in on 2026-12-26 (V-23). The owner still needs to check the counter on the Audience page of `al-safwa-signin`, and again after the first parents sign in. |

## Phase 2 Checks

Fill in the result, date, and commit as each check runs.

| ID | Check | Milestone | Result |
|---|---|---|---|
| P2-01 | The assistant's dedicated Cloud project has a Web client and shows the publishing status "In production" with the scopes listed in Google integrations, including `openid`. | 2.1 | Passed 2026-12-26. The first report of "In production" was wrong: the app was still in Testing, and the first link attempt failed with `403 access_denied`. **Publish app** stayed disabled until the Branding page had a public home page and privacy policy on an authorized domain. After they were added the owner published the app, and the next link showed the unverified app warning as expected. At linking Google granted exactly the five scopes under their current names, so the older scope alias was not needed. |
| P2-02 | The client secret is stored outside the repository, and `git status` shows no secret file. | 2.1 | Passed 2026-12-26 at commit `5f2ec06`: the client file is in `~/.config/al-safwa/`, with folder mode 700 and file mode 600. No copy is left in Downloads, and the repository holds no secret file. |
| P2-03 | Migrations apply and roll back on a local test database. | 2.2 | Passed 2026-12-26: see V-15 and V-16. |
| P2-04 | Simulated linking rejects bad state, wrong scopes, a missing refresh token, and duplicate accounts. | 2.3 | Passed 2026-12-26: see V-17. |
| P2-05 | All four accounts show `linked` after one consent each. | 2.3 | Passed 2026-12-26 at commit `87cd48a`: see V-18. |
| P2-06 | A refresh succeeds eight days after linking. | 2.3 | Pending. Due on 2027-01-03. |
| P2-07 | The first live measurement records course and post counts and duration, with no post text stored. | 2.4 | Passed 2026-12-26 at commit `832bb69`: see V-20. |
| P2-08 | Expired or revoked sessions and revoked grants are denied on the next request. | 2.5 | Passed 2026-12-26: revoked sessions live after sign-out and promotion (V-23); expired sessions, the one-year cap, disabled users, and revoked grants simulated (V-22). |
| P2-09 | T-01: the same synthetic account gets the same answers on web and on the APK. | 2.6 | Pending |
| P2-10 | The built web bundle and APK contain no client secret or server key. | 2.6 | Pending |
