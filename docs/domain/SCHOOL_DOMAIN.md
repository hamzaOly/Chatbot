# School Domain

[Architecture](../architecture/SYSTEM_OVERVIEW.md) · [Access rules](../workflows/ACCESS_AND_INVITATIONS.md)

| Concept | Meaning |
|---|---|
| Account | A Google identity associated with an application user. The application grants roles and access. |
| Student and verification record | A student has a full four-part name, grade, and section. The term student list, uploaded from Excel at the start of each term, supplies the verification record. |
| Family, link, and seat | A family groups its verified children and the Google accounts of the father, the mother, and the student. The administrator sends it one private link that works until the end of the term. It has one seat per child and accepts up to the number of seats plus two accounts. |
| Family access | Every member of a family can access section-wide content for all of its verified children. The system does not record whether a member is a parent or a student. |
| Class invite link and class code | Two ways to join a Classroom class. The assistant sends the invite link first and the class code when the link fails. |
| Grade, section, and subject | The grade may be fifth grade, the section A, and the subject mathematics. An approved Classroom course maps to its section and subject. |
| Teacher | The Google account whose email the class links file gives for a class. The teacher answers families of that subject and section. |
| Conversation | The messages between a family and the teacher of one child's subject. It continues when the teacher changes and is deleted with the student list. |
| Classroom course and post | A course is a subject space for a section. A post is published coursework, material, or an announcement with its own identity, time, and link. |
| Invitation and approval | An invitation permits acceptance of a specific registration or relationship, such as a staff invitation. |
| School day and holiday | A school day is a day from Sunday to Thursday that is not in a holiday. The administrator enters the holidays of a term, each with a name, a first day, and a last day. |
| Daily and weekly summary | Section-wide material for a day or week with source references. The administrator can access the historical weekly archive. |
| Document and passage | An approved Drive file and a searchable excerpt linked to its source. |
| Question statistic | A generalized representation of a recurring question or an unusual question with no source. It excludes personal information. |

The implementation phase will review the database tables, keys, and indexes.
