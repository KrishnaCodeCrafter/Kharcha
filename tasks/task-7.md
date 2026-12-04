# Task 7 — Frontend Foundation: Auth Pages, Guards and Application Shell

**Phase:** 1 — Foundation and Authentication
**Plan reference:** Section 5 (Frontend Page Structure), Module 1, Section 9 step 4
**Depends on:** Tasks 1, 4, 5, 6
**Estimated effort:** 2–3 days

---

## 1. Goal

Build the Angular side of Phase 1: authentication screens, secure token handling, route guards, HTTP interceptors, and the responsive application shell (sidebar on desktop, compact navigation on mobile). Completes the Phase 1 milestone.

## 2. Scope

**In scope**
- Auth routes and pages: login, register, verify-email, forgot-password, reset-password.
- Auth state management, interceptors, guards.
- App shell layout and navigation.
- Settings pages: profile, preferences, security, sessions, account (basic versions).
- Global error/loading/toast handling.

**Out of scope**
- Finance features (later tasks).

## 3. Detailed Steps

### 3.1 Routing structure
Implement the route tree from the plan:
```
/auth/login | register | verify-email | forgot-password | reset-password
/app/dashboard | transactions | transactions/:id | accounts | categories
     budgets | recurring | analytics | notifications
     settings/profile | preferences | security | sessions | import-export | account
```
- Lazy-load each feature route.
- Placeholder pages for routes not yet implemented (clear "coming soon" component).
- Default redirect: unauthenticated → `/auth/login`; authenticated → `/app/dashboard`.

### 3.2 Auth state and token handling
- `AuthService` with signals/RxJS store: `currentUser`, `isAuthenticated`, `isLoading`.
- Keep the **access token in memory only** (not localStorage) — the refresh cookie (HttpOnly) restores the session.
- On app start (`APP_INITIALIZER`), call `/auth/refresh` to restore the session silently.
- `AuthInterceptor`: attach `Authorization: Bearer`, set `withCredentials: true` for auth endpoints, add the CSRF header chosen in Task 4.
- On 401: attempt a **single** refresh (queue concurrent requests while refreshing); if it fails, clear state and redirect to login with `returnUrl`.
- Handle 429 with a friendly "too many attempts" message.

### 3.3 Guards
- `authGuard` — protects `/app/**`.
- `guestGuard` — redirects logged-in users away from `/auth/**`.
- (Optional) `verifiedGuard` for features requiring verified email, plus a persistent "verify your email" banner with a resend button.

### 3.4 Auth pages
- **Register:** email, password (strength meter, policy hints), confirm password, terms checkbox; generic success message.
- **Login:** email, password, "forgot password" link, error display that does not reveal which field was wrong.
- **Verify email:** reads token from URL, calls API, shows success/expired state with resend option.
- **Forgot / reset password:** forms with validation and success states.
- Use typed reactive forms, accessible labels, error messages, and disabled/loading submit state.

### 3.5 Application shell
- Desktop: collapsible sidebar with Dashboard, Transactions, Accounts, Budgets, Analytics, Recurring Payments, Settings.
- Mobile: bottom navigation or compact drawer.
- Top bar: user menu (profile, logout), notification bell placeholder.
- Prominent **Add Transaction** button/FAB visible on main pages (opens a placeholder dialog until Task 12).
- Theme-ready (light/dark optional), consistent spacing and typography tokens.

### 3.6 Settings pages (basic)
- **Profile:** view/edit display name.
- **Preferences:** currency, timezone, date format (searchable selects).
- **Security:** change password form; logout everywhere.
- **Sessions:** table of devices with revoke action; current session highlighted.
- **Account:** request/cancel account deletion with password confirmation.

### 3.7 Shared building blocks
Create reusable pieces now to avoid rework: `PageHeader`, `EmptyState`, `ConfirmDialog`, `LoadingSpinner`, toast/snackbar service, form-field error component, `CurrencyPipe` wrapper (formats minor units → display using user currency; **no float math**), date pipe respecting user timezone/date format.

### 3.7 API typing
- Define TypeScript interfaces for API models; consider generating the client from the FastAPI OpenAPI schema (`openapi-typescript-codegen` / `orval`) to keep frontend and backend in sync.

## 4. Acceptance Criteria
- [ ] A new user can register, verify email, log in, and reach the dashboard placeholder.
- [ ] Refreshing the browser keeps the user logged in (silent refresh) without storing tokens in localStorage.
- [ ] Unauthenticated access to `/app/**` redirects to login and returns to the intended page after login.
- [ ] Expired access token triggers exactly one refresh and retries the failed request.
- [ ] Sessions page lists devices and can revoke another session.
- [ ] Layout is usable at mobile (≈375px) and desktop widths.
- [ ] No tokens or passwords appear in console logs or URLs (other than one-time email tokens).

## 5. Tests (Playwright)
- Register → verify (using test email hook/Mailpit API) → login.
- Wrong credentials show a generic error.
- Guard redirects and returnUrl behavior.
- Session persists across reload; logout clears it.
- Revoke session from the sessions page.
- Basic mobile viewport navigation test.

## 6. Deliverables
- Auth pages, interceptors, guards, app shell, settings pages, shared components, Playwright auth specs.

## 7. Notes and Pitfalls
- Never store the access token in localStorage/sessionStorage.
- Ensure the refresh call is deduplicated to avoid triggering rotation reuse detection with parallel requests — this is a common bug that logs users out unexpectedly.

**Milestone check (end of Phase 1):** a secure multi-user application with protected routes.
