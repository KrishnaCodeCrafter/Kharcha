# Task 19 — Notifications (In-App, then Email)

**Phase:** 5 — Advanced Functionality
**Plan reference:** Module 10 (Notifications and Security Monitoring)
**Depends on:** Tasks 5, 6, 15, 18
**Estimated effort:** 2 days

---

## 1. Goal

Provide a unified notification system: in-app notifications first (financial and security events), with email delivery added afterwards and user-controlled preferences.

## 2. Scope

**In scope**
- `notifications` table and service.
- Producers: budgets, recurring payments, security events.
- API and in-app UI (bell, list page).
- Notification preferences and email delivery (second step).

**Out of scope**
- Push/SMS notifications.

## 3. Detailed Steps

### 3.1 Data model: `notifications`
| Column | Notes |
|---|---|
| id, user_id | |
| category | `financial` or `security` |
| type | see event list below |
| title, body | short, safe text (no sensitive data such as tokens) |
| data (JSONB) | deep-link target (e.g., budget id, transaction id) |
| severity | `info`, `warning`, `critical` |
| dedupe_key | unique per user to prevent duplicates (e.g., `budget:{id}:{period}:80`) |
| read_at, created_at | |
- Index `(user_id, read_at, created_at DESC)`.

### 3.2 Event types
**Financial**
- Budget approaching limit (80%), budget exhausted (100%), budget exceeded (>100%) — from Task 15.
- Upcoming recurring payment — from Task 18.
- Failed scheduled transaction — from Task 18.

**Security**
- New device login, password changed, new session created, account deletion requested — from Tasks 4–6.

### 3.3 Notification service
- Single entry point `notify(user_id, type, payload, dedupe_key)`; idempotent via the unique `dedupe_key`.
- Template registry maps `type` → title/body/link/severity.
- Producers call the service (via domain events or direct calls); refactor the placeholder hooks from earlier tasks to use it.
- Security notifications are **always** delivered and cannot be disabled; financial ones follow user preferences.

### 3.4 API
- `GET /notifications?unread_only=&category=&cursor=`.
- `GET /notifications/unread-count`.
- `POST /notifications/{id}/read`, `POST /notifications/read-all`, `DELETE /notifications/{id}`.
- `GET/PUT /notifications/preferences` (per type: in-app on/off, email on/off; security types locked on).
- Scoped by user; cross-user access → 404.

### 3.5 Frontend
- Bell icon in the top bar with unread badge (poll every N seconds or use SSE/WebSocket later; polling is fine initially).
- Dropdown with latest notifications and a full `/app/notifications` page with filters (All/Unread/Financial/Security), mark read/all read, deep links.
- Preferences section in Settings.
- Accessible live-region announcement for new notifications (optional).

### 3.6 Email delivery (second step)
- Celery task `send_notification_email` triggered after creation when the user's preference allows it.
- Reuse templates and the email service from Task 5; include unsubscribe/preferences link (for non-security emails).
- Rate-limit/batch: digest option for budget alerts (optional).
- Never include sensitive data (full balances, tokens) in emails; link to the app instead.
- Retry with backoff; failures logged without blocking the in-app notification.

## 4. Acceptance Criteria
- [ ] Each listed event produces exactly one notification (dedupe works on retries).
- [ ] Unread count and read/unread state are accurate and user-scoped.
- [ ] Deep links open the correct page.
- [ ] Security notifications cannot be disabled; financial ones respect preferences.
- [ ] Email is sent only when enabled and contains no sensitive data.
- [ ] Notification delivery failure never breaks the originating action (e.g., creating a transaction).

## 5. Tests
- Pytest: dedupe, each producer path, preferences, isolation, email task with mocked sender, failure isolation.
- Playwright: trigger budget threshold → bell badge increments → click → navigates → marks read.

## 6. Deliverables
- Notification service, API, UI, preference management, email delivery task, tests.

## 7. Notes and Pitfalls
- Decouple producers from delivery so new channels can be added without touching business modules.
- Keep notification text free of user-controlled HTML (escape/plain text) to avoid XSS.
