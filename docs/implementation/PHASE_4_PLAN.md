# Phase 4 Plan: Lessons and Homework from Classroom

[Delivery plan](DELIVERY_PLAN.md) · [Phase 3 plan](PHASE_3_PLAN.md) · [Google integrations](../architecture/GOOGLE_INTEGRATIONS.md) · [Summary rules](../workflows/DAILY_AND_WEEKLY_SUMMARIES.md)

**Status:** The owner approved starting this phase on 2026-12-27. Milestone 4.1 is implemented and tested with invented data. No real post has been read or stored. The other milestones are planned, and each needs its own approval.

## Goal

The program reads the lessons and homework of every linked class from Google Classroom, sorts them by section and subject, and stores them. When a parent asks, the answer comes directly from the database. Nothing is asked from Google at that moment, and no language model is involved.

## Rules

| Topic | Rule |
|---|---|
| Section and subject | The class links file decides them. A stored link names one Classroom course, so a class that is renamed in Classroom keeps its place. Posts of courses that are not in the file are never requested. |
| Homework | Every assignment and question. Also an announcement that contains the Arabic word for homework or the English word "homework". |
| Lessons | Every material, and every other announcement. |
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

Posts are stored as readable text, because they are published to a whole class. Class links stay encrypted.

## Milestones

| Milestone | Result | Needs |
|---|---|---|
| 4.1 Stored posts and answers | Read, sort, and store posts. Answer lessons and homework by subject from the database. Show the last read in the dashboard. | Implemented |
| 4.2 First read of real classes | Store real posts and compare them with Classroom. | Its own approval, before the owner deletes this term's classes |
| 4.3 Scheduled reads | Run the read at the three approved times and report a failure. | Hosting |
| 4.4 Weekly summary, holidays, and archive | Answer weekend questions with the week's summary, and keep the administrator's archive. | The owner's rule for holidays and for posts on Friday and Saturday |

**Result of 4.1:** on 2026-12-27 the read was implemented in `app/sync.py` and the answers in `app/posts.py`. Migration `0005` is applied to `al_safwa_dev`, which kept its existing records. The synthetic lessons were removed from the local app. A trial command reads invented classes from a JSON file through the same code, without contacting Google. 205 API tests and 50 client tests pass (V-40, V-41). Nothing was installed. The owner then stored the invented posts with the trial command and asked about them in the chat, and it worked (V-42).

## Known Limits

- An announcement that describes both the lesson and the homework appears only as homework.
- Nothing is read between Friday 08:30 and Sunday 14:30. Questions on Saturday, and on Sunday before the first read, are therefore answered with "could not be checked". Milestone 4.4 replaces this with the weekly summary.
- Until 4.3, someone has to run the command. Answers turn into "could not be checked" 30 minutes after a missed read time.
- After an update of the site, a page that is already open keeps the old version until it is reloaded. The server also sends the page without a caching rule, so a browser may reuse an older copy for a while. This is corrected before the site is hosted (U-20).

## Before the First Real Read

- The class links file of the real classes is prepared (V-47). The owner still has to review it, and adds each teacher's name and email in the same review. The import accepts only sections that have students in the current list, so an invented list with the school's real sections is needed first.
- The published privacy policy says that Classroom content is stored on the school's server. Development runs on the owner's computer. The owner decides whether a short trial there is acceptable, and the trial's posts are deleted afterwards.

## Tests

- Only linked classes are read. Drafts, posts for chosen students, and links outside Classroom are not stored.
- A repeated read does not duplicate a post or move it to another day. A deleted post disappears.
- A failed class keeps its posts and is never answered as "no homework". The other classes are updated.
- A class link that changes during a read, or an older read that finishes late, does not store wrong posts.
- The section, the summary period, and the family's access decide what an answer shows.

## Out of Scope

Post descriptions and attachments, homework for individual students, submissions, grades, and the language model.
