# Google Integrations

[Architecture](SYSTEM_OVERVIEW.md) · [Course mapping](../workflows/ADMIN_OPERATIONS.md)

| Integration | Planned behavior |
|---|---|
| Google sign-in | The server verifies the Google identity and applies local invitations and grants. Sign-in identity is separate from the school reader accounts. |
| Classroom | Four authorized school accounts grant read access to published announcements, assignments, and course materials. Keep each post's source ID, publication time when verified, link, and relevant text. |
| Drive | Read Google Docs and PDFs from one approved folder. Process updates and removals as sources change. |

Use Google course IDs for stable mappings. The administrator confirms grade, section, and subject when naming is inconsistent. When accounts overlap, deduplicate by course ID. Withhold unmapped courses from answers until the school approves their mapping.

Update posts by source ID and original timestamp so repeated synchronizations do not duplicate them. Measure coverage and duration before choosing a sync interval. Verify that pilot parents can open Classroom links with their own accounts. The first version reads published text. Non-text attachments require separate evaluation.
