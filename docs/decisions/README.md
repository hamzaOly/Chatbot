# Technical Decision Log

[Project reference](../../PROJECT_MASTER_REFERENCE.md)

An architecture decision record (ADR) captures context, the decision, alternatives, and consequences.

| Record | Status |
|---|---|
| [ADR-001: Shared backend](ADR-001-shared-backend.md) | Approved |
| [ADR-002: MVP stack](ADR-002-mvp-technology-stack.md) | Approved |
| [ADR-003: Google sign-in](ADR-003-google-sign-in.md) | Approved |
| [ADR-004: Hosting](ADR-004-hosting.md) | Approved |

Add records for later decisions such as the language model provider, and semantic search if evaluation shows that it is needed.

## Multi-account Classroom probe

A local command reuses the single-course reader once per school account. It reads the
course ID and a temporary access token through hidden terminal input and prints only
aggregate counts per post type. A failed account does not stop the remaining accounts,
and the exit status reports whether every read succeeded.

The alternatives were to call the internal endpoint once per account or to read tokens
from a file. The endpoint takes one token from the server environment, so testing four
accounts would mean restarting with different credentials. A token file could be left
on disk or committed by mistake. Hidden input keeps tokens in memory for one read.

## Classroom course inventory export

A local command lists course metadata from up to four accounts with only the
`classroom.courses.readonly` scope. It merges courses by course ID, records which
accounts can see each course, and flags metadata that differs between accounts. The
output is a new CSV with owner-only permissions. The command never overwrites a file
and creates no file when any account fails, so a partial inventory cannot be mistaken
for a complete one. Formula-like cells are prefixed to prevent spreadsheet evaluation.

The alternatives were an Excel workbook or writing mappings to the database. A workbook
needs a new dependency, and spreadsheet tools open CSV directly. The database schema
does not exist yet, and mappings need school review before the application uses them.

## Phase one Drive extraction probe

Use Drive's plain-text export for a native document and the installed Poppler
`pdftotext` tool for a downloaded PDF with embedded text. Both paths check the
file's direct parent and trash status before requesting content. Injecting an HTTP
client lets the feasibility tests use local simulated responses. A separate Docs
API client and a new Python PDF dependency are unnecessary for these two samples.

## First homework answer

The FastAPI factory enables the homework route when given a local source and synthetic
parent grants. The server resolves the section from the selected child's grant and checks
the section on each returned assignment. Doing both keeps access independent of request
input and prevents a mixed source result from disclosing another section's homework.

The source reports an incomplete read explicitly. The API returns a separate
`unverified` answer so a failed read cannot be mistaken for a successful empty read.
The first implementation uses the school's local calendar date. The publication cutoff
and summary rollover rules will need a verified publication timestamp.

The alternatives were to accept a section in the request or to connect the route to the
Classroom reader directly. A request-supplied section still requires server-side grant
resolution. A direct Classroom integration requires approved course mappings and a
way to verify publication dates. The synthetic source lets the endpoint and its access
checks run locally while those dependencies are pending.

## Local homework web demo

An explicitly selected Uvicorn entry point serves the page and configures synthetic
grants and readings. This keeps demo access separate from the default API startup.
The repository has no React application yet. Serving plain HTML and JavaScript from
FastAPI avoids a second development server and package installation. The page fetches
the existing endpoint so the server remains responsible for every homework decision.

## Ordinary school-day homework timing

The synthetic homework source now supplies timezone-aware publication timestamps.
Date-only filtering could not distinguish the 18:00 cutoff from an earlier publication.
The server queries a section for the full summary interval, including the preceding
evening where applicable. Intervals include their start and exclude their end so a
post at exactly 18:00 belongs to one summary. The selected label switches at 09:00
after an ordinary school day. The API preserves the original Amman publication date.

This step models ordinary Sunday through Wednesday cutoffs against a synthetic read.
Persistent sync snapshots, holiday calendars, the Thursday weekly summary and live
publication timestamp verification remain separate delivery work.

## Friday morning Thursday summary

The 09:00 rollover now applies after every school day from Sunday through Thursday.
The 18:00 cutoff still applies only from Sunday through Wednesday. Thursday's summary
therefore includes posts until midnight and stays displayed on Friday until 09:00, as
the summary rules require. Saturday and Sunday mornings are unchanged because the
preceding day is not a school day.

The alternative was a special case for Friday morning. Separating school days from
cutoff days states both rules directly and keeps one rollover check.

A general rule for [school days and holidays](#school-days-holidays-and-days-off) later replaced
this one. Thursday and Friday morning behave as before.

## Scheduled sync, reader authorization, and parent sessions

The owner approved this workflow. A server job reads Classroom at 14:30 and 18:05 on
school days and at 08:30 on the following mornings. Chat answers come from stored
posts. The school day ends at 14:00, so the first run lands before the after-school
peak. The second run captures the 18:00 cutoff, and the third captures evening posts
before the 09:00 switch. The details are in
[Google integrations](../architecture/GOOGLE_INTEGRATIONS.md).

Calling Classroom on every question was rejected. With 200 users in the first hour it
would multiply API calls, slow answers, and expose answers to Google outages. A single
daily sync was rejected because it would miss either the after-school questions or the
evening posts before 09:00. Hourly syncs remain an option once sync duration and quota
use are measured. Since 2026-12-28 the three reads apply to
[every day](#school-days-holidays-and-days-off).

The four reader accounts are personal Gmail accounts. Each approves a Web OAuth client
once, and the consent screen is published to Production. Testing would expire refresh
tokens after 7 days. App verification is unnecessary for four users below Google's
100-user cap for unverified apps. Domain-wide delegation requires Google Workspace and
is unavailable.

Parents sign in with basic Google scopes and receive a server session that lasts up to
four months. The server checks grants on every request. Signing in to Google on every
visit adds friction. Storing Google tokens for parents is unnecessary because the system
never reads a parent's Google data. The session rules are in
[Privacy and Access Control](../security/PRIVACY_AND_ACCESS_CONTROL.md).

## Family links and guided Classroom enrollment

The one-account rule in this record was replaced on 2026-12-27. See
[One family invitation for the whole term](#one-family-invitation-for-the-whole-term).

The owner described the onboarding workflow. At the start of each term the administrator
uploads the student list with each student's full four-part name, grade, and section,
and uploads each class's invite link and class code. The administrator creates a private
family link with one seat per child and sends it to the parent. The parent signs in with
Google and gives each child's four-part name. When a name matches exactly one student,
the assistant guides the parent through installing Classroom and joining each subject.
It uses the invite link first and the class code with the plus (+) button steps when a
link fails. The steps are in [Sign-in and Invitations](../workflows/ACCESS_AND_INVITATIONS.md).

A four-part name is known to classmates and relatives, so a public link with a name check
would let anyone learn a student's section and receive its class codes. The owner chose a
private link per family. The link is bound to the first Google account that opens it, and
three failed name attempts lock it. The name confirms the child; the link is the main
protection.

The earlier student flow matched a parent phone number and needed a WhatsApp invitation
for each student. Matching students by Classroom roster email was also considered. Both
were dropped because the term student list already gives each child's section, and the
parent completes enrollment in one guided conversation. The term student list therefore
no longer requires parent phone numbers.

## Dedicated Google Cloud project for the reader client

The owner created a new Google Cloud project for the assistant instead of adding the
reader client to the Classroom Manager project. The project holds only the scopes the
assistant needs, and changes to either application cannot affect the other. Its Web
client was created and the app was published to Production on 2026-12-26.

The alternative was to reuse the Classroom Manager project. That would have published
both applications together and ended Classroom Manager's 7-day limit as well. It would
also have tied the two applications to one consent screen and one project lifecycle.
Classroom Manager stays unchanged and can be published separately.

## Database access, migrations, and token encryption

SQLAlchemy 2 defines the tables, and Alembic applies versioned migrations. psycopg 3
connects to PostgreSQL. The migration is written by hand. A test applies it to the test
database, compares the result with the models, and rolls it back. A shared naming
convention gives every constraint a fixed name, so models and migrations stay aligned.

The engine is created with `hide_parameters`. SQL logs and database errors then never
show bound values, including encrypted tokens and Google account IDs. A test confirms
that the log test fails when this setting is removed.

Refresh tokens and PKCE verifiers are encrypted with Fernet from the `cryptography`
package before they are stored. The PKCE verifier is encrypted rather than hashed,
because the server must send the original verifier to Google during the code exchange.
The phase 2 plan originally said "hash" and was corrected. The OAuth state is stored only
as a SHA-256 hash because the callback only needs to compare it. The key lives in an
owner-only file outside the repository. The loader refuses a file that other users can
read.

Local development connects through the operating system account, so no database password
exists in any file.

The alternatives were raw SQL with psycopg alone, or SQLModel. Raw SQL needs a separate
migration tool and hand-written mapping. SQLModel adds a layer over SQLAlchemy without a
need in this project. For encryption, PostgreSQL's `pgcrypto` would place the key inside
database queries. Encrypting in the application keeps the key out of the database
entirely.

## Reader account linking

Each reader account is linked through the authorization code flow with PKCE, offline
access, and forced consent, so Google always returns a refresh token. The state is a
random value stored only as a hash. It expires after 10 minutes and is deleted before the
code exchange, so a callback can never be replayed. The callback accepts the grant only
with exactly the five required scopes and a refresh token. It maps one older Classroom
scope name that Classroom Manager reported. When the four real accounts were linked on
2026-12-26, Google returned the current scope names, so the alias was not needed. It is
kept because it costs nothing and accepts only the same read-only access.

The Google account ID is read from the ID token returned by the token endpoint. OpenID
Connect allows the direct TLS connection to Google to stand in for a signature check in
this case. The issuer, audience, and expiry are still checked. This avoids adding
`google-auth` before user sign-in in milestone 2.5 needs it.

A rejected grant is revoked at Google only when that Google account is not already
linked. Google's revocation ends the whole grant for the account and client. Revoking a
second attempt by an already linked account would therefore break its working link.

The admin routes answer only loopback clients and need `ADMIN_SETUP_KEY`, a temporary key
of at least 32 characters. Milestone 2.5 replaces it with administrator sign-in. Uvicorn
runs with `--no-access-log` while linking, because the access log would record the
one-time code in the callback URL.

The alternatives were the `google-auth-oauthlib` flow helpers, and a loopback desktop
flow like Classroom Manager's. The helpers add dependencies for a short, fully tested
exchange already handled with `httpx`. A desktop flow would not carry over to the hosted
server.

## Public home page and privacy policy for the consent screen

Google kept **Publish app** disabled for the reader client until the Branding page had a
public home page and a privacy policy on an authorized domain. Without publishing, the
app stays in Testing and refresh tokens expire after 7 days. The first link attempt
failed with `403 access_denied` for this reason.

The two pages are published with GitHub Pages from a separate public repository,
`hamzaOly/al-safwa-assistant-site`, at <https://hamzaoly.github.io/al-safwa-assistant-site/>
and <https://hamzaoly.github.io/al-safwa-assistant-site/privacy.html>. The authorized
domain is `hamzaoly.github.io`. This project's repository stays private, and nothing from
it is published. The privacy policy describes only what the code does: read-only
Classroom access through the school's accounts, no rosters, submissions, or grades,
encrypted refresh tokens, and the Limited Use commitment. It must be updated whenever
the assistant's data practices change, for example when an external AI service starts
processing Classroom content.

The better long-term home is a page on the school's official website, because app
verification later requires a domain the school controls. A Google Sites page was
rejected because its domain cannot be added as an authorized domain. Adding the four
accounts as test users was rejected because it keeps the 7-day expiry.

## Count-only measurement of a full Classroom read

Before the real sync is built, one command reads every active course of the four
accounts and records only counts and durations. Each request names its fields, so Google
returns IDs, states, and timestamps but no post text, titles, links, or course names.
Nothing that identifies a student or a post leaves Google during the measurement. The
counts go to the existing `sync_run` table, so no migration was needed.

Each course is read once. An account that teaches the course is preferred, because only
teachers can list drafts, and drafts with a scheduled time help settle which timestamp
marks publication. Requests run one at a time, and 429 and 5xx responses are retried with
growing waits. Parallel reads wait until the measured duration shows they are needed.

The command needs `ADMIN_SETUP_KEY`, like the linking routes, because it is an
administrator action. The alternatives were to extend the existing course inventory or
the one-course probe. The inventory writes course names to a CSV file and the probe reads
post text, so both would collect more than the measurement needs.

## Administrator session extensions with a one-year cap

Parent sessions last 120 days. The owner wants to extend them from administration, for
example before a new term, so parents are not signed out in the middle of a term. Only
the administrator extends, for one user or for all parents. An extension never goes past
one year from the Google sign-in that created the session. After that the parent signs in
with Google again.

Two alternatives were rejected. A sliding session that restarts with every use would keep
a lost phone signed in for as long as someone opens it. Letting parents extend their own
sessions without Google would have the same effect. The cap bounds the damage of a lost or
shared device, and the administrator keeps the decision.

## Google sign-in verification and session handling

The server verifies Google ID tokens with Google's `google-auth` library, which fetches
Google's published keys and checks the signature, audience, and expiry. The server also
checks the issuer, a verified email, and a one-time nonce that it issued and stores only as
a hash. The nonce stops a captured ID token from being replayed. Writing the signature
check with a general JWT library was rejected, because key rotation and certificate
handling are easy to get wrong.

Session tokens are random and stored only as SHA-256 hashes. Emails and names are
encrypted with the reader token key, because users are found by Google account ID. The
web cookie lives until the one-year cap rather than the current expiry, so an
administrator extension needs no new cookie. The server checks the real expiry on every
request. A web request that changes state with the cookie must carry the assistant's
origin, which blocks cross-site requests in addition to SameSite=Lax.

Administrator and staff sessions last 12 hours, and only parent sessions can be extended.
Staff session length is still open and uses the administrator's length until decided.
Teachers have parent sessions with an [extra check](#a-recent-sign-in-for-teachers). A
new administrator is made by a local command on the server, so no route can grant the
role. When sign-in is on, the reader account routes need the administrator role instead
of `ADMIN_SETUP_KEY`.

## Arabic as the chat language for parents

The owner decided on 2026-12-27 that the chat speaks to parents in Arabic. Arabic is
therefore the client's default language. English stays supported, as the MVP scope requires.

Repository files are otherwise in English only, so the Arabic interface text is kept in
one translation file, `apps/client/src/locales/ar.json`. Components refer to text by key.
The alternatives were Arabic text inside components, which would spread the exception
across the source code, and Unicode escapes, which nobody can review easily.

## Web client served by the API

The first client in milestone 2.6 is a React page built with Vite and written in
TypeScript. FastAPI serves the built files, so the page and the API share one origin. The
HTTP-only session cookie then works without cross-origin rules, and Google already lists
that origin. A separate Vite development server was rejected because it needs a second
origin in Google and in the server's origin check.

`GET /children` returns the ID and name of each child in the signed-in user's current
grants, and never the section. The local app in `app/client_demo.py` gives every signed-in
user the same synthetic children, so it is a separate entry point and the default app
excludes it. It also serves the public Google client ID, which keeps the ID out of the
repository and the build.

Node.js comes from the official archive, because Ubuntu packages version 22 and Capacitor 9
needs 24 or later. Package versions are pinned, and install scripts are disabled.

## Lessons question and typed conversation without a language model

On 2026-12-27 the owner asked for a second question, what the children studied today, and
for a real conversation. `GET /children/{child_id}/lessons` uses the same grants, summary
window, and three outcomes as homework. How real Classroom posts are divided into lessons
and homework was decided later, [with the stored posts](#what-counts-as-homework-and-when-a-post-was-published).

Parents can type or use two quick buttons. Keyword rules in the client find the topic and
the child's first name. A follow-up such as "and Omar?" repeats the previous topic, and a
question without a name is about the selected child. The chat says so when it does not
understand, and when the question is about another day or an earlier week. A question about the
current week is [answered](#the-weeks-summary-in-the-chat). Typed text never leaves the browser.
The Arabic keywords are in `ar.json`, so the language exception now covers the words the chat
recognizes as well as the text it shows.

The alternative was a language model now. It would understand freer wording, but the
provider, its cost, and the privacy rules for outside requests are still open. Keyword
rules miss unusual wording and need new words over time. They can stay as a free first
step in front of a model later.

## One family invitation for the whole term

The owner decided on 2026-12-27 that a family link opens the web page as an invitation and
works until the end of the term. The father, the mother, and the student get the same
access, and any of them may join the Classroom classes. A student uses the assistant if
they have a phone. Android work is postponed, and phase 3 is planned next.

This replaces the earlier rule that bound a link to the first Google account that opened
it. That rule gave stronger protection against a forwarded link, but it needed a separate
link for every family member.

The owner approved four limits the same day. A family may have as many accounts as its
seats plus two. A new account must type the full name of a child already confirmed in the
family. The administrator adds a seat to add a child later. Access stops at the end of the
term and resumes when the child's full name matches exactly one student in the new list. A
new link for every term was rejected because it repeats the work for every family. The
details are in the [phase 3 plan](../implementation/PHASE_3_PLAN.md). Nothing is
implemented yet.

## Student list import and name lookup

The administrator's Excel file is read with `openpyxl`, because the school already works in
Excel. Exporting to CSV was rejected: it adds a manual step, and Excel often saves Arabic
CSV files in an encoding that breaks the names. Columns are read by position, so headings
can be in any language. The grade and section may share one column, as they do in the school's own
file. A student listed in two sections is reported for the administrator to settle, because
the system gives each student one section. Any other extra column is refused, which keeps phone numbers and other
personal data out.

Any problem row stops the whole import. Saving only the good rows was rejected, because a
half-imported list would look complete. Grades are `KG1`, `KG2`, or 1 to 12, so one grade
cannot appear under several spellings.

Names are encrypted and found through a keyed hash (HMAC-SHA-256) with its own key. A plain
hash was rejected, because anyone with a database copy could test guessed names. Matching
ignores spaces, vowel marks, all hamza forms, taa marbuta against haa, and alef maqsura
against yaa. Such variants are common in typed names. If two listed students become equal
this way, they count as sharing a name and the administrator links them.

A student missing from a new file is deleted, so the system keeps no more student data than
the current list needs. The command shows how many of them belong to families before saving.

## Family link handling

A family link is one random value with one row lock behind every use, so seats, accounts,
and failed attempts stay correct when several people open it together. Every refused name
gets the same reply, whether the student is unknown, shared, or already in another family.
Naming the reason would help a parent, but it would also let a stranger learn who studies
at the school. Parents who share custody in two families therefore need the administrator.

A correct name clears earlier wrong attempts only when it adds a new account or child.
Otherwise a member could repeat a confirmed name and keep guessing others.

Administration uses a local command until the dashboard in 3.4. Moving families to a new
term is a separate command that the administrator runs after importing the list, because an
automatic move during the import could act on a list that still needs corrections.

## Family records as the only source of access

When family records are available, `create_app` takes every child's section from them and
ignores any other grants. A session holds no grants, so a removed member, a dropped student,
or an ended term takes effect on the next request. Copying grants into the session was
rejected, because access would then last until the session was refreshed.

The server returns full names, and the client shows first names. Some first names have two
words, so the client keeps a short list of their first words in `ar.json`.

## Administrator dashboard

The dashboard is part of the same React client and opens for accounts with the administrator
role. A separate application was rejected, because it would need its own sign-in, build, and
address. Hiding the page protects nothing by itself: the server checks the role on every
administrator route.

The browser sends the Excel file twice, once to check it and once to save it, with the
changes the administrator confirmed. The server keeps no file between the two steps and
refuses to save if the result would differ. Storing the upload was rejected, because it
would leave a readable copy of student names on disk.

The server sends short codes for refusals and bad rows, and the client shows the text in
Arabic or English.

The student list and the class links use the same steps: choose a file, check it, and save it.
The save button is always shown, but works only after a check without problems. At first it
appeared only after the check, and the owner could not find it. A file uploaded in the wrong
section is recognized by its content. A Classroom link means a class links file, and a row that
the student list accepts means a student list. One upload box for both files was rejected,
because each file replaces different records.

## Dashboard search by part of a name

The keyed hash finds only a full name, so the administrator's student search decrypts the
names of the current term and compares the typed words. A school's list is small enough for
this. Storing hashes of name parts was rejected, because common first names would be easy to
recognize by how often they repeat. Families still confirm a child only by the full name.

## Retention and account deletion

The owner approved the periods in the [privacy policy draft](../security/PRIVACY_POLICY_DRAFT.md).
A list is due 120 days after its term, or earlier when every family has moved to a later
term. Terms and sections stay, because they hold no personal information.

A local command shows the counts, asks for confirmation, and deletes in one transaction only
if the counts are unchanged. The preview runs the same deletion and undoes it, so the two
cannot disagree. On the school's computer the same command runs after the
[nightly backup](#nightly-backup-and-cleanup).

The administrator finds an account by its full email, as given in the deletion request. A
list of masked emails was rejected, because two people can look the same in it. Deletion also
removes the family membership, while the family and its children stay. A deleted person can
sign in again as a new parent without access, and needs a working family link to join again.
This also applies to a disabled account, so an account that must stay blocked is disabled
rather than deleted.

## Siblings found by the father's name

The administrator starts a family with the father's name. The names after the student's own
name are the father, the grandfather, and the family, so students with all three equal are
shown together as probable siblings. The administrator confirms them, and the family is
created with those children and as many seats. Nothing is linked automatically, because two
men can share a full name, and a wrong link would show one family another child's section.

The owner suggested comparing the father and grandfather. Alone, these two are common in a
large school, so the family name must match too. Students who differ only in the family name
are shown as separate results with a note, because the cause may be a spelling difference.
The father is worked out from the names when searching and is not stored separately.

A family whose children were chosen this way confirms one of them by full name to join, and
then sees all of them. The empty family remains for cases where the names do not help.

## Class links and enrollment progress

Class links and codes are uploaded in one Excel file and stored encrypted, because anyone who
has them can join a class. Every correction is a new upload of the whole file, as with the
student list. The code inside a link must equal the code column when both are present.

The server keeps the family's answer for each child and subject, so one member can start and
another can finish. Keeping it in the browser was rejected, because each phone would start
again. The answers belong to the child's place in the family and are deleted with it. They
are the family's word: checking them with Google would need class rosters, which the reader
accounts do not request.

## Class links read from Google and reviewed in Excel

The linked accounts can read class codes, so a local command prepares the class links file
instead of the owner collecting it by hand. The grade, section, and subject are guessed from
the class name with fixed rules, and an unclear value stays empty. The owner reviews the file
and uploads it from the dashboard. Saving directly from Google was rejected, because a wrong
guess would send families to another section's class.

The original class name is a sixth column that the import ignores. The file holds join codes,
so only its owner can read it on disk, and it should be deleted after the upload. The invite
link is the class link with the code added, as in the links Classroom shows teachers. Google's
API does not return that link itself. The owner tried one on a computer and a phone, and it
worked (V-37). If it stops working, the class code remains the second way to join.

The first run on the school's classes, on 2026-12-28, left 109 of 297 rows unclear. Counting what
was missing, without reading the names, showed why. Many names give the grade in English words,
such as "Fifth Grade", and have the subject in Classroom's section field. Both are now read. When
the name and the field both have other words, the subject comes from the name, because the field
then usually holds something else. Two classes for the same section and subject are placed side by
side and marked, because the import refuses them and only the owner can choose one.

## One section in two alphabets

Most class names in the school's Classroom give the section as a Latin letter, and a few as an
Arabic one. On 2026-12-28 the owner approved treating A to E as the first five Arabic letters, in
the order alef, beh, jeem, dal, heh. Both imports compare sections this way. A student list with
Arabic letters therefore matches class links with Latin ones, and the same class in both alphabets
counts as a repetition. The app keeps showing the letter that the student list gave first.

Changing the letters in the prepared file was rejected, because the student list could still use the
other alphabet. Letters after E are not translated, because no class at the school has one.

## Stored Classroom posts, mapped by the class links

On 2026-12-27 the owner confirmed that lessons and homework come from Classroom every day, are
sorted by section and subject, and are answered from the database. The class links file is also
the mapping: the course in each stored link is compared with the course links Google returns. A
separate mapping screen was rejected, because the administrator would enter the same information
twice. Matching class names at every read was rejected, because a renamed class would move or
disappear without anyone noticing. Names are used once, to prepare the file for review.

Each read replaces one class's posts in one transaction, so a class that cannot be read keeps its
earlier posts. Reading only recent posts was rejected for now. Google's lists have no filter by
date, a full read also notices deleted posts, and it took eight minutes for every course (V-20).

Only the kind, title, link, and time are stored. Descriptions would make answers richer, but they
are longer and may name students, and the link already leads to them.

## What counts as homework, and when a post was published

Assignments and questions are homework, and so is an announcement that contains the Arabic word for
homework, because homework can be announced that way. The owner approved this rule. The English word
was added for classes taught in English. The Arabic word is compared exactly, because "and answer"
differs from it only by a hamza. A language model was rejected here: it costs money, sends school
content outside, and is harder to check. Every other post was a lesson until the first trial with
real posts, which led to [separate headings for announcements](#announcements-are-not-lessons).

The read of every class found 24 materials that name homework in their title. Nine were solutions,
and 15 were the homework itself. On three section days such a material was the only homework, so the
chat would have said that there was none. On 2026-12-28 the owner approved counting them as homework,
unless a word in the title says that it is a solution. That word must stand alone, because the Arabic
word for solution is also a part of other words, such as the one for "stage".

Google returns when a post was created, not when it was published, and none of 16,169 posts had a
scheduled time (U-01). A draft written on Sunday and published on Tuesday would therefore appear
in Sunday's summary, where nobody looks for it anymore. A post that is older than the previous
read but was not found by it cannot have been published before that read. Its last update time is
used, or the time of the current read when that is also too old. The first read of a class has
nothing to compare with and uses the creation time.

## Announcements are not lessons

In the first trial with real posts, the chat showed five lessons for the latest school day, and none
of them was one. Three were exam reminders, and the other two were one advertisement for a sports
course. Of the 1,162 posts that counted as lessons, 778 were announcements. On 2026-12-28 the owner
approved three headings: only materials are lessons, announcements with a word for exam or test are
exams, and all others are teachers' announcements.

Both questions list the exams and announcements after their own posts, so a family that asks about
homework does not miss an exam. A question about both topics shows them once. Hiding announcements
that look unimportant was rejected, and so was finding lessons among them by their words. A real
lesson can be written as an announcement, and no rule can tell reliably.

A post is sorted when it is read, because only the first 200 characters are stored. Of 154
announcements about exams, 8 name them only later in the text. The Arabic words for exams are
compared without hamzas, unlike the word for homework: 16 announcements had one that does not
belong there, and it does not turn these words into others. English words must stand alone, so "for
example" and "the latest" do not count.

With more headings, an answer is often taller than a phone's screen. The chat used to scroll to the
end of a new answer, which hid its first line. It now shows an answer from its question on.

## An announcement for several subjects is shown once

The school publishes some announcements in every class. In the read of every class, 288 announcements
had reached a section more than once on one day, up to 17 times. One section had 23 lines about exams
for one day, and four of them were different. On 2026-12-28 the owner approved showing each
announcement once.

The copies are found when a question is answered: they have the same stored text and the same day.
Every class keeps its own copy in the database, because a read replaces the posts of one class. A hash
of the whole text was tried first. It needed another column, and it still showed four announcements
twice, because their versions differ after the 200 characters that are stored. A family would see two
equal lines, so the shown text is the better comparison. Assignments and materials with the same title
stay separate, because each has its own page and files.

The line names up to three subjects, and otherwise says "Several subjects". Seventeen names would hide
the text. Leaving the subject out was rejected, because that already means a class for every subject.

## A class for every subject shows no subject

A kindergarten section has one Classroom class for everything, and Google does not say which subject
an announcement is about. The answers repeated "All subjects" beside every post, which told families
nothing, so the owner approved leaving it out. The name still identifies the class when a family joins
it or writes to its teacher. Guessing the subject from the text was rejected. Of 318 kindergarten
posts, 126 name one subject, which families read anyway, and 53 only have a word that points at one.
The other 139 name none or several. Teachers can solve this by starting a post with its subject.

## Attendance lists are not stored

A kindergarten teacher announces who is absent, by name. Classroom shows this to the class, but the
assistant would also keep the names and show them to every family of the section. On 2026-12-28 the
owner approved leaving out announcements whose first word is "absence". All 11 lists in the trial
started with it and had two to seven words. The program also accepts "absent", both words without the
article, and the English words, because other teachers may write them. Looking for the word anywhere
in the text was rejected, because ordinary announcements say "because of the absence".

The read of every class found ten more. Nine asked for the reason of a child's absence, and one list
started with the word for "names". The program now reads the first seven words, and also leaves out an
announcement when the word for absence follows the word for "reason", or when the first word is
"names". Four notices that mention an absence among these words in another way are still stored.

## A temporary database for the trial with real posts

The trial used a separate PostgreSQL server in a private folder, reachable only by the local user.
`al_safwa_dev` keeps invented data only, and deleting one folder removed every real post. Storing the
posts in `al_safwa_dev` was rejected, because real and invented records would have been mixed. The
local user may not create databases on the main server, and this permission was not changed for a trial.

The read of every class was tried in the same way. One invented child in each of the 32 sections made
every answer reachable from one account, and the clock of the local server stood on a day of the term
with many posts.

The rules for days, weeks, and the archive were tried in the same way, with the clock on a Friday. The
answers were compared with a second count, which reads the stored rows and shares no code with the
program. A check with the program's own date functions was rejected, because it would repeat their
mistakes.

## When an answer counts as checked

A parent must be able to tell "no homework" from "nobody looked". A subject counts as checked only
if its class was read after the latest scheduled time. Otherwise the answer names the subject, and
still shows the posts that are already known. Trusting any earlier read was rejected. After a failed
read it would report no homework, although nobody had looked.

Until the reads applied to every day, a read also had to be later than the start of the summary's
period. The latest scheduled time is now always later, so this condition was removed.

## Trying the read without Google

`app/sync_demo.py` takes invented classes from a JSON file in Google's format and passes them to
the normal read through simulated replies. The owner can add a post to the file and see it in the
chat. Writing invented posts directly to the database was rejected, because it would skip the code
that needs the trial. Test classes in the school's Google accounts were rejected, because the
trial would then touch real accounts.

## Messages between families and teachers

On 2026-12-27 the owner asked for a chat in which teachers find the conversations of their classes
in their own account, and approved its rules. They are in the
[phase 3 plan](../implementation/PHASE_3_PLAN.md#36-teachers-and-messages). The next entries record
the technical choices.

## Teachers named in the class links file

Two more columns in the class links file give each class a teacher's name and Google email. The
file already has a row for every class, so the owner reviews links and teachers together. The
server connects the account when its verified email matches. Sending each teacher a private link
was rejected. The administrator would have to create and send many links, and a forwarded one would
open other families' messages. The remaining risk is a wrong address in the file, because its owner
would get the class's conversations. The dashboard therefore lists the teachers who have not signed
in yet, with their addresses.

Gmail ignores dots and everything after a plus sign, so these spellings match. The email is stored
encrypted, with a keyed hash for the comparison, like student names. A file without any email keeps
the stored teachers, so an older copy of the file cannot remove them all by mistake.

Teachers keep the `parent` role. What an account may open comes from the file and from its family,
so a teacher with children needs one account, and ending one permission does not change the other.
A teacher role was rejected, because one account would then need two roles.

## A conversation belongs to a child's subject

A conversation is stored for a family, a child, and a subject. Its teacher is looked up on every
request. A new teacher continues the conversation and the earlier one loses it as soon as the file
is saved, and no record has to move. Storing the teacher or the class link in the conversation was
rejected, because every change in the file would have to update it. The price is that a renamed
subject hides its conversations from the family and the teacher until the name returns.

## A recent sign-in for teachers

Family sessions last 120 days. A teacher sees messages from many families, so the teacher's pages
also need a Google sign-in from the last 30 days. The server checks this on those pages only.
Shorter sessions for teachers were rejected, because the owner wants a teacher's own children to
stay reachable for the full 120 days.

## New messages without a push channel

An open page asks the server again. An open conversation asks every 15 seconds, lists and counts
every 30 seconds, and a page that becomes visible asks at once. A hidden page asks nothing.
WebSockets would show a message a few seconds earlier, but every open page would hold a connection.
Phone notifications need a public address, so they follow the domain.

After a failed send, the page reads the conversation before it reports a failure. The message may
have arrived although the answer was lost, and sending it again would show it twice.

## What the administrator sees of a conversation

The dashboard shows the student, the subject, the teacher, the number of messages, and how long the
family has waited, without the text. The wait starts at the first message that the teacher has not
answered. Counting from the last message was rejected, because a family that writes again would
move to the end of the list. Opening a conversation asks for confirmation and adds an audit event
with its number. It does not mark messages as read for anyone.

## Refused requests do not repeat what was sent

The standard FastAPI answer to an invalid request contains the sent value. That can be a private
message, and a damaged character in it made the answer itself fail with status 500. The API now
returns only the place, the type, and the reason of each problem.

## The phone's Back button

Each open view adds a step to the browser's history, so Back closes that view instead of leaving
the site. A routing library was rejected, because the page has few views, and none of them needs an
address of its own.

## An open page offers a newer version

A page that stays open keeps the code that it started with. It now asks for the site's page every
minute, and when it is shown again. A build gives changed files new names, so the page compares
these names with its own. When they differ, it offers the new version with a button. A separate
version number was rejected, because the build and the server would have to keep it correct.
Reloading without asking was rejected, because that clears the answers on the screen. The button
asks first when a message was written and not sent.

The server sends the page with `Cache-Control: no-cache`, so a browser asks before it uses its
stored copy. Without this rule, Chrome opened the old version again after an update (V-51). The
other files need no rule, because their names change. A service worker was rejected, because it
would add a second store that can be out of date. The hosting has to keep this rule, and has to
publish the new files before the page that names them.

## School days, holidays, and days off

In the read of every class, 1,127 of 15,322 posts were published on a Friday or Saturday, and they
appeared in no answer of a school day. On 2026-12-28 the owner approved showing them again on the next
school day. A school day's summary now starts where the summary of the last school day closed, so no
post can fall between two of them. The rules ask only whether there is school on a day and on the next
one. The earlier rules named Thursday and Friday, and would have needed more cases for a holiday in the
middle of a week.

The administrator enters the holidays in the dashboard. A public list of holidays was rejected, because
the school decides its own days off, and the dates of religious holidays are confirmed only shortly
before. A holiday must lie within the current term, which catches a wrong year. The period of a summary
is worked out for every question and nothing is stored for each day, so a holiday that is entered late
or corrected needs no repair. A holiday that nobody entered loses no post, because its days then count
as school days.

Until 09:00 an answer is still about the day before. This now applies to Saturday and Sunday mornings
too, so one rule covers every day.

The three reads apply to every day. Reading only on school days was rejected, because posts of the days
off would stay unseen until the next school day, and the schedule would have to follow the holidays.
A full read takes seven minutes, so the additional reads cost little.

## The week's summary in the chat

On 2026-12-28 the owner approved answering with the whole week on days without school. The earlier idea
was that the chat offers the summary and waits until the parent accepts it. That would add a step for
every family before the same answer.

A day and a week have the same address, with `?period=week` for the week. The server alone decides that
a day off shows the week, so a page cannot miss the rule. The posts stay one list, and each post names
the school day whose summary has it. The page puts them under their days. The alternative was a list of
days that contain their posts. An open page with the earlier code would then have shown no posts until
its update.

A week has about 17 lines for one question, so the newest day comes first. A post appears under one day
only, the same day as in the daily answers. Posts after the last school day belong to no such day yet,
so they are marked as new.

On the first school day of a week, the button shows the week before it together with that day. The new
week alone would repeat the answer that is already on the screen.

The chat does not answer about one chosen day, because the week shows each of its days. Earlier weeks
are for the administrator only.

## The administrator's archive

On 2026-12-28 the owner approved a page where the administrator chooses a section and a week. Nothing is
stored for it. Each week is worked out from the posts and the holidays when it is opened. Saving weekly
summaries was rejected, because the saved text would outlive its posts, and a holiday that is entered
late would leave it wrong.

The server and the page list posts for the archive with the same code as for the chat, so the
administrator sees what families saw. Only the period differs. The chat follows the current day, and on
the first school day of a week it still shows the week before. The archive has fixed weeks, and every
post is in one of them.

The weeks start with the term's first day and not with the oldest stored post. A Classroom class can be
older than the term, and a read stores all of its posts.

The archive is a page of its own beside the dashboard. The dashboard already has seven sections, and one
week of a section can fill several screens of a phone. The first section and the latest week are open at
once, so the page never starts empty.

Opening the archive is not recorded, unlike opening a conversation. The posts were published to whole
classes.

## Services of the school's computer

The site and the jobs are systemd services in [deploy/systemd](../../deploy/systemd). systemd is
already part of Ubuntu, starts them again after a failure or a power cut, and knows the school's time
zone. Docker was rejected, because it is one more program that the assistant would depend on, and
it adds nothing that a single application needs. cron was rejected, because it neither repeats a failed job
nor makes up for one that the computer missed.

The services belong to the computer and not to a signed-in user, so they can be locked down: they have
an account of their own and cannot change the disk. The settings for all of them are in one shared
file, so a new service cannot miss the account or the protection. Services of a signed-in user were
considered, because they could have been rehearsed without any change. They cannot be protected in the
same way.

The site does not wait for the internet, and it also starts when PostgreSQL does not. It answers as
soon as the database does. Every start of the computer is followed by a read, because a power cut may
have stopped one or hidden its time.

## When a read counts as failed

`app.sync` returned 1 for every class that it could not read. An archived class would then have been
reported as a failure three times a day, and a real failure would have been lost among these reports.
Now 3 means that every account answered and the remaining classes cannot be read by any of them. 1
means that another attempt may help, that an account has to be linked again, or that not one class
was read. Only 1 and 2 are repeated and reported. The dashboard shows both cases.

A failed read is repeated until it succeeds, first after 5 minutes and later every 30 minutes at most.
Stopping after three attempts was rejected. An outage of an hour at 18:05 would have left every answer
of the evening unchecked.

## Nightly backup and cleanup

`app.backup` stores PostgreSQL's own export in one encrypted file on a second disk. The backup has its
own key, so a found disk opens nothing, and the names and messages inside are still encrypted with the
other keys. The file gets its final name only after it was read back from the disk, so an interrupted
or damaged backup never looks complete. The export is held in memory, which suits a database of this
size. Copying the database's folder was rejected, because a copy of a running database can be unusable.
gpg was rejected, because the application already has the encryption that is needed.

A missing backup disk is an error. Creating the folder would have filled the computer's own disk, and
nobody would have noticed. Backups that are 30 days old are deleted even when no new one can be saved,
because the privacy policy promises that period.

The cleanup of old records asks nobody at night, so it runs only after a successful backup. If a wrong
date for a term made records look old, they could still be restored for 30 days.

## Reports to an outside service

Every job reports its result to an address outside the school. A computer without power or internet
cannot report anything, so only someone outside notices its silence. The report names the job and its
result. Email from the school's computer was rejected for this reason, and because it needs the password
of an email account. The service is not chosen yet, and it needs the owner's approval.

## No ready-made app in the main module

`app.main` created its app when it was imported. The web app imports this module for its routes, so the
site could not start when the file of the reader accounts was missing, although it never uses that file.
The rehearsal of the services found this. The app is now created only by the command that runs it, with
`--factory`.

## The service on the computer for daily work

On 2026-12-29 the owner chose the development computer for the service too.
[ADR-004](ADR-004-hosting.md) has the consequences.

The installed site is separate from the development in the repository. It has its own account, code,
packages, database, and keys, so an unfinished change or a test cannot reach the records of families.
Both use port 8000, because Google accepts only this local address, so they do not run at the same time.

The memory is shared. The site gets the same protection as PostgreSQL's main process, so Linux closes a browser
or a development tool first. Reserving memory for the site was rejected, because the reservation has to
be repeated for every group above it, and the site needs only about 120 MB.

## One script installs and updates

`deploy/install.sh` replaces a list of commands that someone would have to copy in the right order. It
checks everything that can be missing before it changes anything. Running it again is an update, so
there is no second way that could be forgotten. It never replaces a key or the settings. When a key is
missing and the database exists, it stops, because a new key cannot open the stored names.

The script stops the site before it replaces the code, so nobody gets the old server with the new page.
It takes the package versions from the virtual environment that ran the tests, and accepts only
finished packages, so no foreign build script runs with administrator rights.

It starts only the site. The read and the backup need decisions that a script cannot make.

## Firewall of the school's computer

On 2026-12-29 the firewall was turned on. Before that, everybody on the school's Wi-Fi, which has no
password, could reach the remote desktop and AnyDesk on the computer that will hold the records.

ufw is a part of Ubuntu, so nothing was installed. It refuses everything that comes from the network,
because the site is reached only from the inside. A list of ports to close was rejected, because a
program that is installed later would be open until somebody notices it.

The owner uses the remote desktop from a device in Tailscale, so this way stays open. Allowing it for
the school's network was rejected, because the password would then be its only protection.
