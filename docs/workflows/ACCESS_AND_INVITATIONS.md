# Sign-in and Invitations

[School domain](../domain/SCHOOL_DOMAIN.md) · [Privacy and access control](../security/PRIVACY_AND_ACCESS_CONTROL.md) · [Admin operations](ADMIN_OPERATIONS.md)

Google sign-in identifies the user. The term student list, family links, and approvals establish access.

## Term Preparation

The administrator completes these steps at the start of each term.

1. Upload the term student list. Each row holds the student's full four-part name, grade, and section.
2. Prepare the Classroom classes for every section.
3. For each class, upload its invite link, class code, and teacher to the dashboard, linked to its section and subject.

## Family Onboarding

### Family link

1. The administrator searches for the father's name, confirms the siblings that appear, and creates one private link for the family. The number of seats equals the number of children, for example 3. A family can also be created with empty seats.
2. The administrator sends the link manually, for example through WhatsApp.
3. The link opens the web page as an invitation. It works until the end of the term.
4. The father, the mother, and the student may each join with their own Google account and get the same access. A student joins if they have a phone. The family may have as many accounts as its seats plus two, for example 5 accounts for 3 children.

### Child verification

When the administrator already chose the children, the first member follows step 4 and then sees all of them.

1. The first member opens the link and signs in with Google.
2. The assistant asks for each child's full four-part name, up to the number of seats.
3. The server searches the current term student list. It accepts the name only when it matches exactly one student. It then links that student's grade and section to the family and uses one seat.
4. Another member opens the same link, signs in, and types the full four-part name of one child already confirmed in the family.
5. A name that matches no student, or more than one student, reveals nothing. After three failed attempts in a row, the link locks for new accounts and new children until the administrator reviews it. Members who already joined keep their access.

Matching ignores differences in spacing and common Arabic spelling variants, such as forms of hamza on alef and a final taa marbuta written as haa. It never ignores a missing or different name part.

### Guided Classroom enrollment

The father, the mother, or the student may join the classes. The assistant repeats these steps for each verified child.

1. Send the download link for the Google Classroom app and ask whether it is installed.
2. After a yes, send the invite link for the section's first subject and ask whether the subject was added.
3. After a yes, send the next subject's invite link. Continue until every subject of the section is added.
4. If an invite link fails, send that subject's class code and explain how to join in the Classroom app with the plus (+) button. Then continue with the next subject.
5. If the code fails too, the family can skip the subject. The administrator sees it and corrects the link. The family's progress is kept, so another member can continue.
6. When every subject is added, ask whether the family wants the study plan for a specific subject or this week's summary for the child's grade and section, for example grade 5 section B.

After onboarding, any member can ask about a child by name. The server resolves the section internally.

### Changes and end of term

- To add a child later, the administrator adds a seat to the same family. The family confirms the child's name through the same link.
- When the term ends, the link and access to section content stop. After the new list is uploaded, a child whose full name matches exactly one student moves to the new section, and the family needs no new link. The administrator reviews the rest.

## Teachers

1. The administrator writes each class's teacher in the class links file: the name and the email of the teacher's Google account.
2. The teacher opens the same web page as the parents and signs in with that account. They need no link or approval.
3. The teacher finds the messages from families of their subjects and sections, and answers there. Families can write to them from the first sign-in on.
4. To change a teacher, the administrator changes the name and email in the file and uploads it again. The new teacher continues the conversations, and the earlier one loses access on the next request.

A teacher with children at the school also joins their family by its link, with the same account. The [phase 3 plan](../implementation/PHASE_3_PLAN.md#36-teachers-and-messages) has the rules for messages.

## Other Staff

This part is planned. The administrator creates a private invitation and selects authorized sections. Staff accept with their Google account and access general school information plus content for those sections.

## Open Questions

- Where each subject's study plan comes from.
