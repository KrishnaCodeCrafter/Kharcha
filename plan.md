# **Expense Tracking Website — Development Roadmap**

I recommend building this as a **multi-user personal finance platform**, but developing it in stages rather than implementing every feature at once. The most important foundation is a reliable financial ledger: accounts, transactions, transfers, currencies, and balances must work correctly before you build advanced analytics.

Since you already have experience with Angular, TypeScript, FastAPI, and Playwright, an Angular + FastAPI architecture would be a practical starting point.&#x20;



# Expense Tracking Website — Project Plan

## 1. Project Vision

Build a secure, responsive, multi-user expense tracking application that enables individuals to manage their income, expenses, accounts, budgets, recurring payments, and financial insights.

The application should provide:

- A centralized view of personal finances.
- Accurate account balances and transaction history.
- Budget tracking and spending alerts.
- Analytics to understand spending patterns.
- Secure financial data management.
- Import and export capabilities.

### Primary design principles

1. Accuracy: Financial calculations must never rely on floating-point arithmetic.
2. Security: Every user's financial data must remain isolated.
3. Consistency: Transactions, transfers, and account balances must stay synchronized.
4. Usability: Common actions should require minimal clicks.
5. Scalability: The architecture should support additional financial features without major restructuring.

---

## 2. Recommended Technology Stack

| Layer             | Recommended Technology                      |
| ----------------- | ------------------------------------------- |
| Frontend          | Angular + TypeScript                        |
| UI styling        | Angular Material or Tailwind CSS            |
| Charts            | Apache ECharts or Chart.js                  |
| Backend           | Python + FastAPI                            |
| Database          | PostgreSQL                                  |
| ORM               | SQLAlchemy                                  |
| Migrations        | Alembic                                     |
| Authentication    | JWT access tokens + rotating refresh tokens |
| Password hashing  | Argon2id                                    |
| Background jobs   | Celery + Redis                              |
| File storage      | S3-compatible private object storage        |
| API documentation | OpenAPI / Swagger                           |
| Frontend testing  | Playwright                                  |
| Backend testing   | Pytest                                      |
| Deployment        | Docker + Nginx                              |

### High-level architecture

```
                   USER
                    |
                    v
          Angular Frontend
                    |
              HTTPS / API
                    |
                    v
             FastAPI Backend
                    |
       +------------+------------+
       |            |            |
       v            v            v
 Authentication  Finance      Analytics
    Module        Module       Module
       |            |            |
       +------------+------------+
                    |
                    v
                PostgreSQL
                    |
          +---------+---------+
          |                   |
          v                   v
       Redis             Object Storage
          |
          v
    Background Workers
    - Recurring payments
    - Notifications
    - Statement imports
    - Scheduled exports
```

Keep the backend modular. Each major business domain should have its own routers, services, schemas, and data-access layer.

---

## 3. Application Modules

### Module 1: Authentication and User Management

Implement account security before financial functionality.

**Features**

- Email and password registration.
- Email verification.
- Login and logout.
- Optional Google OAuth.
- Password reset through time-limited links.
- Argon2id password hashing.
- Short-lived access tokens.
- Rotating refresh tokens stored in secure HttpOnly cookies.
- Session and device management.
- Password change and account deletion.
- User preferences: currency, timezone, and date format.

**Important implementation details**

- Store refresh-token hashes, not raw refresh tokens.
- Revoke previous refresh tokens when rotation detects reuse.
- Add rate limiting to authentication endpoints.
- Protect cookie-based authentication against CSRF.
- Never accept a user ID from the client as proof of ownership.
- Derive the authenticated user from the validated session or token.

**Deliverable:** Users can securely register, log in, manage sessions, and maintain their own profiles.

### Module 2: Financial Accounts

Create the account system before implementing transactions.

**Account types**

- Cash
- Savings account
- Current account
- Credit card
- Digital wallet
- Other

**Account information**

- Account name
- Account type
- Currency
- Opening balance
- Credit limit, where applicable
- Institution or provider name
- Account status
- Creation date

**Important business logic**

Current balances should be derived from the opening balance and posted account entries rather than maintained as independently editable values.

Define credit-card balance semantics separately from cash and bank balances so purchases, repayments, and refunds are calculated correctly.

**Deliverable:** Users can create accounts and see accurate balances.

### Module 3: Transaction and Ledger Engine

This is the most important module of the entire application.

**Transaction types**

- Expense
- Income
- Transfer

**Transaction fields**

- Transaction ID
- User ID
- Transaction type
- Amount
- Currency
- Transaction date and time
- Merchant or payee
- Category
- Sub-category
- Account
- Notes
- Tags
- Attachment
- Created and updated timestamps
- Deleted or voided status

**Core operations**

- Create transaction.
- View transaction details.
- Edit transaction.
- Soft-delete or void transaction.
- Search and filter.
- Bulk update and categorization.

**Transfer logic**

A transfer between two accounts must produce corresponding entries:

Example: Transfer ₹5,000 from Bank Account A to Bank Account B.

- Bank A: -₹5,000
- Bank B: +₹5,000
- Total expense: ₹0
- Total income: ₹0

Transfers must not be counted as income or expenses in analytics.

**Financial precision**

Use integer minor units or fixed-point decimal values, never floating-point values.

For integer storage, account for currency-specific minor-unit precision. Store the original currency and, where currency conversion is required, preserve the exchange rate and converted amount used at transaction time.

**Deliverable:** A reliable transaction engine with accurate balances and transfer handling.

### Module 4: Categories and Tags

Provide default categories during onboarding.

**Expense categories**

- Food and Dining
- Transportation
- Shopping
- Housing
- Bills and Utilities
- Healthcare
- Entertainment
- Education
- Travel
- Personal Care
- Miscellaneous

**Income categories**

- Salary
- Freelancing
- Business
- Investments
- Interest
- Gifts
- Other Income

**Category functionality**

- Create custom categories.
- Edit category names.
- Select icons and colors.
- Create sub-categories.
- Archive categories.
- Assign categories to transactions.

**Tags**

Allow multiple tags per transaction.

Examples:

- Vacation
- Reimbursable
- Work
- Tax deductible
- Emergency

**Deliverable:** Users can organize transactions according to their own financial habits.

### Module 5: Budgets and Recurring Transactions

#### Budgets

Users should be able to create:

- Overall monthly budgets.
- Category-specific budgets.
- Custom-period budgets.
- Optional budget rollover.

Example:

| Category       | Monthly Budget |
| -------------- | -------------- |
| Food           | ₹8,000         |
| Transportation | ₹3,000         |
| Shopping       | ₹5,000         |
| Entertainment  | ₹2,000         |

Calculate actual spending against each budget.

Configure notification thresholds such as:

- 80%: Approaching budget limit.
- 100%: Budget exhausted.
- Above 100%: Budget exceeded.

#### Recurring transactions

Support:

- Daily
- Weekly
- Monthly
- Yearly
- Custom intervals

Examples:

- Monthly rent.
- Internet subscription.
- Salary credit.
- Insurance premium.
- Streaming subscription.

Provide two modes:

1. Automatic transaction generation.
2. Upcoming payment reminder with one-click confirmation.

Use background workers and idempotency constraints to prevent duplicate transaction generation.

**Deliverable:** Users can plan budgets and manage recurring financial activity.

### Module 6: Dashboard

Create the primary landing page after login.

**Dashboard components**

Summary cards:

- Total balance
- Monthly income
- Monthly expenses
- Net cash flow
- Remaining budget
- Savings rate

Charts:

- Income versus expenses.
- Monthly spending trend.
- Category-wise expenses.
- Account balance distribution.

Additional sections:

- Recent transactions.
- Upcoming recurring payments.
- Budget progress.
- Top spending categories.

The dashboard should provide a useful financial overview without requiring users to visit the analytics page.

### Module 7: Analytics — `/analytics`

Build analytics as an independent module.

#### A. Financial summary

Display:

- Total expenses.
- Total income.
- Net cash flow.
- Savings rate.
- Average daily spending.
- Average monthly spending.
- Transaction count.

Include comparisons with the previous equivalent period.

#### B. Spending trends

Interactive charts grouped by:

- Day
- Week
- Month

Allow switching between:

- Expenses
- Income
- Net cash flow

#### C. Category breakdown

Provide donut and horizontal bar charts showing:

- Category spending.
- Sub-category spending.
- Percentage of total expenses.
- Number of transactions.
- Budget utilization.

#### D. Merchant analysis

Display:

- Top merchants by spending.
- Most frequently visited merchants.
- Average transaction amount.
- Spending over time.

#### E. Account breakdown

Display the distribution of money across:

- Bank accounts.
- Cash.
- Credit cards.
- Digital wallets.

#### F. Budget performance

Compare budgeted spending with actual spending.

Highlight categories that are:

- Within budget.
- Approaching their limits.
- Over budget.

#### G. Analytics filters

Provide global filters for:

- This month.
- Last 30 days.
- Last 3 months.
- This year.
- Previous year.
- Custom date range.
- Account.
- Category.
- Tag.

Clicking a chart segment or category should open the transaction page with the corresponding filters already applied.

**Deliverable:** A comprehensive financial analytics experience.

### Module 8: Receipts and Attachments

Allow users to upload:

- Receipt images.
- Invoices.
- PDF statements.
- Other supporting documents.

Implementation requirements:

- MIME-type validation.
- Maximum upload size.
- Private storage.
- Randomized object names.
- Expiring signed URLs.
- User-specific authorization checks.
- Malware scanning where appropriate.

Attach files to individual transactions.

### Module 9: Import and Export

#### Export

Support:

- CSV.
- Excel.
- PDF.

Allow users to export:

- Complete transaction history.
- Selected transactions.
- Transactions within a custom date range.
- Account-specific records.

#### Import

Build a statement-import workflow:

1. Upload CSV statement.
2. Select or detect bank format.
3. Map statement columns.
4. Preview parsed transactions.
5. Validate dates and monetary amounts.
6. Detect potential duplicates.
7. Allow category assignment.
8. Confirm import.
9. Generate an import report.

Do not import duplicate records automatically.

### Module 10: Notifications and Security Monitoring

**Financial notifications**

- Budget approaching limit.
- Budget exceeded.
- Upcoming recurring payment.
- Failed scheduled transaction.

**Security notifications**

- New device login.
- Password changed.
- New session created.
- Account deletion requested.

Start with in-app notifications and add email notifications afterward.

### Module 11: Audit Logs and Production Readiness

Record important events:

- Account creation.
- Transaction creation, modification, and deletion.
- Budget changes.
- Password changes.
- Login and logout events.
- Data exports.
- Account deletion.

Also implement:

- Centralized error handling.
- API rate limiting.
- Automated backups.
- Database migration strategy.
- Structured application logs.
- Health-check endpoints.
- Monitoring and alerting.

---

## 4. Database Design

Use PostgreSQL as the primary database.

Recommended core tables:

| Table            | Purpose                             |
| ---------------- | ----------------------------------- |
| users            | User accounts and credentials       |
| user_preferences | Currency, timezone, and preferences |
| sessions         | Active and revoked sessions         |
| accounts         | Bank, cash, cards, and wallets      |
| categories       | System and custom categories        |
| tags             | User-defined transaction labels     |
| transactions     | Financial transaction records       |
| account_entries  | Account balance movements           |
| transaction_tags | Transaction-to-tag relationships    |
| budgets          | Overall and category budgets        |
| recurring_rules  | Recurring transaction definitions   |
| attachments      | Receipt and document metadata       |
| notifications    | User notifications                  |
| import_jobs      | Statement import sessions           |
| import_rows      | Parsed import records               |
| audit_logs       | Sensitive event history             |
| exchange_rates   | Optional currency conversion data   |

### Database design rules

1. Include `user_id` on every user-owned resource.
2. Use UUIDs for public-facing identifiers.
3. Add indexes for user ID, transaction date, account ID, category ID, and frequently filtered columns.
4. Use foreign-key constraints.
5. Apply database transactions when updating financial records.
6. Add uniqueness constraints to prevent duplicate recurring transaction generation.
7. Consider PostgreSQL Row-Level Security as an additional isolation mechanism.
8. Store timestamps in UTC and convert them using the user's timezone for display and period calculations.

All database access must enforce ownership. A valid record ID alone must never grant access to another user's data.

---

## 5. Frontend Page Structure

Suggested route architecture:

```
/
├── auth/
│   ├── login
│   ├── register
│   ├── verify-email
│   ├── forgot-password
│   └── reset-password
│
└── app/
    ├── dashboard
    ├── transactions
    ├── transactions/:id
    ├── accounts
    ├── categories
    ├── budgets
    ├── recurring
    ├── analytics
    ├── notifications
    └── settings/
        ├── profile
        ├── preferences
        ├── security
        ├── sessions
        ├── import-export
        └── account
```

### Main navigation

Use a sidebar on desktop and a compact navigation layout on mobile.

- Dashboard
- Transactions
- Accounts
- Budgets
- Analytics
- Recurring Payments
- Settings

Make the Add Transaction action prominent and accessible from the main application pages.

---

## 6. Development Phases and Priorities

Build the system in the following order.

### Phase 1 — Foundation and Authentication

Implement:

- Project setup.
- Frontend/backend communication.
- PostgreSQL configuration.
- Database migrations.
- Registration and login.
- Session management.
- Email verification.
- User preferences.
- Tenant isolation.

**Milestone:** A secure multi-user application with protected routes.

### Phase 2 — Financial Core

Implement:

- Account management.
- Default categories.
- Custom categories.
- Income transactions.
- Expense transactions.
- Transfers.
- Transaction editing and deletion.
- Account balance calculations.
- Transaction filters.

**Milestone:** Users can manage their financial activity reliably.

### Phase 3 — Dashboard and Budgets

Implement:

- Dashboard summary.
- Recent transactions.
- Spending charts.
- Monthly budgets.
- Category budgets.
- Budget progress.
- Threshold alerts.

**Milestone:** Users can monitor their finances and control spending.

### Phase 4 — Analytics

Implement:

- KPI cards.
- Spending trends.
- Category breakdowns.
- Merchant analysis.
- Account analysis.
- Budget versus actual.
- Global filters.
- Drill-down navigation.

**Milestone:** A comprehensive analytics experience.

### Phase 5 — Advanced Functionality

Implement:

- Recurring transactions.
- Upcoming payment reminders.
- Receipt attachments.
- CSV import.
- CSV/Excel/PDF export.
- In-app notifications.

**Milestone:** A feature-rich personal finance application.

### Phase 6 — Security, Testing and Deployment

Implement:

- Security testing.
- Audit logs.
- API rate limiting.
- Automated database backups.
- Error monitoring.
- Performance optimization.
- Mobile responsiveness.
- Production deployment.

**Milestone:** A production-ready application.

---

## 7. Testing Strategy

Financial applications require more than ordinary UI testing.

### Backend tests

Use Pytest to test:

- Transaction calculations.
- Account balances.
- Transfers.
- Currency precision.
- Date and timezone boundaries.
- Budget calculations.
- Recurring transaction idempotency.
- Authentication and token rotation.
- Data isolation.
- Duplicate import detection.

### Frontend tests

Use Playwright for end-to-end flows:

1. Register a new user.
2. Verify email and log in.
3. Create a bank account.
4. Add an expense.
5. Add income.
6. Transfer money between accounts.
7. Verify account balances.
8. Create a budget.
9. Verify analytics.
10. Export transactions.
11. Log out and revoke a session.

### Essential security tests

- User A cannot access User B's transactions.
- User A cannot download User B's receipts.
- Expired refresh tokens cannot create new sessions.
- Replayed refresh tokens are rejected.
- Unauthorized requests cannot modify account records.
- Invalid uploads are rejected.
- Sensitive credentials never appear in logs.

---

## 8. MVP Versus Full Product

Avoid implementing the full specification immediately.

### MVP — First usable release

Build:

- Registration and login.
- User profile and preferences.
- Accounts.
- Categories.
- Income and expense transactions.
- Transfers.
- Transaction history and filters.
- Dashboard.
- Basic monthly analytics.
- CSV export.

This is enough to start using the application for real expense tracking.

### Version 2 — Financial management

Add:

- Budgets.
- Category-based analytics.
- Recurring transactions.
- Notifications.
- Advanced transaction filters.
- Merchant analysis.

### Version 3 — Advanced platform

Add:

- Receipt attachments.
- Statement imports.
- Excel/PDF exports.
- Advanced analytics.
- Session management.
- Audit history.
- Multi-currency support.
- Full data export and account deletion workflows.

---

## 9. Recommended Initial Development Sequence

For the actual coding process, follow this sequence:

1. Set up the Angular and FastAPI repositories.
2. Configure PostgreSQL, SQLAlchemy, and Alembic.
3. Design the initial database schema.
4. Implement authentication and tenant isolation.
5. Implement account CRUD.
6. Implement categories and tags.
7. Build the transaction and account-entry engine.
8. Test expense, income, and transfer calculations thoroughly.
9. Create the transaction management UI.
10. Build the dashboard.
11. Implement budgets and analytics.
12. Add recurring payments and notifications.
13. Add attachment and import/export functionality.
14. Complete security testing and deployment.

## 10. Definition of Done

The first production release should satisfy these conditions:

- Users can independently register and manage their accounts.
- No user can access another user's financial records.
- Expenses, income, and transfers produce correct account movements.
- Transaction edits and deletions correctly update derived balances.
- Financial calculations use precise numeric representations.
- Timezone-aware analytics return correct period totals.
- Transfers are excluded from income and expense calculations.
- Users can filter and export their financial records.
- The interface works on desktop and mobile.
- Critical financial and authentication workflows have automated tests.
- Database backups and recovery procedures are in place.

**Final development principle:** Build the financial foundation first, the user experience second, and advanced intelligence and automation last. A smaller application with trustworthy financial calculations is more valuable than a large application with unreliable balances.

## **A few architectural decisions I would prioritize**

There are three areas where I would be particularly careful:

1. **Ledger correctness:** Don't calculate balances independently in multiple frontend components. The backend should be the source of truth, with account entries used to derive balances.
2. **Analytics correctness:** Define exactly what counts as income, expenses, transfers, refunds, and credit-card repayments. Otherwise, your charts will show misleading numbers.
3. **Tenant isolation:** Implement user-level authorization at the database-access layer from the beginning, rather than adding it after all the features are built.

**My recommendation:** Start with Phase 1 and Phase 2. Do not begin building the analytics page until transaction and transfer calculations are thoroughly tested.