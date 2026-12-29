# Initial Architecture

[Project reference](../../PROJECT_MASTER_REFERENCE.md) · [Shared backend decision](../decisions/ADR-001-shared-backend.md)

```mermaid
flowchart LR
    Web["React web app and admin dashboard"] --> API["Shared FastAPI backend"]
    APK["React in Capacitor Android APK"] --> API
    API --> DB["PostgreSQL"]
    Classroom["Google Classroom"] --> Jobs["Synchronization jobs"]
    Drive["Approved Drive folder"] --> Jobs
    Jobs --> DB
    API --> AI["Optional language model with approved content"]
```

- React provides the chat and web admin dashboard. Capacitor packages the chat as an APK.
- FastAPI verifies identity, role, and section grants, applies summary rules, and serves both clients. It also stores the messages between families and teachers. Open pages ask it for new ones, and there is no push channel yet.
- PostgreSQL stores relationships, authorization, source content, messages, summaries, and the search index. Restrict access to the verification records to authorized operations.
- Scheduled jobs read Classroom and Drive and update shared content.
- The server, the database, and the jobs run on [one computer at the school](../decisions/ADR-004-hosting.md), which families reach through Cloudflare Tunnel. The [deployment guide](../../deploy/README.md) has the services and their times. The site is installed with invented data. The jobs and the tunnel are not running yet.

The server resolves a parent question about a named child to an authorized section and time window, then reads structured Classroom content. For general school questions, it searches approved Drive documents. An external model may help formulate an answer under the [privacy rules](../security/PRIVACY_AND_ACCESS_CONTROL.md). The server controls citations and source links.

See [Google integrations](GOOGLE_INTEGRATIONS.md) and the [RAG workflow](KNOWLEDGE_AND_RAG.md).
