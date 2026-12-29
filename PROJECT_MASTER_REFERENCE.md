# Al Safwa AI School Assistant

The assistant helps parents, students, and staff find published lessons, homework, and official school information after school hours. Retrieval-augmented generation (RAG) retrieves relevant passages from approved documents and uses them to ground an answer.

## Project Status

| Area | Status |
|---|---|
| Discovery, requirements, and initial architecture | Approved. |
| Technology | React, Capacitor, FastAPI, and PostgreSQL. Google sign-in only. |
| Documentation | Records the approved scope, choices, and implementation plan. |
| First implementation | The [API folder](apps/api/README.md) has a Classroom reader, a multi-account probe, a course inventory export, a Drive text probe, and a homework answer endpoint with a local demo, the database foundation with token encryption, reader account linking, a count-only Classroom measurement command, Google sign-in with administrator-controlled sessions, the term student list import, family invitation links, the read that stores Classroom lessons, homework, and announcements, and messages between families and teachers. The [client folder](apps/client/README.md) has the Arabic-first web chat for confirmed family children, which answers from the stored posts, guided Classroom enrollment, messages with teachers, and the administrator's dashboard and weekly archive. All 291 API tests and 82 client tests use synthetic data, simulated Google responses, or a local test database. The real posts of every class with a complete link were read into temporary databases, which were deleted after each trial. No real message has been stored. Live school access, the full application, and the APK remain planned. |
| Hosting | A [computer at the school](docs/decisions/ADR-004-hosting.md), reached through Cloudflare Tunnel. It is the development computer. The site is [installed](deploy/README.md) there with invented data, and starts by itself with the computer. The read, the backup, the domain, and the tunnel are not set up yet. |
| Language model | Open until privacy, quality, and cost are evaluated. |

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
| Running the assistant | [Deployment guide](deploy/README.md) · [Hosting decision](docs/decisions/ADR-004-hosting.md) |
| Verification and delivery | [Test plan](docs/testing/TEST_PLAN.md) · [Delivery plan](docs/implementation/DELIVERY_PLAN.md) · [Phase 3 plan](docs/implementation/PHASE_3_PLAN.md) · [Phase 4 plan](docs/implementation/PHASE_4_PLAN.md) |

## Open Work

Review and publish the privacy policy for students and messages, set up the backup disk, the firewall, the domain, and the tunnel, add phone notifications, agree on a response-time target, and review the standardized Excel template. Verify Google sign-in on the APK and test Classroom links with pilot accounts.
