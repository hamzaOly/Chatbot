# Phase 2 Plan: Reader Accounts, Foundation, and Sign-in

[Delivery plan](DELIVERY_PLAN.md) · [Google integrations](../architecture/GOOGLE_INTEGRATIONS.md) · [Privacy and access control](../security/PRIVACY_AND_ACCESS_CONTROL.md) · [Verification record](../testing/VERIFICATION.md)

**Status:** Milestones 2.1 to 2.4 are complete. The four reader accounts were linked and the first live measurement ran on 2026-12-26. The eight-day refresh check (P2-06) is due on 2027-01-03. The remaining milestones are planned and not implemented. Each milestone starts only after the owner approves it. Installations, database migrations, and reads of real school accounts need separate approval when they come up.

## Goal

Replace manual access tokens with a one-time link for each of the four reader accounts. Measure a real read of all courses. Then build the database, Google sign-in, four-month sessions, and the web and Android clients. The phase ends when T-01 passes for synthetic data: the same account gets the same answer on web and on the APK, and neither client contains credentials.

## Order

Reader account linking comes first. Without it there is no automatic sync, and phase 1 still lacks real coverage and sync duration figures. Those figures decide whether the [sync schedule](../architecture/GOOGLE_INTEGRATIONS.md#classroom-synchronization-schedule) holds. Sign-in and the clients follow.

| Milestone | Owner actions | Installs | Migrations | Real school data |
|---|---|---|---|---|
| 2.1 Google Cloud setup (completed 2026-12-26) | Yes | None | None | None |
| 2.2 Database foundation (completed 2026-12-26) | Approve | PostgreSQL, Python packages | First migration | None |
| 2.3 Reader account linking (code complete; live linking pending) | Link four accounts | None | None | Tokens only |
| 2.4 First live measurement | Approve the run | None | None | Counts only |
| 2.5 Google sign-in and sessions | Second Cloud project | `google-auth` | One | None |
| 2.6 Web client and APK | Android device, signing key | Node.js, React, Capacitor | None | None |

All Google Cloud items used here are free. Any paid service will be presented with its price before approval.

## 2.1 Google Cloud Setup

The owner does this from their own Google account. No code is involved.

1. Create a new Google Cloud project for the assistant, separate from Classroom Manager.
2. Enable the Google Classroom API.
3. Configure the consent screen as External and add every scope in [Google integrations](../architecture/GOOGLE_INTEGRATIONS.md#reader-account-authorization), including `openid`.
4. Create an OAuth client of type Web application. Add the redirect URI `http://127.0.0.1:8000/admin/reader-accounts/callback` for local development.
5. Publish the app to Production. **Publish app** stays disabled until the Branding page has a public home page and a privacy policy whose domain is listed under Authorized domains. Google will show an unverified app warning on consent. This is expected.
6. Save the downloaded client file outside the repository in `~/.config/al-safwa/`, with the folder readable only by the owner. Never paste the secret into chat, the repository, or logs.

**Done when:** the Web client exists, the publishing status reads "In production", and the secret is stored outside the repository.

**Result:** completed on 2026-12-26. The owner created the project and the Web client. The client file is in `~/.config/al-safwa/` with owner-only permissions. The "In production" status was first reported too early: the app was still in Testing, and the first link attempt in 2.3 failed with `403 access_denied`. After a home page and privacy policy were published on GitHub Pages and added to Branding, the owner published the app the same day. The scope list was confirmed when the accounts were linked in 2.3.

## 2.2 Database Foundation

**Installs needing approval:** PostgreSQL from the Ubuntu packages, and the Python packages SQLAlchemy, Alembic, psycopg, and cryptography. Each will be added to [requirements.txt](../../apps/api/requirements.txt).

**Files:** `apps/api/app/db.py` for the connection, `apps/api/app/models.py` for the tables, `apps/api/alembic/` for migrations, and `apps/api/app/crypto.py` for token encryption.

**First migration (needs approval):**

| Table | Contents |
|---|---|
| `reader_account` | Account number 1 to 4, Google subject ID, a label set by the administrator, status (`linked` or `reconnect_required`), encrypted refresh token, granted scopes, linked and last refresh times. |
| `oauth_state` | A SHA-256 hash of the one-time sign-in state, the encrypted PKCE verifier, the account number, and a short expiry. The verifier is encrypted rather than hashed because Google needs the original value during the code exchange. |
| `sync_run` | Start and end time, status, and per-account counts. It stores no post text. |

Refresh tokens are encrypted with a key read from the `READER_TOKEN_KEY` environment variable, kept outside the repository. While the database and key share one machine this protects mainly against leaked backups and database dumps. Hosting will move the key to a secret store.

**Tests:** migrations apply and roll back on a local test database, encryption round-trips, and a token never appears in an object's text form or in logs.

**Result:** completed on 2026-12-26. The owner installed PostgreSQL 18.7 and created `al_safwa_dev` and `al_safwa_test`. SQLAlchemy 2.1.10, Alembic 1.20.1, psycopg 3.3.11, and cryptography 49.0.0 are installed. Migration `0001` is applied to `al_safwa_dev`. The key file was created with owner-only permissions. 16 new tests pass, and 49 in total.

## 2.3 Reader Account Linking

Until the administrator can sign in (2.5), these routes are served only on `127.0.0.1` and require a temporary `ADMIN_SETUP_KEY` bearer value, as the Classroom probe does today. Milestone 2.5 replaces that key with the administrator role.

| Route | Behavior |
|---|---|
| `POST /admin/reader-accounts/{number}/link` | Creates a one-time state and PKCE verifier and returns the Google authorization URL with offline access and forced consent. |
| `GET /admin/reader-accounts/callback` | Checks the state, exchanges the code, and accepts the grant only when the scopes match exactly and a refresh token is present. Rejects an account already linked under another number. Stores the encrypted token. |
| `GET /admin/reader-accounts` | Lists number, label, status, and link time. Never returns a token. |
| `DELETE /admin/reader-accounts/{number}` | Revokes the token at Google and deletes the record. |

When a refresh returns `invalid_grant`, the account becomes `reconnect_required` and the other accounts continue.

**Simulated tests:** a missing, reused, or expired state is rejected. Missing, extra, or write scopes are rejected. A missing refresh token is rejected. Linking the same Google account twice is rejected. `invalid_grant` marks only that account. No response or log line contains a token.

**Owner live check:** link each of the four accounts once and confirm the unverified warning appears and the status reads `linked`. Eight days later, confirm a refresh still succeeds. That proves the Production status removed the 7-day limit.

**Result:** on 2026-12-26 the routes, the linking logic, and refresh handling were implemented in `app/google_oauth.py` and `app/reader_accounts.py`. No new migration was needed. 26 new tests pass, 75 in total. The same day the four accounts were linked live, one consent each. All four hold exactly the five required scopes, and a refresh succeeded for each. The older scope alias was not needed. The eight-day refresh check is due on 2027-01-03 (P2-06).

## 2.4 First Live Measurement

**Goal:** before building the real sync, measure what it will face: how many courses the four accounts cover, how many posts exist, how long a full read takes, and which timestamps Google provides. The results answer U-01, U-02, and U-03 in the [verification record](../testing/VERIFICATION.md) and set the real sync schedule in phase 4.

**Approvals:** the school's authorization to read the four accounts, the code, and the live run itself. No installation and no new migration are needed: the `sync_run` table from 2.2 holds the results.

### What is read

The command never receives post text. Every Classroom request names the fields it needs, so Google returns no titles, descriptions, links, or attachments.

| Step | Request | Fields returned |
|---|---|---|
| Courses, all | `courses` for each account, every state | `id`, `courseState` |
| Courses, taught | `courses?teacherId=me&courseStates=ACTIVE` for each account | `id` |
| Posts | announcements, coursework, and materials for each unique active course, published and draft states | `id`, `courseId`, `state`, `creationTime`, `scheduledTime`, `updateTime` |

Each unique active course is read once, through the first account that lists it. If that account gets 403 or 404, the next account that lists the course is tried. Course names are not requested.

### What is recorded

All figures are counts, stored in one `sync_run` row and printed to the terminal:

- courses per account, by state, and the taught active courses per account
- unique active courses, and how many are visible to one, two, three, or four accounts
- active courses that no account can read, as a count
- posts per type and state
- posts with `scheduledTime`, and how far it falls from `creationTime` (same minute, later, or missing)
- published posts created in the last 7 and 30 days, to estimate the daily sync volume
- total duration, duration per account and per post type, request count, retries, and responses by HTTP status

Course IDs of failed reads are stored only in the local database, for follow-up, and never in the repository or the terminal output. The run status is `succeeded`, `partial` when some courses or one account failed, or `failed` when nothing could be read.

### Behavior

- Access tokens come from the stored refresh tokens through `ReaderLinking.access_token`. An account that needs reconnection is skipped and reported, and the other accounts continue.
- Requests run one at a time. Parallel reads wait until the first figures show they are needed.
- 429 and 5xx responses are retried up to four times, waiting 1, 2, 4, and 8 seconds, or the `Retry-After` value when Google sends one.
- Pagination uses the existing checks: a repeated page token stops the read and counts as a failure.
- The command takes `--accounts 1 2 3 4` to measure a subset, and prints nothing but counts and durations.

**Files:** `apps/api/app/sync_measure.py` for the command and `apps/api/tests/test_sync_measure.py` for its tests. The existing `classroom.py` reader stays unchanged, because it reads post text for the homework path.

### Simulated tests

With synthetic responses through `httpx.MockTransport`:

- every request names its fields, and no title, text, or link reaches the counts even when the simulated response includes them
- pagination, and courses seen by several accounts counted once
- the fallback account after 403 or 404
- retries with `Retry-After` and the backoff limit, using a fake sleep
- an account marked for reconnection gives `partial` while the others continue
- the `sync_run` row moves from `running` to its final status with the expected counts

### Owner live run

1. Confirm the school's authorization.
2. Run `python -m app.sync_measure` once from `apps/api`.
3. Record the counts in the verification record. Compare the active course count with the 292 courses reported by Classroom Manager.

U-01 is only partly answered by counts. Settling which timestamp marks publication also needs one known scheduled post: a teacher schedules a post for a set time, and the next run compares both timestamps.

**Done when:** P2-07 passes, the figures are recorded, and U-02 and U-03 are closed or have a stated follow-up.

**Result:** on 2026-12-26 the owner confirmed the school's authorization to read the four accounts. The command is implemented in `app/sync_measure.py`, and 12 new tests pass, 87 in total. The live run the same day read all 297 unique active courses in 8 minutes 9 seconds, with 899 requests and no failures or retries. The figures are in V-20 of the verification record. They describe the end of a term: the owner deletes the term's classes and posts after exams, so post volume restarts each term. The planned sync times leave ample room for an 8-minute read, so parallel reads are not needed. U-01 stays open until a known scheduled post is measured.

## 2.5 Google Sign-in and Sessions

The owner creates a second Google Cloud project for user sign-in with only `openid`, `email`, and `profile`. That project needs no verification, and its tokens have no 7-day limit.

**Install needing approval:** `google-auth`, used to verify Google ID tokens.

**Planned behavior:**

- Verify the ID token's signature, audience, issuer, and expiry, then find or create the user by Google subject ID.
- Issue a random session token valid for 120 days and store only its hash. Revoke it on sign-out or by the administrator.
- Check grants on every request. Revoking a grant takes effect on the next request even though the session is still valid.
- Web uses a secure, HTTP-only, SameSite cookie. The Android client keeps the session in secure device storage.
- Replace `ADMIN_SETUP_KEY` with the administrator role.

The migration adds `app_user` and `session`. Parent, student, and grant records use synthetic data only in this phase. Family links, name verification, and guided Classroom enrollment come in phase 3 on top of this sign-in.

**Simulated tests:** wrong audience or issuer and expired ID tokens are rejected. Expired and revoked sessions are rejected. A revoked grant denies the next request. A session from one user never reaches another user's children.

## 2.6 Web Client and APK

**Installs needing approval:** Node.js LTS and the React (via Vite) and Capacitor packages in `apps/client/`.

**Owner actions:** create an Android OAuth client in the sign-in project with the APK signing key fingerprint, and provide an Android device for installation.

**Steps:**

1. Build a minimal chat page that signs in with Google and asks the existing homework endpoint about a synthetic child.
2. Package it with Capacitor and install the APK.
3. Test Google sign-in on Android early. It may need a native plugin, which ADR-002 flags as a risk.

**Tests:** T-01 with synthetic data. The same account gets the same answers on web and APK. A search of the built web bundle and APK finds no client secret or server key.

## Risks

- The unverified app warning may worry the people approving the reader accounts. Only those four accounts see it, not parents.
- If Google later requires verification for these scopes, the fallback is the verification process. Restricted Drive scopes would need a heavier security assessment.
- Losing `READER_TOKEN_KEY` or `ADMIN_SETUP_KEY` means relinking the accounts. That costs time but exposes no data.
- Hosting is still open. The production redirect URI, cookie domain, and secret store wait for that decision.

## Out of Scope

Storing real post content and the scheduled sync job (phase 4), the term student list upload, class invite links and codes, family links, name verification, and guided Classroom enrollment (phase 3), the Drive scope and document retrieval (phase 5), and the language model.
