# Phase 4 Plan: Lessons and Homework from Classroom

[Delivery plan](DELIVERY_PLAN.md) · [Phase 3 plan](PHASE_3_PLAN.md) · [Google integrations](../architecture/GOOGLE_INTEGRATIONS.md) · [Summary rules](../workflows/DAILY_AND_WEEKLY_SUMMARIES.md)

**Status:** The owner approved starting this phase on 2026-12-27. Milestone 4.1 is implemented. Milestone 4.2 was completed on 2026-12-28 with the real posts of three sections, and then of every class with a complete link. Both trials changed the rules, and their posts were deleted afterwards. Milestone 4.4 was completed on the same day: the holidays, the week's summary, the administrator's archive, and a trial of all three with the real posts. The owner then chose a [computer at the school](../decisions/ADR-004-hosting.md) as the hosting. The files for milestone 4.3 are prepared and rehearsed with invented data. The reads start when that computer is set up.

## Goal

The program reads the lessons, homework, and announcements of every linked class from Google Classroom, sorts them by section and subject, and stores them. When a parent asks, the answer comes directly from the database. Nothing is asked from Google at that moment, and no language model is involved.

## Rules

| Topic | Rule |
|---|---|
| Section and subject | The class links file decides them. A stored link names one Classroom course, so a class that is renamed in Classroom keeps its place. Posts of courses that are not in the file are never requested. |
| Homework | Every assignment and question. Also an announcement that contains the Arabic word for homework or the English word "homework", and a material whose title contains one of them. A material whose title also has a word for solution or answer is a lesson. |
| Lessons | Every other material. |
| Exams | Every other announcement that contains an Arabic word for exam or test, the word "quiz" in Arabic letters, or the English words exam, quiz, or test. |
| Teachers' announcements | Every other announcement. |
| Headings | An answer shows the lessons or the homework first, then the exams and the teachers' announcements of the same period. Both questions show them, so a family that asks about homework does not miss an exam. |
| Repeated announcements | An announcement that a section gets through several classes on one day is shown once. The line names up to three subjects, and otherwise says "Several subjects". Announcements are the same when their stored text is the same. The link opens the post in the first of these classes. |
| Classes for every subject | Each kindergarten section has one class for everything. Its subject in the class links file is "All subjects", in Arabic or English, and its posts are shown without a subject. |
| Attendance lists and absences | Not stored, because they name children to every family of the section. These are the announcements that have "absence" or "absent", in Arabic or English, among their first seven words. It must be the first word, or follow the Arabic word for "reason", or the announcement must start with the Arabic word for "names". |
| What is stored | The kind, title, link, and publication time. An announcement has no title, so its first 200 characters are stored. Descriptions, attachments, comments, and submitted work are never requested. |
| Posts for chosen students | Not stored, because every family of the section would see them. |
| Publication time | The time Google says the post was created. If the post is older than the previous read, and that read did not find it, it was still a draft. Its last update time is then used. Later edits do not change the stored time. |
| A class that cannot be read | It keeps its stored posts. Answers name its subject as not checked. |
| Checked subjects | A subject is checked only if it was read after the latest scheduled read, with 30 minutes of grace. |
| Days and holidays | The [summary rules](../workflows/DAILY_AND_WEEKLY_SUMMARIES.md) decide which posts belong to a day and to a week. The administrator enters the holidays in the dashboard. |
| End of the term | The retention command deletes the posts of a term that has ended or was replaced. The archive is worked out from the posts, so it ends with them. |

## Data

Migration `0005` adds the following.

| Table | Contents |
|---|---|
| `class_post` | Class, kind, Google's post ID, topic, title, link, and publication time. Deleted with its class. |
| `class_invite.read_at` | When the last complete read of the class started. |
| `sync_run.kind` | Whether a run was a measurement or a read of posts. |

Migration `0007` adds the topics for exams and announcements, and moves the stored announcements out of the lessons. The next read finds the ones about exams, because only a read sees the full text. It is applied to `al_safwa_dev`, which kept its existing records.

Migration `0008` adds the `holiday` table: the term, a name, and the first and last day. It is deleted with its term. It is applied to `al_safwa_dev`, which kept its existing records.

A repeated announcement is stored once for each class, and the answer brings the copies together. This needed no migration.

Posts are stored as readable text, because they are published to a whole class. Class links stay encrypted.

## Milestones

| Milestone | Result | Needs |
|---|---|---|
| 4.1 Stored posts and answers | Read, sort, and store posts. Answer lessons and homework by subject from the database. Show the last read in the dashboard. | Implemented |
| 4.2 First read of real classes | Store real posts and compare them with Classroom. | Done with the 273 classes that have a complete link |
| 4.3 Scheduled reads | Run the read at the three approved times and report a failure. | Prepared. Needs the school's computer |
| 4.4 Weekly summary, holidays, and archive | Answer questions on days without school with the week's summary, and give the administrator an archive. | Done |

**Result of 4.1:** on 2026-12-27 the read was implemented in `app/sync.py` and the answers in `app/posts.py`. Migration `0005` is applied to `al_safwa_dev`, which kept its existing records. The synthetic lessons were removed from the local app. A trial command reads invented classes from a JSON file through the same code, without contacting Google. 205 API tests and 50 client tests pass (V-40, V-41). Nothing was installed. The owner then stored the invented posts with the trial command and asked about them in the chat, and it worked (V-42).

**First part of 4.2:** on 2026-12-28 the program read the 23 real classes of a kindergarten section, a fifth grade section, and a seventh grade section. The posts went to a temporary database on the owner's computer, so `al_safwa_dev` never held a real post. Every class was read in 47 seconds (V-48). The owner then asked about three invented children in the chat. The five posts shown as lessons for the latest school day were three exam reminders and one advertisement that two sections had received. The owner approved the headings for exams and announcements, the missing subject in kindergarten, and leaving out attendance lists. The same classes were read again with these rules, and the owner approved the result (V-49, V-50). The temporary database and the owner's review sheet were deleted on the same day.

**Second part of 4.2:** on the same day the program read the 273 classes that have a complete link, in 32 sections. The posts went to another temporary database with one invented child for each section. The read stored 15,322 posts in seven minutes, and no request failed (V-53). Counting them showed three problems:

- 288 announcements had reached a section more than once on one day, most of them through many classes. The copies added 1,531 lines.
- Nine announcements asked for the reason of a child's absence, and one listed absent pupils under another opening.
- 15 homework posts were published as materials, so they counted as lessons.

The owner approved correcting all three. The classes were read again with the new rules, and the longest school day of a section went from 31 lines to 17. The owner approved the result, and the temporary database was deleted (V-54, V-55).

**First part of 4.3:** on 2026-12-28 the services for the school's computer were written in [deploy](../../deploy/README.md): the site, the read at its three times, a nightly encrypted backup, the cleanup of old records, and a report after each job. `app/backup.py` saves and restores the backups. The read now tells the schedule whether another attempt may help, and the cleanup can run without a question. 287 API tests pass (V-65). The services ran on a separate PostgreSQL on the owner's computer, with invented data. They came back by themselves after six simulated power cuts (V-66). Nothing was installed.

**Second part of 4.3:** on 2026-12-29 the owner chose the development computer as the school's computer, and approved installing the services on it with invented data. An [install script](../../deploy/install.sh) was written and rehearsed (V-68). The owner ran it on the same day, and the site started by itself after a restart (V-69). The reads and the backup stay off. They need the backup disk and the owner's approval to keep real posts.

**Plan of 4.4:** on 2026-12-28 the owner approved the rules and this order.

1. School days and holidays, with a section in the dashboard.
2. The week's summary in the chat, and a button for it under the answer of a school day.
3. The administrator's archive.
4. A trial with the real posts on a temporary database. It needs its own approval.

**Result of part 1:** the day rules are in `app/homework.py`, the holidays in `app/student_list.py`, and their section in `Admin.tsx`. The three approved read times now apply every day, so a class needs a recent read on days off too. 246 API tests and 73 client tests pass (V-56). The owner added a holiday in the dashboard on the same day (V-57).

**Result of part 2:** on the same day the week's rules were added to `app/homework.py` and `app/posts.py`. The requests for lessons and homework answer for a day or a week, and the chat lists a week's posts under their days. 253 API tests and 76 client tests pass (V-58). Nothing was installed, and no migration was needed. The owner tried it on the local server with invented posts, and it worked (V-59).

**Result of part 3:** on the same day `app/archive.py` and the page `Archive.tsx` were added. The archive lists posts with the same code as the chat, so a week looks the same in both. 264 API tests and 82 client tests pass (V-60). Nothing was installed, and no migration was needed. The owner tried it on a temporary copy of the invented data with five weeks of posts, and it worked (V-61). The copy was deleted afterwards.

**Result of part 4:** on the same day the 273 classes were read into a third temporary database. The archive and the chat were compared with a separate count of the stored posts, and they matched for every section, every week, and every day of the term (V-62). One problem appeared: a long web address in an announcement made one in ten archive pages wider than a phone's screen. One style line corrects it (V-63). The owner tried the archive and the chat as if the day were Friday 4 December, after the last week with the usual number of lessons and homework, and approved the result and the correction (V-64). The temporary database was deleted.

## Known Limits

- An announcement that mentions homework appears only as homework, even if it also describes the lesson or names an exam.
- A lesson that a teacher writes as an announcement appears under the teachers' announcements. No rule can tell the two apart reliably.
- A notice that starts with the word for absence, such as a rule about missing an exam, is left out like an attendance list. The read reports how many announcements it left out.
- Other announcements can name children too, for example to thank a pupil for taking part. They are stored and shown. 25 announcements of the full read also contain a number that looks like a phone number.
- Versions of one announcement can differ after the 200 characters that are stored. Only one of them is then shown. The full read had four such announcements, and their versions differed in a few words or one paragraph.
- Two assignments or materials with the same title are both shown, because each has its own link. In the full read, teachers published such posts for one subject on one day 157 times.
- Homework that is published as a material is recognized only by the words of its title.
- Families see only the current day and the current week. A question about another day or an earlier week gets an explanation.
- A week's answer can be long. On the Fridays of this term it had 18 lines on average for homework and 19 for lessons, with the announcements, and at most 46.
- The archive shows what is stored now. A post that was deleted in Classroom, or a class that is no longer in the class links file, is also missing from the earlier weeks.
- The last step of the guided enrollment still offers today's lessons. The acceptance criteria also name the week's summary, which is now available.
- School on a Friday or Saturday cannot be entered. Posts from such a day appear in the next school day's answer.
- Until the school's computer is set up, someone has to run the command. Answers turn into "could not be checked" 30 minutes after a missed read time.
- After an update of the site, an open page offers the new version, but changes only when the reader presses the button. That clears the answers on the screen (V-51).

## Before Keeping Real Posts

- 24 of the 297 rows in the class links file are incomplete or repeated, so their classes were not read (V-47, V-53). The owner completes them, and adds each teacher's name and email in the same review. The seven kindergarten classes need the subject "All subjects", which only the trial's copy had.
- The import accepts only sections that have students in the current list, so the real student list comes first.
- The published privacy policy says that Classroom content is stored on the school's server. Development runs on the owner's computer. The owner accepted the trials there, because their posts were deleted afterwards. Keeping real posts needs the school's computer.

## Tests

- Only linked classes are read. Drafts, posts for chosen students, attendance lists, questions about absences, and links outside Classroom are not stored.
- The kind and the words of a post decide its heading. Announcements never change what an answer says about lessons or homework.
- An announcement in several classes appears once a day with all its subjects. Homework with the same title stays separate.
- A repeated read does not duplicate a post or move it to another day. A deleted post disappears.
- A failed class keeps its posts and is never answered as "no homework". The other classes are updated.
- A class link that changes during a read, or an older read that finishes late, does not store wrong posts.
- The section, the summary period, and the family's access decide what an answer shows.
- Every moment belongs to the summary of one school day, for different holidays around and inside a week. Only the holidays of the current term count.
- The week's summary has everything that the day's answer has. Each of its posts is listed under one day.
- Every post is in one week of the archive, and its latest week matches the chat. Only the administrator can open it.

## Out of Scope

Post descriptions and attachments, homework for individual students, submissions, grades, and the language model.
