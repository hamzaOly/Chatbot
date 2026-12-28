# Google Integrations

[Architecture](SYSTEM_OVERVIEW.md) · [Course mapping](../workflows/ADMIN_OPERATIONS.md)

| Integration | Planned behavior |
|---|---|
| Google sign-in | The server verifies the Google identity and applies local invitations and grants. Sign-in identity is separate from the school reader accounts. |
| Classroom | Four authorized school accounts grant read access to published announcements, assignments, and course materials. Keep each post's source ID, publication time when verified, link, and relevant text. |
| Drive | Read Google Docs and PDFs from one approved folder. Process updates and removals as sources change. |

The class links file maps each course to a grade, section, and subject. The course is recognized by its link, so renaming a class does not change its mapping. The administrator corrects unclear names in the file. When accounts overlap, each course is read once. Posts of unmapped courses are never requested.

Posts are stored by source ID and original publication time, so repeated synchronizations do not duplicate them. The [phase 4 plan](../implementation/PHASE_4_PLAN.md) has the rules for homework, lessons, announcements, and publication time. Verify that pilot parents can open Classroom links with their own accounts. The first version reads published text. Non-text attachments require separate evaluation.

## Classroom Synchronization Schedule

A server job reads the four reader accounts and stores posts in the database. Chat answers read the stored posts and never call Classroom during a request. This keeps answers fast during the after-school peak. School-local times in `Asia/Amman` apply. The school day ends at 14:00.

| Time | Purpose |
|---|---|
| 08:30 | Capture evening posts before the summary switches at 09:00. On Friday this includes Thursday posts until midnight. |
| 14:30 | Make the day's posts available before the after-school question peak. |
| 18:05 | Capture posts up to the 18:00 cutoff so the day's summary is final. |

The three reads run every day, also on Fridays, Saturdays, and holidays, because teachers publish on these days too.

On the school's computer a [timer](../../deploy/README.md#what-runs) starts the read at these times and after every start of the computer. Until that computer is set up, the read is a local command. A failed or partial sync keeps the previous stored data, and answers name the affected subjects as not checked. A read that failed is repeated until it succeeds. Posts published between syncs appear at the next run. This is the initial schedule. Measure coverage and sync duration, then adjust the interval if needed.

## Reader Account Authorization

The four reader accounts are personal Gmail accounts, not Google Workspace accounts. Internal consent screens and domain-wide delegation are therefore unavailable.

- The reader client is a Web application client in a dedicated Google Cloud project for the assistant, separate from Classroom Manager. Each account approves this client once, even if it already approved Classroom Manager.
- Each reader account approves the server-side Web OAuth client once. The server stores its refresh token encrypted and renews access tokens automatically.
- The client requests only `openid` and these read-only scopes: `classroom.courses.readonly`, `classroom.announcements.readonly`, `classroom.coursework.students.readonly`, and `classroom.courseworkmaterials.readonly`. `openid` lets the server tell the four accounts apart. Reject a grant that adds or omits a scope or includes write access. Choose the narrowest Drive scope that can read the approved folder.
- Publish the consent screen to Production. In Testing, Google expires refresh tokens after 7 days, which would require weekly re-approval. An unverified published app shows a warning on consent and allows up to 100 users with sensitive scopes, which covers the four reader accounts. Tokens issued while in Testing keep the 7-day limit, so each account approves again after publishing. Publishing requires a public home page and privacy policy on an authorized domain. They are described in the [decision log](../decisions/README.md#public-home-page-and-privacy-policy-for-the-consent-screen).
- When Google returns `invalid_grant`, mark the account as requiring reconnection, continue with the other accounts, and report the coverage gap to the administrator.

## Parent and User Sign-in

Google sign-in requests only `openid`, `email`, and `profile`. These scopes need no app verification and have no 7-day limit. Use a Google Cloud project separate from the reader accounts so the 100-user cap does not apply to sign-in. The server verifies the identity once and then issues its own session, described in [Privacy and Access Control](../security/PRIVACY_AND_ACCESS_CONTROL.md). The system stores no Google tokens for parents and never reads a parent's Classroom data.
