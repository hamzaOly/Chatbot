# MVP Acceptance Criteria

[Scope](MVP_SCOPE.md) · [Test plan](../testing/TEST_PLAN.md)

| ID | Acceptance outcome |
|---|---|
| AC-01 | The APK installs on Android and the web chat works. Both clients deliver the same information and access for the same account. The assistant supports Modern Standard Arabic, Jordanian Arabic, and English. |
| AC-02 | Inventory required courses across all four accounts. The school reviews subject-to-section mappings. Renaming a course preserves its mapping. The reply shows the original link, and a pilot parent can open it with their account. |
| AC-03 | Before 18:00 the summary reflects the latest successful sync. Tuesday at 08:00 shows Monday's final summary. At 09:00 a request about today switches to Tuesday. A Monday 18:15 post appears in Tuesday's summary with its original publication date. |
| AC-04 | A Thursday 19:00 post appears in both Thursday's summary and the same week's summary. Friday before 09:00 shows the updated Thursday summary. If the previous day was a holiday, offer the latest completed weekly summary and show it on acceptance. Historical archives are administrator-only. |
| AC-05 | General answers are grounded in approved Drive content and identify the source when available. When evidence is insufficient, explain this and display the school phone number. A failed sync is distinguishable from no published homework. |
| AC-06 | A family link works until the end of the term or until the administrator replaces it. It accepts no more children than its seats and no more Google accounts than the number of seats plus two. Each verified child uses one seat. Another family member joins by typing the full four-part name of a child already confirmed in the family. All members have the same access, limited to the sections of the family's verified children. |
| AC-07 | A full four-part name that matches exactly one student in the current term list links that student's grade and section to the family and uses one seat. A name that matches no student or several students reveals nothing. Three failed attempts in a row lock the link for new accounts and new children until the administrator reviews it. The assistant then guides the family through installing Classroom and adding each subject by invite link. When a link fails it gives the class code and the steps to join with the plus (+) button. After the last subject it offers a study plan or the week's summary. |
| AC-08 | The server and chat withhold section information from unauthorized roles and accounts. Staff access only assigned sections, and family members, including students, access only the sections of their family's verified children. |
| AC-09 | The administrator can upload the cleaned term student list, upload each class's invite link and class code, create family links with seats, review locked links, review mappings and invitations, and access the archive. The dashboard shows counts for frequently asked questions and generalized unusual questions with no source. |
| AC-10 | Personal data is excluded from external model requests and question statistics. API keys stay on the server. Users can access only the current chat. |
| AC-11 | Test a load representing 200 users in the first hour, including a concentrated burst. Record response time, errors, and sync timing before expanding the pilot. The latency threshold remains open. |
| AC-12 | A family can write to the teacher of a child's subject and read the answer. A teacher finds only the conversations of their own subjects and sections. The detailed [rules](../implementation/PHASE_3_PLAN.md#36-teachers-and-messages) are open. |

See the [summary workflow](../workflows/DAILY_AND_WEEKLY_SUMMARIES.md) and [invitation workflow](../workflows/ACCESS_AND_INVITATIONS.md) for details.
