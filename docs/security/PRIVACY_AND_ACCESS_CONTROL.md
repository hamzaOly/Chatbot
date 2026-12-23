# Privacy and Access Control

[MVP scope](../requirements/MVP_SCOPE.md) · [Invitations](../workflows/ACCESS_AND_INVITATIONS.md)

| Role | General school information | Study content | Administrative tools |
|---|---|---|---|
| Approved parent | Yes | Sections of approved linked children | Invite the mother for a selected child |
| Approved student | Yes | Approved section | None |
| Approved staff | Yes | Sections assigned by the administrator | None |
| Administrator | Yes | Within administrative review permissions | Invitations, mappings, imports, statistics, and archive |

Check identity and grants on the server before retrieving section content or displaying a link. A Google session or pending invitation does not itself grant access. Google applies its own permissions when users open original links.

## Data Boundaries

- Store student names, phone numbers, and parent data within the system, encrypted and access-controlled. Keep verification records out of the search index, chat logs, and model requests.
- Process raw questions and child-name matching internally. An external model receives only a generalized question and cleared excerpts free of personal data. A document may still contain sensitive material after its source is approved. Withhold uncertain content.
- Store API credentials and school-account authorizations on the backend. Use read-only access for Classroom and Drive, encrypted transport, and restricted storage and backups.
- Keep only the current chat context for the user. The archive contains school summaries. Question statistics contain generalized wording and counts, without raw questions, student names, or phone numbers.
- Agree on retention and deletion for session context, verification records, archives, statistics, and backups before processing real data with the chosen hosting setup.

The [test plan](../testing/TEST_PLAN.md) describes verification.
