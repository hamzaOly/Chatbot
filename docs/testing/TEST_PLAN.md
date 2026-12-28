# Test Plan

[Acceptance criteria](../requirements/ACCEPTANCE_CRITERIA.md) · [Delivery plan](../implementation/DELIVERY_PLAN.md)

The acceptance cases below are planned. The initial Classroom probe has a separate simulated suite. Begin acceptance testing with synthetic data, then use pilot accounts and materials approved by the school. Record the date, application version, environment, outcome, and known issue for each run.

| Test | Criterion | Planned verification |
|---|---|---|
| T-01 | AC-01 | Install the APK. Test Google sign-in and chat on web and Android, compare the same account's results, and try equivalent questions in all three supported language forms. |
| T-02 | AC-02 | Read all three post types across the four accounts, rename a course without changing its mapping, and open links as a pilot parent. |
| T-03 | AC-03 | Simulate Monday 17:59 and the cutoff, then a post at 18:15 and reads Tuesday at 08:00 and 09:00. Confirm repeated syncs do not duplicate posts. |
| T-04 | AC-04 | Publish Thursday before 18:00 and at 19:00, and on Friday. Check both summaries, midnight finalization, and Friday-before-09:00 behavior. Enter a holiday, and check the week's summary on it and on Friday. Confirm that the next school day includes the posts of the days off. |
| T-05 | AC-05 | Try a supported enrollment question, a question without evidence, a removed document, no homework after a successful sync, and a failed subject sync. Compare citations with source text. |
| T-06 | AC-06 | Open a two-seat family link and verify two children in different sections. Confirm a third child is refused. Join with a second account by typing a confirmed child's full name, and confirm both accounts get the same answers. Confirm a wrong name and a fifth account are refused, a replaced link and a link after the term ends stop working, and no member can reach any other section. |
| T-07 | AC-07 | Enter an exact name, a spacing or spelling variant, a name with a different part, a name not in the list, and a name shared by two students. Confirm only the first two are accepted and three failures in a row lock the link for new accounts and new children while existing members keep access. Complete the Classroom steps, including a failing invite link that falls back to the class code, and check the final offer. |
| T-08 | AC-08 | Attempt access outside the family's sections as a student, and outside assigned sections as a staff member, checking both clients and the server. Verify that historical archives are administrator-only. |
| T-09 | AC-09 | Upload an updated term student list and an ambiguous row. Upload a class invite link and class code, create a family link, and unlock a locked link. Review invitations and mappings. Check counts for recurring questions and generalized wording for an unusual question with no source. |
| T-10 | AC-10 | Ask with a synthetic name and number. Inspect a mock model request and question statistics. Check that built clients contain no credentials and only the current chat is accessible. |
| T-11 | AC-11 | Simulate 200 users in an hour with a concentrated burst. Record response latency, errors, sync duration, and an operating-cost estimate. |
| T-12 | AC-12 | Write to a subject's teacher from two accounts of one family and answer as the teacher. Confirm that another family and a teacher of another subject or section cannot read the conversation, and that access ends when the teacher or child is removed. Name another teacher in the class links file and confirm that they continue the conversation. Open a conversation as the administrator and confirm that it is recorded. Sign in as a teacher with a child at the school and check both pages. |

The pilot requires successful authorization and privacy checks, working core flows on both platforms, and a school-authorized read across the four Classroom accounts. The administrator reviews the pilot before expanding access.
