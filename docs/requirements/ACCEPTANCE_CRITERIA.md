# MVP Acceptance Criteria

[Scope](MVP_SCOPE.md) · [Test plan](../testing/TEST_PLAN.md)

| ID | Acceptance outcome |
|---|---|
| AC-01 | The APK installs on Android and the web chat works. Both clients deliver the same information and access for the same account. The assistant supports Modern Standard Arabic, Jordanian Arabic, and English. |
| AC-02 | Inventory required courses across all four accounts. The school reviews subject-to-section mappings. Renaming a course preserves its mapping. The reply shows the original link, and a pilot parent can open it with their account. |
| AC-03 | Before 18:00 the summary reflects the latest successful sync. Tuesday at 08:00 shows Monday's final summary. At 09:00 a request about today switches to Tuesday. A Monday 18:15 post appears in Tuesday's summary with its original publication date. |
| AC-04 | A Thursday 19:00 post appears in both Thursday's summary and the same week's summary. Friday before 09:00 shows the updated Thursday summary. If the previous day was a holiday, offer the latest completed weekly summary and show it on acceptance. Historical archives are administrator-only. |
| AC-05 | General answers are grounded in approved Drive content and identify the source when available. When evidence is insufficient, explain this and display the school phone number. A failed sync is distinguishable from no published homework. |
| AC-06 | After Google sign-in, parents can access only approved linked children. A pending invitation for the mother grants no access. Approval enables only the selected child. |
| AC-07 | Matching the student's full four-part name, grade, section, and a registered parent's number for the same student prepares an invitation. A mismatch or a number tied only to another student does not. The administrator sends the link manually via WhatsApp. |
| AC-08 | The server and chat withhold section information from unauthorized roles and accounts. Staff access only assigned sections, and students access only their approved section. |
| AC-09 | The administrator can upload cleaned Excel files, review mappings and invitations, and access the archive. The dashboard shows counts for frequently asked questions and generalized unusual questions with no source. |
| AC-10 | Personal data is excluded from external model requests and question statistics. API keys stay on the server. Users can access only the current chat. |
| AC-11 | Test a load representing 200 users in the first hour, including a concentrated burst. Record response time, errors, and sync timing before expanding the pilot. The latency threshold remains open. |

See the [summary workflow](../workflows/DAILY_AND_WEEKLY_SUMMARIES.md) and [invitation workflow](../workflows/ACCESS_AND_INVITATIONS.md) for details.
