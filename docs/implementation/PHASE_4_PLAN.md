# Phase 4 Plan: Lessons and Homework from Classroom

[Delivery plan](DELIVERY_PLAN.md) · [Phase 3 plan](PHASE_3_PLAN.md) · [Google integrations](../architecture/GOOGLE_INTEGRATIONS.md) · [Summary rules](../workflows/DAILY_AND_WEEKLY_SUMMARIES.md)

**Status:** The owner approved starting this phase on 2026-12-27. Milestone 4.1 is implemented. On 2026-12-28 the owner tried it with the real classes of three sections, which is the first part of milestone 4.2. The trial changed how announcements are shown, and its posts were deleted afterwards. The other milestones are planned, and each needs its own approval.

## Goal

The program reads the lessons, homework, and announcements of every linked class from Google Classroom, sorts them by section and subject, and stores them. When a parent asks, the answer comes directly from the database. Nothing is asked from Google at that moment, and no language model is involved.

## Rules

| Topic | Rule |
|---|---|
| Section and subject | The class links file decides them. A stored link names one Classroom course, so a class that is renamed in Classroom keeps its place. Posts of courses that are not in the file are never requested. |
| Homework | Every assignment and question. Also an announcement that contains the Arabic word for homework or the English word "homework". |
| Lessons | Every material. |
| Exams | Every other announcement that contains an Arabic word for exam or test, the word "quiz" in Arabic letters, or the English words exam, quiz, or test. |
| Teachers' announcements | Every other announcement. |
| Headings | An answer shows the lessons or the homework first, then the exams and the teachers' announcements of the same period. Both questions show them, so a family that asks about homework does not miss an exam. |
| Classes for every subject | Each kindergarten section has one class for everything. Its subject in the class links file is "All subjects", in Arabic or English, and its posts are shown without a subject. |
| Attendance lists | Not stored, because they name children to every family of the section. These are the announcements whose first word is "absence" or "absent" in Arabic or English. |
| What is stored | The kind, title, link, and publication time. An announcement has no title, so its first 200 characters are stored. Descriptions, attachments, comments, and submitted work are never requested. |
| Posts for chosen students | Not stored, because every family of the section would see them. |
| Publication time | The time Google says the post was created. If the post is older than the previous read, and that read did not find it, it was still a draft. Its last update time is then used. Later edits do not change the stored time. |
| A class that cannot be read | It keeps its stored posts. Answers name its subject as not checked. |
| Checked subjects | A subject is checked only if it was read after the latest scheduled read, with 30 minutes of grace, and after the start of the summary's period. |
| End of the term | The retention command deletes the posts of a term that has ended or was replaced. |

## Data

Migration `0005` adds the following.

| Table | Contents |
|---|---|
| `class_post` | Class, kind, Google's post ID, topic, title, link, and publication time. Deleted with its class. |
| `class_invite.read_at` | When the last complete read of the class started. |
| `sync_run.kind` | Whether a run was a measurement or a read of posts. |

Migration `0007` adds the topics for exams and announcements, and moves the stored announcements out of the lessons. The next read finds the ones about exams, because only a read sees the full text. It is applied to `al_safwa_dev`, which kept its existing records.

Posts are stored as readable text, because they are published to a whole class. Class links stay encrypted.

## Milestones

| Milestone | Result | Needs |
|---|---|---|
| 4.1 Stored posts and answers | Read, sort, and store posts. Answer lessons and homework by subject from the database. Show the last read in the dashboard. | Implemented |
| 4.2 First read of real classes | Store real posts and compare them with Classroom. | Tried with three sections. Reading every class needs its own approval, before the owner deletes this term's classes |
| 4.3 Scheduled reads | Run the read at the three approved times and report a failure. | Hosting |
| 4.4 Weekly summary, holidays, and archive | Answer weekend questions with the week's summary, and keep the administrator's archive. | The owner's rule for holidays and for posts on Friday and Saturday |

**Result of 4.1:** on 2026-12-27 the read was implemented in `app/sync.py` and the answers in `app/posts.py`. Migration `0005` is applied to `al_safwa_dev`, which kept its existing records. The synthetic lessons were removed from the local app. A trial command reads invented classes from a JSON file through the same code, without contacting Google. 205 API tests and 50 client tests pass (V-40, V-41). Nothing was installed. The owner then stored the invented posts with the trial command and asked about them in the chat, and it worked (V-42).

**First part of 4.2:** on 2026-12-28 the program read the 23 real classes of a kindergarten section, a fifth grade section, and a seventh grade section. The posts went to a temporary database on the owner's computer, so `al_safwa_dev` never held a real post. Every class was read in 47 seconds (V-48). The owner then asked about three invented children in the chat. The five posts shown as lessons for the latest school day were three exam reminders and one advertisement that two sections had received. The owner approved the headings for exams and announcements, the missing subject in kindergarten, and leaving out attendance lists. The same classes were read again with these rules, and the owner approved the result (V-49, V-50). The temporary database and the owner's review sheet were deleted on the same day.

## Known Limits

- An announcement that mentions homework appears only as homework, even if it also describes the lesson or names an exam.
- A lesson that a teacher writes as an announcement appears under the teachers' announcements. No rule can tell the two apart reliably.
- A notice that starts with the word for absence, such as a rule about missing an exam, is left out like an attendance list. The read reports how many announcements it left out.
- Other announcements can name children too, for example to thank a pupil for taking part. They are stored and shown.
- An announcement that was published in several subjects of a section appears once for each of them.
- Nothing is read between Friday 08:30 and Sunday 14:30. Questions on Saturday, and on Sunday before the first read, are therefore answered with "could not be checked". Milestone 4.4 replaces this with the weekly summary. Posts published on a Friday or Saturday also appear in no answer of a school day. In the trial these were 5 of the 23 posts from the last two weeks.
- Until 4.3, someone has to run the command. Answers turn into "could not be checked" 30 minutes after a missed read time.
- After an update of the site, a page that is already open keeps the old version until it is reloaded. The server also sends the page without a caching rule, so a browser may reuse an older copy for a while. This is corrected before the site is hosted (U-20).

## Before Reading Every Class

- The class links file of the real classes is prepared (V-47). The owner still has to review it, and adds each teacher's name and email in the same review. The seven kindergarten classes in it need the subject "All subjects". The import accepts only sections that have students in the current list, so an invented list with all of the school's sections is needed first.
- The published privacy policy says that Classroom content is stored on the school's server. Development runs on the owner's computer. The owner accepted the short trial with three sections there, because its posts were deleted afterwards. A read of every class needs the same decision again.

## Tests

- Only linked classes are read. Drafts, posts for chosen students, attendance lists, and links outside Classroom are not stored.
- The kind and the words of a post decide its heading. Announcements never change what an answer says about lessons or homework.
- A repeated read does not duplicate a post or move it to another day. A deleted post disappears.
- A failed class keeps its posts and is never answered as "no homework". The other classes are updated.
- A class link that changes during a read, or an older read that finishes late, does not store wrong posts.
- The section, the summary period, and the family's access decide what an answer shows.

## Out of Scope

Post descriptions and attachments, homework for individual students, submissions, grades, and the language model.
