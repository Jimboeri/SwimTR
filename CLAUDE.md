# CLAUDE.md — SwimTR / SwimSafe Project

## Coding preferences

- Prefer Python & Django for backend work when appropriate.
- Prefer container-based deployments and reproducible local environments.
- Keep project documentation current and merge-friendly.

## Project overview

SwimTR is a swim safety application concept focused on open-water swim planning and emergency check-ins. The project includes swim scheduling, location tracking, and alerting flows for users who fail to check in after a planned swim.

SwimSafe, as captured in the imported GitHub repo, is the same domain concept described in more detail below: users register planned swims, share their location, and check in when they finish. If a swimmer fails to check in within their estimated window, the system automatically notifies their emergency contact.

## Tech stack

- Frontend: React (Vite), TailwindCSS
- Backend: Node.js with Express
- Database: PostgreSQL via Prisma ORM
- Notifications: Twilio (SMS), SendGrid (email)
- Hosting: Railway (backend + DB), Vercel (frontend)
- Auth: Clerk (managed auth, JWT)

## Project structure

```text
swimTR/
├── client/               # React frontend (Vite)
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── hooks/
│   │   └── lib/          # API client, utils
├── server/               # Express backend
│   ├── routes/
│   ├── services/         # Business logic (notifications, swim state)
│   ├── jobs/             # Scheduled jobs (overdue swim checker)
│   ├── prisma/
│   │   └── schema.prisma
│   └── index.ts
├── android-nfc-poc/      # Android/NFC proof of concept
├── poc/                  # Lightweight front-end prototype
├── docs/                 # Plans and product specs
├── CLAUDE.md
└── README.md
```

## Key domain concepts

- Swim: a planned open-water swim session created by a user, with a start time, estimated duration, and location.
- ICE contact: a named emergency contact with phone/email information that is notified if a swim is not completed in time.
- Check-in: the action a user takes when they have safely finished a swim.
- Overdue swim: a swim whose expected end time has passed and the user has not checked in.

## Common commands

```bash
# Install deps
npm install

# Run dev servers (from root)
npm run dev

# Run backend only
cd server && npm run dev

# Run frontend only
cd client && npm run dev

# Database migrations
cd server && npx prisma migrate dev

# Run tests
npm test

# Lint
npm run lint
```

## Coding conventions

- Use TypeScript everywhere (strict mode).
- API routes follow REST conventions such as `GET /swims`, `POST /swims`, and `PATCH /swims/:id/complete`.
- All times are stored and transmitted as UTC ISO 8601 strings.
- Database column names use snake_case; TypeScript variables use camelCase (Prisma handles mapping).
- Error responses return `{ error: string, code: string }`.
- Environment variables are loaded from `.env`; secrets are never hardcoded.

## Critical business logic

1. When a swim is created, schedule a job to fire at `startTime + estimatedDuration + gracePeriod (15 min)`.
2. If the swimmer has not checked in by then, trigger the ICE notification.
3. Once notified, do not send duplicate notifications; mark the swim as `ALERT_SENT`.
4. Users must be able to cancel a swim before it starts to prevent false alerts.
5. A completed or cancelled swim must not trigger notifications.

## Swim state machine

```text
PLANNED → ACTIVE → COMPLETED
                 → OVERDUE → ALERT_SENT
PLANNED → CANCELLED
```

## Environment variables required

```text
DATABASE_URL
CLERK_SECRET_KEY
TWILIO_ACCOUNT_SID
TWILIO_AUTH_TOKEN
TWILIO_FROM_NUMBER
SENDGRID_API_KEY
SENDGRID_FROM_EMAIL
```

## Testing notes

- Use Jest + Supertest for backend API tests.
- Use Vitest + React Testing Library for frontend tests.
- Mock Twilio and SendGrid in tests; never send real notifications in test mode.
- A seed script is available via `npm run db:seed`.

