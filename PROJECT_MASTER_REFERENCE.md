# Al Safwa AI School Assistant

The assistant helps parents, students, and staff find published lessons, homework, and official school information after school hours. Retrieval-augmented generation (RAG) retrieves relevant passages from approved documents and uses them to ground an answer.

## Project Status

| Area | Status |
|---|---|
| Discovery, requirements, and initial architecture | Approved. |
| Technology | React, Capacitor, FastAPI, and PostgreSQL. Google sign-in only. |
| Documentation | Records the approved scope, choices, and implementation plan. |
| First implementation | The [API folder](apps/api/README.md) has a Classroom reader, a multi-account probe, a course inventory export, a Drive text probe, and a homework answer endpoint with a local demo, the database foundation with token encryption, reader account linking, a count-only Classroom measurement command, Google sign-in with administrator-controlled sessions, the term student list import, and family invitation links. The [client folder](apps/client/README.md) has the Arabic-first web chat for confirmed family children, with synthetic lessons and homework, guided Classroom enrollment, and the administrator's dashboard. All 181 API tests and 48 client tests use synthetic data, simulated Google responses, or a local test database. Live school access, the full application, and the APK remain planned. |
| Hosting and language model | Open until privacy, quality, and cost are evaluated. |

The MVP covers all school Classroom courses through four authorized accounts. A small group will pilot it. Timing is flexible. The initial load estimate is 200 users in the first hour after school. Prefer free or lower-cost options that meet the requirements. Present any paid option and its price before approval.

## Documentation Map

| Topic | References |
|---|---|
| Collaboration and approval | [Working instructions](AGENTS.md) |
| MVP scope and acceptance | [Scope](docs/requirements/MVP_SCOPE.md) · [Acceptance criteria](docs/requirements/ACCEPTANCE_CRITERIA.md) |
| System and data flow | [Architecture](docs/architecture/SYSTEM_OVERVIEW.md) · [Google integrations](docs/architecture/GOOGLE_INTEGRATIONS.md) · [Knowledge and RAG](docs/architecture/KNOWLEDGE_AND_RAG.md) |
| Domain terms | [School domain](docs/domain/SCHOOL_DOMAIN.md) |
| Workflows | [Invitations](docs/workflows/ACCESS_AND_INVITATIONS.md) · [Summaries](docs/workflows/DAILY_AND_WEEKLY_SUMMARIES.md) · [Administration](docs/workflows/ADMIN_OPERATIONS.md) |
| Privacy and technical decisions | [Privacy and access control](docs/security/PRIVACY_AND_ACCESS_CONTROL.md) · [Decision log](docs/decisions/README.md) |
| Verification and delivery | [Test plan](docs/testing/TEST_PLAN.md) · [Delivery plan](docs/implementation/DELIVERY_PLAN.md) · [Phase 3 plan](docs/implementation/PHASE_3_PLAN.md) |

## Open Work

Measure Classroom account coverage and synchronization time, agree on a response-time target, review the standardized Excel template, and decide retention periods and rules for holiday posts. Verify Google sign-in on the APK and test Classroom links with pilot accounts.
