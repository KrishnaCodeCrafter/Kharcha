# Task 9 — Categories and Tags

**Phase:** 2 — Financial Core
**Plan reference:** Module 4, Section 9 step 6
**Depends on:** Tasks 6, 7
**Estimated effort:** 1.5–2 days

---

## 1. Goal

Provide default and custom categories (with sub-categories, icons, colors, archiving) and flexible tags so transactions can be organized to match each user's habits.

## 2. Scope

**In scope**
- `categories`, `tags` tables (and `transaction_tags` join table schema, used in Task 10).
- Default category seeding during onboarding.
- Category and tag CRUD with archiving.
- Frontend management pages and reusable selectors.

**Out of scope**
- Assigning categories to transactions (Task 10/12).

## 3. Detailed Steps

### 3.1 Data model: `categories`
| Column | Notes |
|---|---|
| id (UUID), user_id | |
| name | unique per user + parent + kind (case-insensitive) |
| kind | `expense` or `income` |
| parent_id | nullable; self-FK for sub-categories |
| icon, color | validated identifiers/hex values |
| is_system_default | marks seeded categories |
| archived_at | nullable |
| sort_order | |
- Rule: sub-category must have the same `kind` and the same `user_id` as its parent; **limit depth to 2 levels** (category → sub-category).
- Prevent cycles and cross-user parents with a service check and (optionally) a DB trigger/constraint.

### 3.2 Default categories (seeded per user at onboarding)
**Expense:** Food and Dining, Transportation, Shopping, Housing, Bills and Utilities, Healthcare, Entertainment, Education, Travel, Personal Care, Miscellaneous.
**Income:** Salary, Freelancing, Business, Investments, Interest, Gifts, Other Income.
- Seed by copying into the user's rows during registration (or first login) inside the same DB transaction — decision documented in Task 3 (per-user copy lets users rename/archive freely).
- Seeding must be **idempotent** (running twice does not duplicate).
- Provide default icons and colors; optionally a few default sub-categories (e.g., Food → Groceries, Restaurants).

### 3.3 Tags (`tags`, `transaction_tags`)
- `tags`: id, user_id, name (unique per user, case-insensitive), color (optional).
- `transaction_tags`: `transaction_id`, `tag_id`, composite PK; both must belong to the same user (enforce in service; verify in tests). Create this table in this task's migration or Task 10 — keep one migration owner and note it.
- Examples to offer as suggestions: Vacation, Reimbursable, Work, Tax deductible, Emergency.

### 3.4 API endpoints
**Categories**
- `GET /categories?kind=&include_archived=` (returns tree).
- `POST /categories`, `PATCH /categories/{id}` (rename, icon, color, move parent), `POST /categories/{id}/archive`, `POST /categories/{id}/restore`.
- Archiving a parent archives (or blocks) children — decide and document. Archived categories remain visible on historical transactions but cannot be chosen for new ones.
- Deleting a category with transactions is **not allowed**; archive instead (hard delete only if unused).
- Optional: `POST /categories/{id}/merge` to reassign transactions to another category.

**Tags**
- `GET /tags`, `POST /tags`, `PATCH /tags/{id}`, `DELETE /tags/{id}` (removes associations only).
- `GET /tags/suggest?q=` for autocomplete.

### 3.5 Frontend (`features/categories`)
- Categories page with Expense/Income tabs, tree list, color/icon picker, add/edit dialogs, archive/restore.
- Tags management section (chip list with rename/delete).
- Reusable components for later tasks: `CategorySelect` (grouped by parent, searchable, hides archived), `TagInput` (multi-select with create-on-type), `CategoryChip` (icon + color).

## 4. Acceptance Criteria
- [ ] A new user automatically receives all default expense and income categories, exactly once.
- [ ] Users can create, rename, recolor, nest, archive, and restore categories.
- [ ] Sub-category depth and kind consistency are enforced.
- [ ] Archived categories are hidden from selectors but still render on historical data.
- [ ] Tag names are unique per user, case-insensitive.
- [ ] Cross-user access to categories/tags returns 404; a category from another user cannot be used as a parent.

## 5. Tests
- Pytest: seeding idempotency, uniqueness, hierarchy rules, archive behavior, tag uniqueness, isolation harness registration.
- Playwright: create custom category + sub-category; add a tag; archive and verify it disappears from the selector.

## 6. Deliverables
- Categories and tags modules (backend + frontend), seeding service, reusable selector components, tests.

## 7. Notes and Pitfalls
- Decide early how reports treat renamed/archived categories — the category ID, not the name, must be the stable reference.
- Avoid category deletion cascades that could silently orphan historical transactions.
