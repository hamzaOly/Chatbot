# Sign-in and Invitations

[School domain](../domain/SCHOOL_DOMAIN.md) · [Privacy and access control](../security/PRIVACY_AND_ACCESS_CONTROL.md)

Google sign-in identifies the user. School records, invitations, and approvals establish access.

## Parent

1. The administrator verifies the parent and children and sends the family a private link.
2. The parent signs in with Google and accepts the approved access. The parent can refer to a child by name. The server resolves the section internally.
3. The father can create an invitation for the mother from the chat, selecting a child already linked to his account. The mother signs in with her own Google account. The administrator must approve the request before granting access for that child.

## Student

1. The student initially uses a personal Google account and submits their full four-part name, grade, section, and WhatsApp number.
2. The server matches the student details and checks whether the number belongs to the father or mother on that same student's school record. Matched data stays out of external model requests.
3. The dashboard shows the invitation to the administrator, who sends it manually to the matching number via WhatsApp Business. The student accepts and receives access to the approved section.

## Staff

The administrator creates a private invitation and selects authorized sections. Staff accept with their Google account and access general school information plus content for those sections.

Single-use invitations, expiry, revocation, and binding student invites to the requesting account are proposed protection details. Their exact periods and revocation policy remain open.
