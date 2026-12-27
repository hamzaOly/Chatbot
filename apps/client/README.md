# School Assistant Client

The React chat for parents. Arabic is the default language, and English is one click away. The Android app will package the same code with Capacitor later in milestone 2.6.

| File | Purpose |
|---|---|
| [src/App.tsx](src/App.tsx) | Checks the session and switches between sign-in and chat. |
| [src/SignIn.tsx](src/SignIn.tsx) | Shows the Google button with a one-time nonce from the server. |
| [src/Chat.tsx](src/Chat.tsx) | The conversation: child selection, quick questions, typed questions, and answers. |
| [src/understand.ts](src/understand.ts) | Keyword rules that find the topic and the child in a typed question. |
| [src/Invitation.tsx](src/Invitation.tsx) | The family invitation: type a child's full name and see who is confirmed. |
| [src/Admin.tsx](src/Admin.tsx), [src/adminApi.ts](src/adminApi.ts) | The administrator's dashboard: term, student list, siblings by father's name, families, class links, the last read of posts, and account deletion. |
| [src/Enrollment.tsx](src/Enrollment.tsx) | Joining a child's Classroom classes, one subject at a time. |
| [src/invite.ts](src/invite.ts) | Takes the invitation out of the address and keeps it for this tab only. |
| [src/api.ts](src/api.ts) | Calls to the backend. The session stays in an HTTP-only cookie. |
| [src/google.ts](src/google.ts) | Loads Google Identity Services. |
| [src/i18n.ts](src/i18n.ts) | Language choice, text lookup, and dates. |
| [src/locales/](src/locales/) | Interface text and recognized words. `ar.json` is the only repository file that contains Arabic. |
| [src/App.test.tsx](src/App.test.tsx), [src/Invitation.test.tsx](src/Invitation.test.tsx), [src/Admin.test.tsx](src/Admin.test.tsx) | Tests with simulated server and Google replies. |

The chat answers two questions: what a child studied, and what the homework is. It has no language model. Keyword rules read typed text inside the browser, and the text is never sent to the server. A child is found by full name or first name, and a name alone selects the child and asks for the topic. Answers are built from the posts, status, and dates that the server returns. They list posts by subject, name the subjects that could not be checked, and show the time of the last update.

## Build and Test

Node.js 24 or later is required. From this folder:

```bash
npm ci --ignore-scripts
npm run typecheck
npm test
npm run build
```

## Run Locally

This uses real Google sign-in and the families and posts in the local database. Import a list of invented students and [create a family link](../api/README.md#manage-family-links) first. An account without a family sees no children. To fill in lessons and homework, import invented class links and run the [trial read](../api/README.md#try-it-without-google) shortly before asking.

Build the client first, then run from `apps/api`:

```bash
venv_dir="$(realpath ../../.venv)"
SIGNIN_CLIENT_ID="$(cat ~/.config/al-safwa/signin-client-id)" \
  DATABASE_URL="postgresql+psycopg:///al_safwa_dev" \
  "$venv_dir/bin/python" -m uvicorn app.client_demo:app_from_environment --factory \
  --host 127.0.0.1 --port 8000 --no-access-log
```

Open <http://localhost:8000/>, because Google accepts only the listed origin. The local app redirects `127.0.0.1` there. An administrator account opens on the dashboard and can switch to the chat.
