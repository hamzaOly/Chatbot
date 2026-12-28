# Privacy and Access Control

[MVP scope](../requirements/MVP_SCOPE.md) · [Invitations](../workflows/ACCESS_AND_INVITATIONS.md)

| Role | General school information | Study content | Messages | Administrative tools |
|---|---|---|---|---|
| Family member: father, mother, or student | Yes | Sections of all children verified in the family | With the teachers of these children | None |
| Teacher | Yes | None through teaching | With families of the subjects and sections they teach | None |
| Approved staff | Yes | Sections assigned by the administrator | None | None |
| Administrator | Yes | Within administrative review permissions | Opens a conversation when needed, and each opening is recorded | Invitations, mappings, imports, statistics, and archive |

One account can be both a teacher and a family member. Each permission is checked on its own.

Check identity and grants on the server before retrieving section content or displaying a link. A Google session or pending invitation does not itself grant access. Google applies its own permissions when users open original links.

## Family Links and Class Invitations

- A four-part name is not secret, so the private family link is the main protection and the name is a confirmation. Generate each link from a long random value. Store only its hash. Keep the value after `#` in the address so that it does not reach access logs.
- A link works until the end of the term and can be forwarded, so it has limits. It accepts no more children than its seats and no more accounts than its seats plus two. Each new account must type the full four-part name of a child already confirmed in the family. The administrator can see how many accounts joined, remove one, or replace the link.
- Section access stops when the term ends. After the new list is uploaded, a child whose full name matches exactly one student moves to the new section. The administrator reviews the rest.
- A student sees the sections of siblings in the same family. This is section-wide content without grades or submissions.
- Three failed name attempts in a row lock the link for new accounts and new children until the administrator reviews it. A failed attempt reveals nothing about whether a student exists.
- Anyone with a class invite link or class code can ask to join that class. Show them only to a family with a verified child in that section, and only for that section. Keep them out of logs, question statistics, and model requests.

## Messages

- The class links file decides who teaches a class. The server compares its email with the one Google verified at sign-in. A wrong address gives its owner the class's conversations, so review the addresses before the upload.
- Look up the family, the child, and the teacher on every request. Someone else's conversation gets the same reply as a missing one.
- Tell both sides in every conversation that the school's administration can open it. The administrator sees who waits for an answer without the text. Opening the text needs a confirmation and adds an audit event without names.
- Store message texts and the teachers' names and emails encrypted. Keep them out of logs, audit details, replies to refused requests, and model requests.
- Delete messages with the student list. Nobody can open the messages of an earlier term. After an account is deleted, its messages stay in the conversation without a name.
- Describe messages in the published privacy policy before real use.

## Sessions

- After Google sign-in verifies a parent or student, the server issues its own session valid for up to four months (120 days). The user signs in again when it expires.
- Only the administrator can extend sessions, for one user or for all parents. No session lasts more than one year from the Google sign-in that created it. After that the user signs in with Google again.
- The session proves identity only. The server checks current grants on every request, so revoking a grant, removing a child link, or revoking the session takes effect immediately.
- The web client keeps the session in a secure, HTTP-only cookie. The Android client keeps it in secure device storage. Neither client stores Google tokens.
- Teachers have the same sessions as parents. The teacher's pages also need a Google sign-in from the last 30 days.
- Session length for other staff and the administrator remains open.

## Data Boundaries

- Store the term student list, family links, and parent data within the system, encrypted and access-controlled. Keep verification records out of the search index, chat logs, and model requests.
- Store published Classroom posts as readable text, because the whole class sees them. Keep only their title, link, and time, and delete them when the term ends. Never store posts for chosen students. Never store attendance lists or questions about absences either, because they name children.
- Messages between families and teachers are personal, unlike published posts. Follow the [rules for messages](#messages).
- Process raw questions and child-name matching internally. An external model receives only a generalized question and cleared excerpts free of personal data. A document may still contain sensitive material after its source is approved. Withhold uncertain content.
- Store API credentials and school-account authorizations on the backend. Use read-only access for Classroom and Drive, encrypted transport, and restricted storage and backups.
- Keep only the current chat context for the user. The archive shows the stored posts of a section and keeps no copy of them. Question statistics contain generalized wording and counts, without raw questions, student names, or phone numbers.
- Agree on retention and deletion for session context, verification records, archives, statistics, and backups before processing real data with the chosen hosting setup. The [privacy policy draft](PRIVACY_POLICY_DRAFT.md) holds the periods the owner approved and lists what is still missing.

The [test plan](../testing/TEST_PLAN.md) describes verification.
