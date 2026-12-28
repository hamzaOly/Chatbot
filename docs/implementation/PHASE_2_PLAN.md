# Phase 2 Plan: Reader Accounts, Foundation, and Sign-in

[Delivery plan](DELIVERY_PLAN.md) · [Google integrations](../architecture/GOOGLE_INTEGRATIONS.md) · [Privacy and access control](../security/PRIVACY_AND_ACCESS_CONTROL.md) · [Verification record](../testing/VERIFICATION.md)

**Status:** Milestones 2.1 to 2.5 are complete. The four reader accounts were linked, the first live measurement ran, and Google sign-in passed its live check on 2026-12-26. The eight-day refresh check (P2-06) is due on 2027-01-03. The web part of milestone 2.6 is implemented, and the APK is pending. Each milestone starts only after the owner approves it. Installations, database migrations, and reads of real school accounts need separate approval when they come up.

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

Refresh tokens are encrypted with a key read from the `READER_TOKEN_KEY` environment variable, kept outside the repository. While the database and key share one machine this protects mainly against leaked backups and database dumps. On the [school's computer](../decisions/ADR-004-hosting.md) the keys stay in files that only the assistant's account can read.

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

**Goal:** parents, staff, and the administrator sign in once with Google and receive the assistant's own session. The administrator can extend parent sessions. The administrator role replaces `ADMIN_SETUP_KEY`. Family links and child verification come in phase 3 on top of this sign-in.

**Approvals, each when it comes up:** the second Cloud project (the owner's console work), installing `google-auth` and `requests`, the privacy policy update on the public site, migration `0002`, and the live sign-in check.

### Owner Setup in Google Cloud

The owner does this from their own Google account, as in 2.1. No code is involved.

1. Create a second Google Cloud project for sign-in, separate from `al-safwa-assistant`. The reader project keeps its 100-user cap for unverified apps. A project that asks only for basic scopes needs no verification, so parents are not capped.
2. Configure the consent screen as External with only `openid`, `email`, and `profile`. Do not upload a logo, because a logo requires verification.
3. Fill in Branding with the same home page, privacy policy, and authorized domain as the reader project. Then publish to Production.
4. Create a Web application client. Add `http://localhost:8000` as an authorized JavaScript origin for local development. Sign-in uses no client secret. The Android client follows in 2.6.
5. Store the client ID outside the repository in `~/.config/al-safwa/`. The client ID is not secret, but the hosted address and the Android client depend on it.

**Privacy policy:** the public policy describes only the reader accounts today. Before parents sign in, it gains a section on sign-in: the name, email address, and Google account ID the assistant receives, why it keeps them, the session length and extensions, and how to sign out or ask for deletion. The owner reviews the text before it is published.

### Sign-in Flow

1. The client asks the server for a one-time nonce. The server keeps only its hash, for 10 minutes.
2. The client shows the Google sign-in button with that nonce. The web uses Google Identity Services, and the APK uses Android's Credential Manager in 2.6. Both return a Google ID token whose audience is the Web client ID.
3. The client sends the ID token to `POST /auth/google`. The server verifies the signature against Google's keys and checks the audience, issuer, expiry, verified email, and nonce. It consumes the nonce, so a captured ID token cannot be replayed.
4. The server finds or creates the user by Google account ID and issues a random session token. It stores only the token's hash.
5. The web receives the session in a secure, HTTP-only, SameSite=Lax cookie. The APK receives it in the response body and keeps it in secure device storage. Neither client stores Google tokens.

### Sessions and Extensions

| Rule | Value |
|---|---|
| Parent session | 120 days from the Google sign-in. |
| Extension | Only the administrator extends, for one user or for all parents at once, by a number of days or to a date. |
| Cap | One year from the Google sign-in that created the session. An extension past the cap stops at the cap, and the result says how many sessions reached it. |
| After the cap | The user signs in with Google again, which starts a new session and a new cap. |
| Administrator session | 12 hours. Staff session length stays open. |
| Every request | The session must exist, be unrevoked and unexpired, and belong to an active user. Grants are checked separately on every request. |

Sign-out revokes the current session. The administrator can revoke all sessions of a user or disable the user. Each extension, revocation, and role change is recorded in an audit table with the acting administrator, the action, a count, and the time, without names or emails.

### Data

Migration `0002` adds four tables:

| Table | Contents |
|---|---|
| `app_user` | Google account ID (unique), role (`parent`, `staff`, or `admin`), status (`active` or `disabled`), encrypted email and name, creation and last sign-in times. |
| `user_session` | Token hash (unique), user, client (`web` or `android`), Google sign-in time, expiry, revocation time, and the last use, updated at most once a day. |
| `sign_in_nonce` | Nonce hash and expiry. |
| `audit_event` | Acting user, action, counts, and time. |

Email and name are encrypted with the same key as the reader tokens, because users are found by Google account ID and never by email.

### Routes

| Route | Access | Behavior |
|---|---|---|
| `POST /auth/nonce` | Anyone | Returns a one-time nonce. |
| `POST /auth/google` | Anyone with a valid ID token | Signs in and issues the session. |
| `POST /auth/sign-out` | Signed in | Revokes the current session. |
| `GET /me` | Signed in | Returns the role and display name. |
| `GET /admin/sessions` | Administrator | Lists sessions with masked emails, expiry, and cap. |
| `POST /admin/sessions/extend` | Administrator | Extends one user's sessions or all parent sessions, up to the cap. |
| `POST /admin/users/{id}/revoke-sessions` | Administrator | Revokes all of a user's sessions. |
| `POST /admin/users/{id}/disable` | Administrator | Disables the user and revokes their sessions. |

State-changing routes accept a web request only from the assistant's own origin. The reader account routes move from `ADMIN_SETUP_KEY` to the administrator role; the Google callback stays as it is. The homework endpoint takes the parent from the session instead of a bearer value and still checks the parent's grants on every request.

**First administrator:** the owner signs in once, then runs a local command, `python -m app.users promote`, that lists recent sign-ins with masked emails and makes the chosen user the administrator. Nothing in the repository names the administrator.

**Files:** `app/auth.py` for ID token verification, sessions, and routes, `app/users.py` for the promotion command, a migration in `alembic/versions/`, and tests for each.

### Simulated Tests

- An ID token with a wrong audience or issuer, an expired token, an unverified email, a bad signature, or a missing, expired, or reused nonce is rejected.
- Only the token hash is stored, and no response or log line contains a session token or an ID token.
- Expired, revoked, and capped sessions, and sessions of disabled users, are rejected on the next request.
- An extension never passes one year from the Google sign-in, reports the sessions it capped, and is audited. A non-administrator cannot extend.
- A revoked grant denies the next request. A session from one user never reaches another user's children.
- A web request from another origin cannot change state.
- The reader routes refuse a parent session and accept the administrator.

### Owner Live Check

Using a local sign-in page that is served only when switched on, like the homework demo:

1. Sign in with a personal Google account and see the role and name from `GET /me`.
2. Promote that account to administrator and sign in again.
3. In a private window, sign in with a second Google account as a parent. As the administrator, extend that parent's session by 365 days and see the new expiry stop at the cap. Administrator sessions are not extendable.
4. Sign out and confirm the next request is refused.

**Done when:** P2-08 passes, and the live check succeeds with a real Google account.

**Result:** on 2026-12-26 the owner created `al-safwa-signin`, published it to Production with only the three basic scopes, and created the Web client. The client ID is stored outside the repository. The Audience page shows a 100-user counter, but its text says the cap applies only to unapproved sensitive or restricted scopes; U-14 confirms this after real sign-ins. The public privacy policy now describes parent and staff sign-in. `google-auth` 2.63.7 and `requests` 2.34.2 are installed. The code is implemented in `app/auth.py`, `app/users.py`, `app/signin_demo.html`, and migration `0002`, tested only on the test database: 21 new tests pass, 108 in total. Migration `0002` was applied to `al_safwa_dev` the same day. The live check passed with three of the owner's Google accounts (V-23): sign-in, promotion with session revocation, 403 for parents on administrator routes, a 365-day extension stopped at the one-year cap and audited, and sign-out refused on the next request. P2-08 passed. Still open: the cap counter check (U-14) and the Android reply, which is checked in 2.6.

## 2.6 Web Client and APK

**Installs needing approval:** Node.js LTS and the React (via Vite) and Capacitor packages in `apps/client/`.

**Owner actions:** create an Android OAuth client in the sign-in project with the APK signing key fingerprint, and provide an Android device for installation.

**Steps:**

1. Build a minimal chat page that signs in with Google and asks the existing homework endpoint about a synthetic child.
2. Package it with Capacitor and install the APK.
3. Test Google sign-in on Android early. It may need a native plugin, which ADR-002 flags as a risk.

**Tests:** T-01 with synthetic data. The same account gets the same answers on web and APK. A search of the built web bundle and APK finds no client secret or server key.

**Result so far:** on 2026-12-27 the web part was implemented in `apps/client/`, with `GET /children` in `app/main.py` and the local app in `app/client_demo.py`. Arabic is the default language. Node.js 26.15.1, React 19.3.1, and Vite 8.4.6 are installed. The same day the owner signed in with a real Google account and saw all three homework outcomes. The lessons question and the typed conversation were then added at the owner's request. 18 client tests and 115 API tests pass (V-24). Still open: an owner check of lessons, typed questions, and sign-out on the page, Capacitor, the Android tools, the Android OAuth client, and the APK.

## Risks

- The unverified app warning may worry the people approving the reader accounts. Only those four accounts see it, not parents.
- If Google later requires verification for these scopes, the fallback is the verification process. Restricted Drive scopes would need a heavier security assessment.
- Losing `READER_TOKEN_KEY` or `ADMIN_SETUP_KEY` means relinking the accounts. That costs time but exposes no data.
- Hosting is decided in [ADR-004](../decisions/ADR-004-hosting.md). The public address and the redirect URI follow with the domain. Every update has to follow the [rules for updating the site](../decisions/README.md#an-open-page-offers-a-newer-version).

## Out of Scope

Storing real post content and the scheduled sync job (phase 4), the term student list upload, class invite links and codes, family links, name verification, and guided Classroom enrollment (phase 3), the Drive scope and document retrieval (phase 5), and the language model.
