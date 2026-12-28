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
| Any school day | A button under the answer shows the [whole week](#the-weeks-summary). |

Every post therefore belongs to the summary of exactly one school day.

## Days Without School

| Case | Outcome |
|---|---|
| Friday from 09:00, and Saturday | Show the [week's summary](#the-weeks-summary) at once, without asking first. The new posts from Friday and Saturday come first. |
| A holiday | The same, with the holiday's name in the first line. |
| Sunday at 08:00 | The answer of the day before stays until 09:00, as on every other day. |
| A holiday that nobody entered | Its days count as school days, so the answer usually says that nothing was published. No post is lost. |

## The Week's Summary

| Case | Outcome |
|---|---|
| Which week | The week of the last finished school day, from its Sunday until the end of the current day's summary. |
| The first school day of a new week | The button shows the whole week before it, together with this day. |
| Order | Lessons or homework are listed under their school day, the newest day first. A period of more than seven days adds the date to each heading, because a weekday comes twice. |
| A post from an evening or a day off | It is listed under the school day whose summary has it, with its publication date. |
| A post after the last school day | It is new. It comes first, under its own day. |
| Exams and teachers' announcements | They follow under their own headings, the newest first, each with its publication date. |
| A typed question about the week | It gets the same answer as the button. |
| A question about another day or an earlier week | The chat explains that it shows the current day and the current week. |

## Weekly Archive

The archive is a page for the administrator only. It shows the stored posts of a chosen section and week. It is worked out from the stored posts, so it is deleted with them when the term ends. A post that a teacher edits shows its new text on its original day.

| Case | Outcome |
|---|---|
| Sections | Every section that has classes in the current term. |
| Weeks | From the week with the term's first school day until now, the newest first. A week without school is not listed, because its posts are in the summary of the next school day. |
| Contents | The lessons and the homework under their school days, the newest day first, each post with its subject and its original link when available. The exams and the teachers' announcements of the same period follow under their own headings, and an announcement for several subjects appears once. |
| The latest week, on a day off | It also shows the new posts since its last school day, as the chat does. The next school day takes them into its own week. |
| The first school day of a new week | The new week has only this day. The week before it keeps its own entry, unlike in the chat. |
| A subject that was not read after the week | The page names it, because some of its posts may be missing. |
| A term that has not started or has ended | The archive is empty. |

**State:** all the rules on this page are implemented. In [milestone 4.4](../implementation/PHASE_4_PLAN.md#milestones) they were checked with the school's real posts, and the rules for holidays with these posts and invented days off (V-62).
