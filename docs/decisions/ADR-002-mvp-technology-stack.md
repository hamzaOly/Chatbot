# ADR-002: MVP Technology Stack

**Status** Approved.

**Decision** Use React for the interface, Capacitor for the APK, FastAPI for the backend, and PostgreSQL for storage. Hosting was decided later in [ADR-004](ADR-004-hosting.md). The language model provider remains open.

**Context and alternatives** The text chat is suitable for a shared React interface across web and Android. Flutter suits more customized mobile interfaces. FastAPI supports a Python-based document and data workflow. NestJS offers a shared TypeScript language across client and server. Evaluate PostgreSQL text search first and consider `pgvector` if retrieval quality requires it.

**Consequences** Test Google sign-in, source links, and APK installation early. Prefer free or affordable options that meet privacy and readiness needs. Present the cost of a paid option before approval.

[Architecture](../architecture/SYSTEM_OVERVIEW.md) · [Decision log](README.md)
