# Privacy Policy Draft: Students and Families

[Privacy and access control](PRIVACY_AND_ACCESS_CONTROL.md) · [Phase 3 plan](../implementation/PHASE_3_PLAN.md) · [Published policy](https://hamzaoly.github.io/al-safwa-assistant-site/privacy.html)

**Status:** Draft of 2026-12-27. The owner approved decisions P1 to P9 on the same day. The text about teachers and messages, and the paragraph about the school's computer and Cloudflare, were added after that and still need the owner's review. The school has not reviewed the text, and it is not published. The published policy does not mention the student list, families, students who sign in, teachers, or messages, so real student names must not be saved, and no real family may use the messages, before this text is approved and published.

## Decisions Approved by the Owner

| ID | Question | Decision |
|---|---|---|
| P1 | How long is a term's student list kept? | Until families move to the next term's list, and at most 120 days after the term ends. This covers the summer break. |
| P2 | How long is a family kept without a child in a current list? | It is deleted together with the old student list. |
| P3 | When is a sign-in account deleted? | 12 months after its last Google sign-in, or earlier on request. No session lasts longer than that. |
| P4 | How long is the administration record kept? | 12 months. It holds actions, numbers, and times, without names. |
| P5 | How long do backups keep deleted data? | At most 30 days. |
| P6 | How quickly is a deletion request answered? | Within 14 days, after the school confirms who is asking. |
| P7 | Which contact is published? | An address that belongs to the school instead of a personal one. |
| P8 | How long are messages with teachers kept? | As long as the student list in P1. |
| P9 | Who can read them besides the family and the teacher? | The administrator, only when needed. Every opening is recorded, and both sides are told that the administration can open them. |

## Text for the Published Policy

These sections are added to the published policy, or replace the section with the same name. An Arabic version is needed next to the English one, because most families read Arabic. It belongs on the public site and not in this repository.

### Introduction

> Al-Safwa Assistant is a school assistant operated by Al Safwa School. It helps families see the lessons and homework that teachers publish in Google Classroom, and write to their children's teachers. Fathers, mothers, students, teachers, and other school staff sign in with their Google account. This policy explains what information the assistant keeps, why, for how long, and how to have it removed.

### Student list

> At the start of each term, the school gives the assistant a list with each student's full name, grade, and section. The list holds nothing else: no phone numbers, national numbers, addresses, grades, or health information.
>
> The list has one purpose. It connects each family to its own children, so that the assistant shows a family only their sections. The school may use the father's name inside the full names to find brothers and sisters, and an administrator confirms them. The Excel file itself is not kept after it is read.

### Families

> The school sends each family a private link. The father, the mother, and the student may join with their own Google accounts, and all of them see the same information. The assistant keeps which accounts belong to the family and which students the family or the school confirmed. It does not record whether an account belongs to a parent or a student.
>
> Members of one family can see the sections of all of its children. This is material published for a whole section. It does not include grades or submitted work.
>
> Do not forward your family's link. If it reached someone else, ask the school for a new one.

### Joining Google Classroom

> The assistant can guide you through joining each subject in Google Classroom. It keeps which subjects you said were added and which did not work, so another member of your family can continue. It does not check this with Google. The school sees which families could not join a subject.

### Teachers

> The school gives the assistant the name of each class's teacher and the email address of their Google account. The address lets the teacher sign in and see the messages of their own classes. Families see the teacher's name but not the address.

### Messages with teachers

> Members of a family can write to the teachers of their children's subjects. All accounts of the family and the subject's current teacher see the whole conversation. If the teacher changes, the new teacher can read the earlier messages, and the previous one no longer can. The teacher sees the student's name, grade, and section, and the name on the Google account that wrote.
>
> The school's administration can open a conversation when needed. Each opening is recorded.
>
> Messages are text only. A sent message cannot be changed or deleted from the page.

### Questions in the chat

> The assistant works out what you typed on your own device. Your question is not sent to the school's server and is not kept. Only the chosen child and subject of the question, lessons or homework, are requested from the server. A message to a teacher is different: it is sent to the server and kept. When you confirm a child from a family link, the name you type is sent to the server, compared with the student list, and not stored.

### Students who sign in

> A student may use the assistant as a member of their family. The assistant keeps the same information for a student's account as for any other: the name, the email address, and the Google account identifier. A parent can ask the school to remove a student's account at any time.

### How long we keep information

> | Information | Kept until |
> |---|---|
> | Student list, confirmed children, and your answers about joining classes | The family moves to the next term's list, and no later than 120 days after the term ends |
> | Messages with teachers, and the names and email addresses of the classes' teachers | The same time as the student list |
> | Your account: name, email address, and Google account identifier | 12 months after your last Google sign-in, or until you ask us to delete it |
> | Classroom content | The end of the current term |
> | Record of administrative actions, without names | 12 months |
> | Backups | 30 days |

### Storage and security

> The assistant runs on a computer at the school, and the information is stored there. What you send and receive passes through Cloudflare, an internet company that connects visitors to this computer. Encrypted backups are kept on a second disk.
>
> Students' names, messages, and the names and email addresses of signed-in users and teachers are stored encrypted. Family links and session keys are stored only as one-way codes, so a copy of the database cannot be used to open them. Only the school's administrators can see the student list and the families. A teacher sees a student's name only after the student's family writes to them. The assistant checks a user's access again on every request.

### Asking for access, correction, or deletion

> You can ask the school to show, correct, or delete the information about you or your child. We confirm that you are the student's family first, and answer within 14 days. After deletion, copies in backups disappear within 30 days.
>
> If we delete your account, the messages you sent stay in the conversation without your name until the student list is deleted.

## What Must Be True Before Publishing

The text above promises some things the system does not do yet.

| Promise | State |
|---|---|
| Names, emails, and messages are encrypted, links and session keys are hashed, and access is checked on every request. | Implemented and tested with invented data (V-22, V-26 to V-29, V-43). |
| The Excel file and typed names are not stored. | Implemented. |
| Chat questions stay on the device. | True for the keyword rules. The text must change before a language model is added. |
| Old lists, families, messages, inactive accounts, and old records are deleted on time. | **Partly.** A local command shows what is due and deletes it after confirmation (V-31, V-43). A nightly job does the same without a question. It is rehearsed (V-66), and starts with the school's computer. |
| Classroom content is deleted when the term ends. | **Partly.** The same command and nightly job delete it (V-40). |
| Everything the assistant keeps is described. | Written above, including teachers and [messages](../implementation/PHASE_3_PLAN.md#36-teachers-and-messages). The owner and the school have not reviewed the new parts. |
| Teachers' announcements may name children, and the text above does not say so. | **Open.** Attendance lists and questions about absences are not stored (V-49, V-54). Other announcements, such as thanks to a pupil, are stored and shown to the families of the section. Some also contain a number that looks like a phone number. The owner and the school decide on the text. |
| Opening a conversation is recorded, and both sides know that the administration can open it. | Implemented and tested with invented data (V-43, V-44). |
| The administrator can delete an account on request. | Implemented and tested with invented data (V-31). A student is deleted by importing the list without them. |
| The administrator can show the information held about a person. | **Missing.** The dashboard shows families and children, but not one person's full record. |
| Backups are encrypted and kept for 30 days. | **Partly.** Implemented and tested with invented data (V-65, V-66). It starts with the school's computer. Nothing is backed up today. |
| Data is stored on the school's computer. | **Open.** The owner chose this on 2026-12-28 ([ADR-004](../decisions/ADR-004-hosting.md)). It is the computer that is also used for development and daily work. The site is installed on it with invented data only. |
| What families send and receive passes through Cloudflare. | Written above. The owner and the school have not reviewed it, and someone qualified should confirm that this is allowed. |

## Questions for the School

- Has the school approved sharing the student list with this assistant, and who is responsible for it?
- Does the school have the families' consent, or does it need to ask for it at registration?
- Which requirements of Jordan's Personal Data Protection Law (No. 24 of 2023) apply? Someone qualified should confirm this. This draft is not legal advice.
- May students sign in at every grade, or only from a certain age?
- Do the teachers know that families will write to them, and when are they expected to answer?
- Who in the administration may open a conversation, and for which reasons?
