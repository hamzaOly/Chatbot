# School Assistant Client

The React app for parents, teachers, and the administrator. Arabic is the default language, and English is one click away. The Android app will package the same code with Capacitor later in milestone 2.6.

| File | Purpose |
|---|---|
| [src/App.tsx](src/App.tsx) | Checks the session and switches between sign-in and the pages that the account may open: the dashboard, the archive, the chat, and the messages from families. |
| [src/SignIn.tsx](src/SignIn.tsx) | Shows the Google button with a one-time nonce from the server. |
| [src/Chat.tsx](src/Chat.tsx) | The conversation: child selection, quick questions, typed questions, and answers. |
| [src/Posts.tsx](src/Posts.tsx) | Lists posts with their subjects, links, and dates, for the chat and the archive. |
| [src/understand.ts](src/understand.ts) | Keyword rules that find the topic, the child, and the week in a typed question. |
| [src/Messages.tsx](src/Messages.tsx) | Messages with teachers: a child's teachers, the teacher's list of conversations, and one conversation. |
| [src/ChildPicker.tsx](src/ChildPicker.tsx) | Chooses a child and shows how many new messages are about each one. |
| [src/refresh.ts](src/refresh.ts) | Asks the server again while the page is visible, and lets the phone's Back button close one view. |
| [src/Update.tsx](src/Update.tsx) | Offers a newer version of the site to a page that is already open. |
| [src/Invitation.tsx](src/Invitation.tsx) | The family invitation: type a child's full name and see who is confirmed. |
| [src/Admin.tsx](src/Admin.tsx), [src/adminApi.ts](src/adminApi.ts) | The administrator's dashboard: term, holidays, student list, siblings by father's name, families, class links, the last read of posts, and account deletion. |
| [src/AdminMessages.tsx](src/AdminMessages.tsx) | The dashboard's conversations with their waiting times, and the classes that families cannot write to. |
| [src/Archive.tsx](src/Archive.tsx) | The administrator's archive: the posts of a chosen section and week. |
| [src/Enrollment.tsx](src/Enrollment.tsx) | Joining a child's Classroom classes, one subject at a time. |
| [src/invite.ts](src/invite.ts) | Takes the invitation out of the address and keeps it for this tab only. |
| [src/api.ts](src/api.ts) | Calls to the backend. The session stays in an HTTP-only cookie. |
| [src/google.ts](src/google.ts) | Loads Google Identity Services. |
| [src/i18n.ts](src/i18n.ts) | Language choice, text lookup, and dates. |
| [src/locales/](src/locales/) | Interface text and recognized words. `ar.json` is the only repository file that contains Arabic. |
| [src/App.test.tsx](src/App.test.tsx), [src/Invitation.test.tsx](src/Invitation.test.tsx), [src/Enrollment.test.tsx](src/Enrollment.test.tsx), [src/Messages.test.tsx](src/Messages.test.tsx), [src/Admin.test.tsx](src/Admin.test.tsx), [src/Archive.test.tsx](src/Archive.test.tsx), [src/Update.test.tsx](src/Update.test.tsx) | Tests with simulated server and Google replies. |

The chat answers two questions: what a child studied, and what the homework is. It has no language model. Keyword rules read typed text inside the browser, and the text is never sent to the server. A child is found by full name or first name, and a name alone selects the child and asks for the topic. Answers are built from the posts, status, and dates that the server returns. They list posts by subject, name the subjects that could not be checked, and show the time of the last update. Exams and teachers' announcements follow under their own headings, whichever question was asked. An announcement for several subjects appears once and names up to three of them. On a day without school the answer shows the week under its days, the newest first. On a school day a button under the answer asks for the week, and so does a typed question that names it.

A parent opens the messages with a button, or by typing that they want to write to the teacher. Unlike questions, messages go to the server and are kept. An open conversation asks for new messages every 15 seconds, and lists and counts are renewed every 30 seconds. Text that was not sent stays in memory until the session ends.

An open page checks for a newer version of the site every minute, and when it is shown again. It then shows a bar with a button that reloads the page. The reload clears the answers in the chat, and the button asks first if a message was not sent.

## Build and Test

Node.js 24 or later is required. From this folder:

```bash
npm ci --ignore-scripts
npm run typecheck
npm test
npm run build
```

## Run Locally

This uses real Google sign-in and the families and posts in the local database. Import a list of invented students and [create a family link](../api/README.md#manage-family-links) first. An account without a family sees no children. To fill in lessons and homework, import invented class links and run the [trial read](../api/README.md#try-it-without-google) shortly before asking. The API README has the steps for [trying the messages](../api/README.md#messages-between-families-and-teachers).

Build the client first, then run from `apps/api`:

```bash
venv_dir="$(realpath ../../.venv)"
SIGNIN_CLIENT_ID="$(cat ~/.config/al-safwa/signin-client-id)" \
  DATABASE_URL="postgresql+psycopg:///al_safwa_dev" \
  "$venv_dir/bin/python" -m uvicorn app.client_demo:app_from_environment --factory \
  --host 127.0.0.1 --port 8000 --no-access-log
```

Open <http://localhost:8000/>, because Google accepts only the listed origin. The local app redirects `127.0.0.1` there. An administrator account opens on the dashboard and can switch to the archive and the chat. After another build, the server needs no restart, and an open page offers the new version within a minute.
