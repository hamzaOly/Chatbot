# Daily and Weekly Summary Rules

[Acceptance criteria](../requirements/ACCEPTANCE_CRITERIA.md) · [Classroom integration](../architecture/GOOGLE_INTEGRATIONS.md) · [Phase 4 plan](../implementation/PHASE_4_PLAN.md)

Use the school's local timezone. Classify a post using its original Classroom publication time. Sync time determines how current the assistant's copy is.

A school day is a day from Sunday to Thursday that is not in a holiday. The administrator enters each holiday of the current term in the dashboard, with a name, a first day, and a last day. Adding or removing one changes the next answer. Nothing is stored for each day, so a holiday can be entered late or corrected.

## School Days

| Case | Outcome |
|---|---|
| Monday before 18:00 | The Monday summary reflects posts available after the latest successful sync. |
| Monday at 18:00 | Freeze the summary at the publication cutoff. If a read fails, report the incomplete update instead of inferring that no homework was published. |
| Monday at 18:15 | Include the post in Tuesday's summary with its original publication date. |
| Tuesday at 08:00 | A question about today automatically returns the summary labeled Monday. |
| Tuesday at 09:00 | A question about today switches to Tuesday's summary. If no posts are available, say so. |
| Thursday at 19:00 | Include the post in Thursday's daily summary and in the same week's summary. |
| End of Thursday | Finalize Thursday's daily summary at local midnight. Show it on Friday before 09:00. |
| The day before a holiday | It follows the rules of Thursday, because no school day follows. |
| First school day after a weekend or a holiday | The summary also includes the posts of the days off, each with its own date. |
| Any school day | A button under the answer shows the whole week. |

Every post therefore belongs to the summary of exactly one school day.

## Days Without School

| Case | Outcome |
|---|---|
| Friday from 09:00, and Saturday | Show the week's posts. The new ones from Friday and Saturday come first. |
| A holiday | The same, with the holiday's name in the first line. |
| Sunday at 08:00 | The answer of the day before stays until 09:00, as on every other day. |
| A holiday that nobody entered | Its days count as school days, so the answer usually says that nothing was published. No post is lost. |

The week's summary is shown at once, without asking first. It covers the week of the last finished school day, from its Sunday until now.

## Weekly Archive

The archive is a page for the administrator only. It shows the stored posts of a chosen section and week. It is worked out from the stored posts, so it is deleted with them when the term ends. A post that a teacher edits shows its new text on its original day.

Organize lessons and homework by subject and show original links when available. The exams and teachers' announcements of the same period follow under their own headings, and an announcement for several subjects appears once.

**State:** the school days, the holidays, and the dashboard's section for them are implemented. The week's summary, its button, and the archive are planned. Until then, an answer on a day without school shows only what was published since the last school day.
