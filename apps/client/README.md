# School Assistant Client

The React chat for parents. Arabic is the default language, and English is one click away. The Android app will package the same code with Capacitor later in milestone 2.6.

| File | Purpose |
|---|---|
| [src/App.tsx](src/App.tsx) | Checks the session and switches between sign-in and chat. |
| [src/SignIn.tsx](src/SignIn.tsx) | Shows the Google button with a one-time nonce from the server. |
| [src/Chat.tsx](src/Chat.tsx) | The conversation: child selection, quick questions, typed questions, and answers. |
| [src/understand.ts](src/understand.ts) | Keyword rules that find the topic and the child in a typed question. |
| [src/Invitation.tsx](src/Invitation.tsx) | The family invitation: type a child's full name and see who is confirmed. |
| [src/invite.ts](src/invite.ts) | Takes the invitation out of the address and keeps it for this tab only. |
| [src/api.ts](src/api.ts) | Calls to the backend. The session stays in an HTTP-only cookie. |
| [src/google.ts](src/google.ts) | Loads Google Identity Services. |
| [src/i18n.ts](src/i18n.ts) | Language choice, text lookup, and dates. |
| [src/locales/](src/locales/) | Interface text and recognized words. `ar.json` is the only repository file that contains Arabic. |
| [src/App.test.tsx](src/App.test.tsx), [src/Invitation.test.tsx](src/Invitation.test.tsx) | Tests with simulated server and Google replies. |

The chat answers two questions: what a child studied, and what the homework is. It has no language model. Keyword rules read typed text inside the browser, and the text is never sent to the server. Names are matched as they are written in the child list. Answers are built from the status and date that the server returns.

## Build and Test

Node.js 24 or later is required. From this folder:

```bash
npm ci --ignore-scripts
npm run typecheck
npm test
npm run build
```

## Run Locally

This uses real Google sign-in with three synthetic children: Maya with a lesson and homework, Omar with a lesson and no homework, and Lina whose checks fail. Every signed-in user sees the same three, so use it only on your own machine. Build the client first, then run from `apps/api`:

```bash
venv_dir="$(realpath ../../.venv)"
SIGNIN_CLIENT_ID="$(cat ~/.config/al-safwa/signin-client-id)" \
  DATABASE_URL="postgresql+psycopg:///al_safwa_dev" \
  "$venv_dir/bin/python" -m uvicorn app.client_demo:app_from_environment --factory \
  --host 127.0.0.1 --port 8000 --no-access-log
```

A family link from `app.families create` also opens here and confirms children from the imported list. Until milestone 3.3 the chat still answers about the three synthetic children, not the confirmed ones.

Open <http://localhost:8000/>, not `127.0.0.1`, because Google accepts only the listed origin.
