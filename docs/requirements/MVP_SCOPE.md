# MVP Scope

[Project reference](../../PROJECT_MASTER_REFERENCE.md) · [Acceptance criteria](ACCEPTANCE_CRITERIA.md)

## Problem and Goal

Families ask recurring questions after school and may need to open several Classroom courses to see lessons and homework. A parent can ask about a child by name and receive a subject-by-subject summary for that child's section with the original post links. Approved users can ask questions about enrollment, school hours, holidays, and other official school information.

## Included

- A text-only web app and installable Android APK with a shared backend and database. The assistant supports Modern Standard Arabic, Jordanian Arabic, and English.
- Parents, students, staff, and the administrator. Sign-in uses Google. Invitations and approvals determine access to sections.
- Family onboarding through a private invitation link that works until the end of the term, with one seat per child. The father, the mother, and the student may join with their own Google accounts and get the same access. The first member confirms each child by full four-part name against the term student list. The assistant then guides the family through installing Google Classroom and joining each subject, by invite link or class code. It then offers a subject's study plan or the week's summary for the child's section.
- All school Classroom courses across all subjects and sections, read through four authorized school accounts. Start with a small pilot across user groups.
- Section-wide lessons, homework, exams, and teachers' announcements from published announcements, coursework, and materials, with links and daily and weekly summaries. Only the administrator can access the historical weekly archive.
- Text messages between a family and the teacher of a child's subject, started by the family. The owner added this and approved its [rules](../implementation/PHASE_3_PLAN.md#36-teachers-and-messages) on 2026-12-27.
- One approved read-only Drive folder containing Google Docs and PDFs. When evidence is insufficient, provide the official school phone number for manual follow-up.
- An admin dashboard for family links and their seats, invitations, access, the term student list upload, holidays, each class's invite link, class code, and teacher, course mappings, the weekly archive, and generalized question statistics. The administrator sends each family link manually, for example through WhatsApp.

## Deferred

Internal staff documents, individual student assignments, daily history for users, images, automated WhatsApp sending, and the history of past questions to the assistant. Source grounding and privacy apply during the pilot.

The schedule is flexible. Use 200 users in the first hour after school as the initial load estimate. See the [architecture](../architecture/SYSTEM_OVERVIEW.md) and [privacy rules](../security/PRIVACY_AND_ACCESS_CONTROL.md).
