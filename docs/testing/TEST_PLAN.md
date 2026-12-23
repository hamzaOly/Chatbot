# Test Plan

[Acceptance criteria](../requirements/ACCEPTANCE_CRITERIA.md) · [Delivery plan](../implementation/DELIVERY_PLAN.md)

The acceptance cases below are planned. The initial Classroom probe has a separate simulated suite. Begin acceptance testing with synthetic data, then use pilot accounts and materials approved by the school. Record the date, application version, environment, outcome, and known issue for each run.

| Test | Criterion | Planned verification |
|---|---|---|
| T-01 | AC-01 | Install the APK. Test Google sign-in and chat on web and Android, compare the same account's results, and try equivalent questions in all three supported language forms. |
| T-02 | AC-02 | Read all three post types across the four accounts, rename a course without changing its mapping, and open links as a pilot parent. |
| T-03 | AC-03 | Simulate Monday 17:59 and the cutoff, then a post at 18:15 and reads Tuesday at 08:00 and 09:00. Confirm repeated syncs do not duplicate posts. |
| T-04 | AC-04 | Publish Thursday before 18:00 and at 19:00. Check both summaries, midnight finalization, Friday-before-09:00 behavior, and consent-based access to the last completed week after a holiday. |
| T-05 | AC-05 | Try a supported enrollment question, a question without evidence, a removed document, no homework after a successful sync, and a failed subject sync. Compare citations with source text. |
| T-06 | AC-06 | Link two children in different sections, invite the mother for one, and verify access before and after approval as well as continued denial for the other child. |
| T-07 | AC-07 | Match the father's and then the mother's number for the same student. Reject a number from another record and show an invitation for a matching case. |
| T-08 | AC-08 | Attempt disallowed section access as a student and staff member, checking both clients and the server. Verify that historical archives are administrator-only. |
| T-09 | AC-09 | Upload updated Excel and an ambiguous row. Review invitations and mappings. Check counts for recurring questions and generalized wording for an unusual question with no source. |
| T-10 | AC-10 | Ask with a synthetic name and number. Inspect a mock model request and question statistics. Check that built clients contain no credentials and only the current chat is accessible. |
| T-11 | AC-11 | Simulate 200 users in an hour with a concentrated burst. Record response latency, errors, sync duration, and an operating-cost estimate. |

The pilot requires successful authorization and privacy checks, working core flows on both platforms, and a school-authorized read across the four Classroom accounts. The administrator reviews the pilot before expanding access.
