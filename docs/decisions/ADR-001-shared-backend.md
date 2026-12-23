# ADR-001: Shared Backend for Web and APK

**Status** Approved.

**Context** Both clients must apply the same permissions and answer from the same evidence.

**Decision** Use one API, database, and retrieval engine for both clients. Keep authorization, study content rules, and integrations on the server.

**Alternatives** Separate backends increase synchronization and testing work. Moving rules into clients distributes authorization logic and makes enforcement harder.

**Consequences** Both clients reuse the same server behavior. Test service readiness and errors on both platforms, since a backend failure affects both.

[Architecture](../architecture/SYSTEM_OVERVIEW.md) · [Decision log](README.md)
