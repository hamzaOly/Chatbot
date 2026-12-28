# Phase 3 Plan: Student List, Family Links, and Enrollment

[Delivery plan](DELIVERY_PLAN.md) · [Sign-in and invitations](../workflows/ACCESS_AND_INVITATIONS.md) · [Privacy and access control](../security/PRIVACY_AND_ACCESS_CONTROL.md) · [Phase 2 plan](PHASE_2_PLAN.md)

**Status:** The owner approved the rules on 2026-12-27. All milestones are implemented and tested with invented names. The live trial of 3.6 worked on 2026-12-28 (V-45). Each installation, migration, and use of real student data needs its own approval. The Android part of milestone 2.6 is postponed and does not block this phase.

## Goal

Replace the synthetic children in the web chat with children verified against the term student list. A family opens its invitation link, signs in with Google, confirms its children, and asks about them. All work uses invented names until the owner approves real data.

## Owner Decisions on 2026-12-27

| Topic | Decision |
|---|---|
| The link | It opens the web page and acts as the family's invitation. It works until the end of the term. |
| Who may use it | The father, the mother, and the student, all with the same access. A student joins if they have a phone. |
| Classroom | The father, the mother, or the student may join the classes. |

These decisions replace two earlier rules: that a link works only for the first Google account that opens it, and that a student sees only their own section. In a family with several children, a student now also sees the siblings' sections. This content is published for a whole section. It contains no grades or submissions.

## Approved Limits

The owner approved these on 2026-12-27.

| ID | Question | Decision |
|---|---|---|
| Q1 | How many Google accounts may join one family? | The number of children plus two. A family with three children may have five accounts. |
| Q2 | What must a second family member do? | Type the full four-part name of one child already confirmed in the family. |
| Q3 | How is a child added later? | The administrator adds a seat to the same family. The family confirms the new child through the same link. |
| Q4 | What happens when the term ends? | The link and access to section content stop. After the new list is uploaded, a child whose full name matches exactly one student moves to the new section, and the family needs no new link. The administrator reviews the rest. |

The limit in Q1 matters because a link that works for a whole term can be forwarded. With the limit and the name check, a stranger needs the link, a child's full name, and a free place. The administrator can see how many accounts joined, remove one, or replace the link.

## Rules

- The link holds a long random value after `#`, so browsers do not send it in the page request and it does not reach access logs. The server stores only its hash. A lost link cannot be shown again; the administrator creates a new one, and the old one stops working.
- Opening the link shows only the sign-in page. It never shows a family or student name.
- Each confirmed child uses one seat. A name must match exactly one student in the current list. No match and several matches give the same reply.
- After three failed names in a row the link locks for new accounts and new children until the administrator unlocks it. Members who already joined keep their access.
- When two students share a full name, the administrator links the right one from the dashboard.
- Name comparison ignores spaces, diacritics, hamza forms on alef, and a final taa marbuta written as haa. It never ignores a missing or different part.
- A section's letter may be Latin or Arabic in the student list and in the class links file. A to E are the same sections as the first five Arabic letters.
- Every request checks the member, the family, the term, and the child again. Removing any of them takes effect on the next request.

## Data

Migration `0003` has these tables. The account limit is always the seats plus two, so it is not stored.

| Table | Contents |
|---|---|
| `term` | Name, start and end dates, and which term is current. |
| `section` | Grade and section name. |
| `student` | Term, section, encrypted full name, and a keyed hash of the normalized name. |
| `family` | Term, seats, link hash, failed attempts, and lock time. An optional label set by the administrator is encrypted. |
| `family_member` | Family and user. |
| `family_child` | Family and student. A student belongs to one family. |

The keyed hash lets the server find a name without storing it in readable form. Its key is a new owner-only file outside the repository. Losing it means uploading the list again. Migration `0004` added class links and enrollment in 3.5. Migration `0006` added [teachers and messages](#36-teachers-and-messages) in 3.6.

The existing `parent` role covers every family member and teacher, so no new role is needed. The relationship to the child is not stored.

## Milestones

| Milestone | Result | Needs approval |
|---|---|---|
| 3.1 Term list | Import an Excel file with full name, grade, and section. Check the whole file first, show counts and problem rows, and change nothing until the administrator confirms. | `openpyxl` (free), migration `0003` |
| 3.2 Family links | Create, replace, lock, and unlock links. Join as a family and confirm children in the chat. | Code only |
| 3.3 Real access | `GET /children`, homework, and lessons use family records instead of synthetic grants. Post content stays synthetic until phase 4. | Code only |
| 3.4 Dashboard | Administrator pages in Arabic for the list, families, locked links, and members. | Code only |
| 3.5 Classroom enrollment | Upload class links and codes. Guide the family one subject at a time, with the class code when a link fails. | A migration |
| 3.6 Teachers and messages | The class links file names each class's teacher. Families write to a child's subject teacher, and the teacher answers. | Migration `0006`. Real use also needs the points under [Before real use](#before-real-use) |

Start with 3.1 to 3.3, using local commands for administration. They prove the access rules before the dashboard is built.

**Result of 3.1:** on 2026-12-27 the import was implemented in `app/student_list.py` and `app/names.py`. `openpyxl` 3.1.5 is installed. Migration `0003` is applied to `al_safwa_dev`, which kept its existing records, and the name lookup key is stored outside the repository. 17 new tests pass, 132 in total (V-26). The owner then imported three invented students into `al_safwa_dev`. Moving families to a new term is part of 3.2.

**Result of 3.2:** on 2026-12-27 the family links were implemented in `app/families.py` and the invitation screen in `apps/client/`. No installation or migration was needed. 12 new API tests and 9 new client tests pass, 144 and 27 in total (V-27). A second Google account later joined a family through its link (V-38).

**Result of 3.3:** on 2026-12-27 `GET /children`, homework, and lessons moved to the family records, which are read on every request. The synthetic children were removed from the web chat, and posts stay synthetic until phase 4. The chat shows first names, understands full names, and asks for the topic when a message has only a name. 147 API tests and 29 client tests pass (V-28).

**Result of 3.4:** on 2026-12-27 the Arabic dashboard was implemented in `app/admin.py` and `apps/client/src/Admin.tsx`. It sets the term, checks and imports the Excel list, and manages families, locked links, and accounts. It can also remove a child confirmed by mistake. 154 API tests and 37 client tests pass (V-29). The owner opened the dashboard with a real account and checked two files. Both were refused because of their columns, so the import now also accepts the grade and section in one column. No installation or migration was needed.

**Deletion and search:** on 2026-12-27 the owner approved the retention periods. `app/retention.py` deletes what is due after confirmation, and the dashboard deletes an account found by its full email. The dashboard searches now accept part of a name and spelling variants, and the main search also shows students who are not in a family. 163 API tests and 40 client tests pass (V-31, V-32). No installation or migration was needed.

**Result of 3.5:** on 2026-12-27 the owner approved keeping a family's progress per child, letting a family skip a subject that the administrator then sees, and checking later whether Google allows reading the class codes from the linked accounts. `app/classes.py` and migration `0004` import class links from Excel and keep the progress. The chat guides the family one subject at a time. The study plan and weekly summary offers wait for phase 4, so the last step offers today's lessons. The owner also asked for a father's name search that groups siblings and creates their family in one step. 174 API tests and 47 client tests pass (V-33, V-34). Nothing was installed. The owner later tried one class link on a computer and a phone, and it worked (V-37).

**Class links from Google:** on 2026-12-27 a count-only check showed that the linked accounts can read the code of 291 of 297 active courses (V-35). `app/class_file.py` prepares the Excel file from them for the owner to review and upload (V-36). On 2026-12-28 it ran on the school's classes with the owner's approval. After three corrections, 266 of 297 rows were complete (V-46, V-47), and the owner reviews the file next. These links end when the owner deletes the term's classes after the exams, so the command runs again for the new term, with its own approval.

**Live test and clearer uploads:** on 2026-12-27 the owner ran the flow with invented data: the student list, the siblings' family, a second account joining it, and the class links (V-38). Saving was hard to find, because its button appeared only after a successful check, and a file uploaded in the wrong section was reported as many wrong rows. The save buttons are now always shown, and the wrong file is named beside them (V-39). 181 API tests and 48 client tests pass. The owner then completed the guided enrollment of one child from the second account. Both subjects were saved as joined.

**Result of 3.6:** on 2026-12-27 the messages were implemented in `app/messages.py`, and in `Messages.tsx` and `AdminMessages.tsx` in `apps/client/src/`. Migration `0006` is applied to `al_safwa_dev`, which kept its existing records. 230 API tests and 65 client tests pass (V-43, V-44). Nothing was installed. The first report of a successful trial had left no teacher or message in the local database, so the trial was repeated. On 2026-12-28 a teacher signed in with a real Google account, received a family's message, and answered it (V-45).

## 3.6 Teachers and Messages

On 2026-12-27 the owner asked for a chat between parents and teachers, where a teacher opens their account and finds the conversations. The owner approved these decisions on the same day.

| Question | Decision |
|---|---|
| How does a teacher join? | The class links file names the teacher and the email of their Google account. The teacher signs in with that account. |
| Who starts a conversation? | The family. A teacher only answers. |
| Who can read it? | The family, the subject's current teacher, and the administrator when needed. Both sides are told in writing that the administration can open it. Every opening is recorded. |
| How long are messages kept? | As long as the student list. |
| How often does a teacher sign in? | Every 30 days. |
| Is there a phone notification? | Not in the first version. It needs the public address, and is added before families use the messages. |

### How it works

- A family member chooses a child and a subject and writes to its teacher. Messages are text only. All members of the family see the same conversation.
- A conversation belongs to the family, the child, and the subject. When the file names another teacher, that teacher continues it, and the earlier one no longer sees it.
- A teacher sees only the conversations of the subjects and sections that the file gives them, with the student's name and section. Conversations with new messages come first.
- Families can write after the teacher has signed in for the first time. Until then, the subject is shown as not available for messages.
- A teacher with children at the school uses one account. They join their family by its link, like any parent, and switch between two pages. The two permissions are separate: removing their email from the file ends the messages from families and keeps their children's homework. A subject they teach to their own child is not offered.
- Access ends on the next request when the child, the member, or the teacher is removed, and when the term ends.
- The dashboard shows which conversations wait for an answer and since when, without the text. It also lists the classes without a teacher and the teachers who have not signed in.
- A message has at most 2,000 characters. An account may send 30 messages in an hour to teachers, and 300 as a teacher.

### Data in migration 0006

| Table | Contents |
|---|---|
| `class_invite` | New columns: the teacher's encrypted name and email, a keyed hash of the email, and the teacher's account after the first sign-in. |
| `conversation` | Family, student, and subject. Deleted with the family or the student. |
| `message` | Conversation, sender, side, encrypted text, and time. |
| `conversation_read` | The last message that each account has seen. |

### Known limits

- An open page shows new messages within 15 to 30 seconds. A closed or hidden page gives no sign of them.
- A sent message cannot be edited or deleted, and the sender does not see whether it was read. Only the latest 300 messages of a conversation are shown.
- Renaming or removing a subject in the file hides its conversations from the family and the teacher until the name returns. The administrator still finds them.
- A student who is missing from a new list is deleted with the messages about them. A corrected name counts as another student, unless only the spelling variants in the [rules](#rules) differ.
- Messages do not move to the next term. Nobody can open those of an earlier term, and they are deleted with its list.
- The email that Google verified decides who the teacher is. A wrong address in the file gives the class's conversations to its owner.
- A closing "thank you" from the family still counts as waiting for an answer.

### Before real use

- The published privacy policy describes messages and teachers.
- Phone notifications work.
- The owner has reviewed the teachers' emails in the real class links file.

## Tests

- A bad column, an empty field, a duplicate row, or an unknown grade is reported, and the current list stays unchanged.
- Spelling and spacing variants match. A missing or different part, an unknown name, and a shared name do not, and the replies are identical.
- An expired, replaced, or locked link is refused. A family cannot pass its seats or account limit, including when two requests arrive together.
- The father, the mother, and the student get the same answers. Another family gets 404 for the same child.
- Removing a member or ending the term denies the next request.
- Another family, a teacher of another class, an earlier teacher, and an ended term get the same reply as for a missing conversation.
- No name, link value, class code, or message appears in logs, audit details, or error messages.

## Before Real Student Data

- The owner approves the Excel template and how long lists and family records are kept.
- The public privacy policy describes student names, family links, students who sign in, teachers, and messages. The owner reviews it before it is published. The [draft](../security/PRIVACY_POLICY_DRAFT.md) lists the approved retention periods and what is still missing.
- The school confirms that students may sign in. Google may restrict sign-in for supervised children's accounts, so this is checked with one test account.
- The assistant runs on the [school's computer](../decisions/ADR-004-hosting.md) with a public address. Families cannot open a link to a local address.

## Out of Scope

Real Classroom posts and summaries ([phase 4](PHASE_4_PLAN.md)), study plans, automatic WhatsApp messages, the Android app, and the language model.
