# MVP Delivery Plan

[MVP scope](../requirements/MVP_SCOPE.md) · [Acceptance criteria](../requirements/ACCEPTANCE_CRITERIA.md) · [Test plan](../testing/TEST_PLAN.md)

The schedule is flexible. Each transition requires the owner's approval. Source paths below refer to the planned implementation where files do not yet exist.

## 1. Validate Integrations and Feasibility

- **Goal and scope:** Verify Classroom and Drive reads and Google sign-in for web and Android. Assess effort and cost.
- **Files and components:** `docs/architecture/`, `docs/decisions/`, and approved probes in `apps/api/` and `apps/client/`.
- **Prerequisites:** Approval to start, school authorization for all four accounts, and examples without personal data.
- **Steps:** Inventory courses, test the three post types and ambiguous mappings, try Google sign-in and opening links, and compare hosting costs and limits.
- **Tests and acceptance:** Preliminary checks against T-01, T-02, and T-05. Record read coverage from the four accounts and any gaps.
- **Risks and approval:** Google scopes, inconsistent course names, and link access. Review results and approve the application foundation.

## 2. Application Foundation and Sign-in

- **Goal and scope:** Set up React, Capacitor, FastAPI, PostgreSQL, and Google sign-in.
- **Files and components:** `apps/client/`, `apps/client/android/`, `apps/api/`, and PostgreSQL schema.
- **Prerequisites:** Integration review and approved development setup. Installations and migrations need approval.
- **Steps:** Connect both clients to the server, add Google sign-in and sessions, and verify permissions on server requests.
- **Tests and acceptance:** Use T-01 to verify sign-in and equivalent responses for one account. Check that the clients contain no service credentials.
- **Risks and approval:** Google setup, APK build requirements, and platform session behavior. Review the foundation before using real records.

## 3. Dashboard, Invitations, and Records

- **Goal and scope:** Implement invitations, family and staff grants, verification records, and student registration.
- **Files and components:** Admin interface in `apps/client/` and authorization, invite, and import code in `apps/api/`.
- **Prerequisites:** Approved Excel template, update and duplicate policy, invitation expiry, and retention policy.
- **Steps:** Validate Excel imports, manage grants, prepare invitations after successful matches, and implement approval for invitations to mothers.
- **Tests and acceptance:** T-06 through T-08 and the import portion of T-09. Confirm denials, the same-student number match, and manual sending.
- **Risks and approval:** Conflicting records, incorrect invite use, and stale access. Approve the behavior before enabling section content.

## 4. Lessons, Homework, and Summaries

- **Goal and scope:** Synchronize courses and deliver section-based answers, daily and weekly summaries, and the archive.
- **Files and components:** Classroom jobs and summary rules in `apps/api/`, plus chat, mappings, and archive in `apps/client/`.
- **Prerequisites:** Account coverage, approved course mappings, the school calendar, and remaining post-edit rules.
- **Steps:** Sync by post ID, report coverage, implement the 18:00 and 09:00 boundaries and Thursday exception, and retain source links.
- **Tests and acceptance:** T-02 through T-04 and T-08. Verify boundaries, deduplication, and archive restrictions.
- **Risks and approval:** Google outages and partial synchronization. Review representative summaries before extending chat to general information.

## 5. General Documents and Statistics

- **Goal and scope:** Answer from Drive with citations and display generalized question statistics.
- **Files and components:** Document ingestion and retrieval in `apps/api/`, citations and statistics in `apps/client/`.
- **Prerequisites:** Approved documents without personal data and an official school phone number. Approve any provider or paid cost after evaluation.
- **Steps:** Extract and index text, evaluate retrieval quality, show citations and the fallback, and generalize question wording before counting.
- **Tests and acceptance:** T-05, T-09, and T-10. Review answers in all three supported language forms and confirm personal data is excluded from model requests.
- **Risks and approval:** Unreadable PDFs, query variation, and missing sources. Approve the answer evaluation before the pilot.

## 6. Limited Pilot and Delivery

- **Goal and scope:** Connect all school sections and release web and an installable APK to a small group.
- **Files and components:** Web, Android APK, backend, jobs, dashboard, and results in `docs/testing/`.
- **Prerequisites:** Approved hosting, privacy and retention decisions, critical authorization checks, and pilot participant selection.
- **Steps:** Deploy the pilot, install the APK, try real links and chat, and measure after-school peak behavior.
- **Tests and acceptance:** Repeat critical checks, run T-11, and record results and issues before expansion.
- **Risks and approval:** Traffic spikes, source outages, and Android device differences. The administrator approves expansion after reviewing the pilot.
