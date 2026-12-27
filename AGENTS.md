# Al Safwa School Assistant Working Instructions

- Use English only in repository files, including documentation, source code comments, developer-facing messages, fixtures, and configuration. Keep future changes consistent with this rule. The assistant must still support Arabic, Jordanian dialect, and English at runtime. The one exception is the client's Arabic translation file, `apps/client/src/locales/ar.json`, which holds the Arabic text shown to users and the Arabic words the chat recognizes.
- Start with the [project reference](PROJECT_MASTER_REFERENCE.md), then read the scope and acceptance criteria before proposing a change.
- Explain the purpose and effect of each command before running it. Obtain the owner's approval before creating or editing files, installing dependencies or tools, running database migrations, committing, pushing, merging, or starting a new phase. Apply each approval to the scope the owner authorized.
- Explain what each file does and record important technical choices, their rationale, and their alternatives in the [decision log](docs/decisions/README.md).
- Distinguish planned, implemented, and tested work. Report the tests actually run and what remains unverified.
- Use synthetic examples and test data. Keep school records, phone numbers, and integration credentials out of the repository and operational logs. See [Privacy and Access Control](docs/security/PRIVACY_AND_ACCESS_CONTROL.md).

## Working with the owner

- Speak to the owner in clear Arabic. Use Jordanian Arabic when it makes an explanation easier to understand. Keep all repository files in English.
- Before running each command, briefly explain in Arabic what it does and why it is needed.
- At the end of each task, report in Arabic what changed, what you actually tested, and what remains unverified.
- Recommend one concrete next step based on the current code, test results, and delivery plan. Explain why it matters and what the owner should expect to see.
- When a decision belongs to the owner, give your recommendation and ask one clear question. Once the owner approves a task, carry out its routine steps within the approved scope without asking for approval again. Follow the existing approval rules for new phases, file changes, installations, database migrations, and Git operations.
