# Daily and Weekly Summary Rules

[Acceptance criteria](../requirements/ACCEPTANCE_CRITERIA.md) · [Classroom integration](../architecture/GOOGLE_INTEGRATIONS.md)

Use the school's local timezone. Classify a post using its original Classroom publication time. Sync time determines how current the assistant's copy is.

| Case | Outcome |
|---|---|
| Monday before 18:00 | The Monday summary reflects posts available after the latest successful sync. |
| Monday at 18:00 | Freeze the summary at the publication cutoff. If a read fails, report the incomplete update instead of inferring that no homework was published. |
| Monday at 18:15 | Include the post in Tuesday's summary with its original publication date. |
| Tuesday at 08:00 | A question about today automatically returns the summary labeled Monday. |
| Tuesday at 09:00 | A question about today switches to Tuesday's summary. If no posts are available, say so. |
| Thursday at 19:00 | Include the post in Thursday's daily summary and in the same week's summary. |
| End of Thursday | Finalize Thursday's daily and weekly summaries at local midnight. Show the final Thursday summary on Friday before 09:00. |
| Previous day was a holiday | Explain that no summary exists for yesterday. Offer the latest completed weekly summary and show it for the authorized section if the user agrees. |

Compile the week on Thursday evening and accept Thursday posts until the cutoff. Keep final weekly summaries in the administrator-only archive. Chat access to the latest completed week follows the user's section grants.

**State:** daily answers follow this table from the stored posts. The weekly summary, the archive, and holiday handling are not implemented. Nothing is read between Friday 08:30 and Sunday 14:30, so answers in between say that the posts could not be checked. See the [phase 4 plan](../implementation/PHASE_4_PLAN.md).

Organize lessons and homework by subject and show original links when available. The exams and teachers' announcements of the same period follow under their own headings, and an announcement for several subjects appears once. Rules for posts published during holidays, how to maintain the school calendar, and edits made after a summary locks still need agreement.
