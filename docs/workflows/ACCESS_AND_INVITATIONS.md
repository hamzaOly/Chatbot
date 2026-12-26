# Sign-in and Invitations

[School domain](../domain/SCHOOL_DOMAIN.md) · [Privacy and access control](../security/PRIVACY_AND_ACCESS_CONTROL.md) · [Admin operations](ADMIN_OPERATIONS.md)

Google sign-in identifies the user. The term student list, family links, and approvals establish access.

## Term Preparation

The administrator completes these steps at the start of each term.

1. Upload the term student list. Each row holds the student's full four-part name, grade, and section.
2. Prepare the Classroom classes for every section.
3. For each class, upload its invite link and class code to the dashboard, linked to its section and subject.

## Parent Onboarding

### Family link

1. The administrator creates a private family link from the dashboard and sets its number of seats to the number of children the family has at the school, for example 3.
2. The administrator sends the link to the parent manually, for example through WhatsApp.
3. The link works only for the first Google account that opens it. Each verified child uses one seat. When the seats are used, the link accepts no more children.

### Child verification

1. The parent opens the link and signs in with Google.
2. The assistant asks how many children the parent has at the school, up to the link's seat count.
3. For each child in turn, the assistant asks for the child's full four-part name.
4. The server searches the current term student list. It accepts the name only when it matches exactly one student. It then links that student's grade and section to the parent account and uses one seat.
5. A name that matches no student, or more than one student, reveals nothing. After three failed attempts, the link locks until the administrator reviews it.

Matching ignores differences in spacing and common Arabic spelling variants, such as forms of hamza on alef and a final taa marbuta written as haa. It never ignores a missing or different name part.

### Guided Classroom enrollment

The assistant repeats these steps for each verified child.

1. Send the download link for the Google Classroom app and ask whether the parent installed it.
2. After a yes, send the invite link for the section's first subject and ask whether the subject was added.
3. After a yes, send the next subject's invite link. Continue until every subject of the section is added.
4. If an invite link fails, send that subject's class code and explain how to join in the Classroom app with the plus (+) button. Then continue with the next subject.
5. When every subject is added, ask whether the parent wants the study plan for a specific subject or this week's summary for the child's grade and section, for example grade 5 section B.

After onboarding, the parent can ask about a child by name. The server resolves the section internally.

## Staff

The administrator creates a private invitation and selects authorized sections. Staff accept with their Google account and access general school information plus content for those sections.

## Open Questions

- Which Google account joins the Classroom classes: the parent's or the child's.
- Whether students sign in to the assistant themselves, and how.
- Whether a second parent, such as the mother, gets access, and how. The earlier flow had the father invite the mother with administrator approval.
- Where each subject's study plan comes from.
- How long a family link stays valid, and how the administrator adds a child to a family later.
