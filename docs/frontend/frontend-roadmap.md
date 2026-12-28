# Frontend Implementation Roadmap — Parlour (LSAMS)

> **Deliverable scope:** Roadmap and task breakdown only. **No frontend code implemented, no packages installed, no migrations created.**
> **Base repo:** `/Users/Apple/Desktop/uni/si/project` (matches GitHub `main`, PR #36)
> **Design source:** All 16 PNGs in `/Users/Apple/Desktop/Parlour - Emblem/`
> **Team:** Team Lead (Dev 1), Younes (Dev 2), Serine (Dev 3), Firas / amine (Dev 4)

---

## 1. Phase Overview & Milestones

| Phase | Goal | Key Milestone |
|---|---|---|
| **Phase 0 — Audit & Preparation** | Verify repo, inspect all 16 designs, confirm contracts & backend gaps, approve stack. | **M0:** Docs approved (`docs/frontend/*` merged) |
| **Phase 1 — Foundation (Team Lead)** | Design tokens, base/public/auth/portal shells, shared partials, print CSS, minimal JS, reference vertical slice (Sign In + Dashboard shells). | **M1:** Shared foundation merged to `main` (unblocks team) |
| **Phase 2 — Parallel Flagship Implementation** | Build the remaining flagship screens from the 16 designs in parallel by domain owner. | **M2:** All 16 designed screens styled & wired |
| **Phase 3 — Secondary Templates Rollout & Integration** | Apply Parlour design system across the remaining ~53 existing functional templates and resolve `BE-FE-*` gaps. | **M3:** Feature-complete consistent UI across all 7 apps |
| **Phase 4 — End-to-End Workflow Integration** | Walk cross-role journeys (application → offer → agreement → check-in → invoice/payment → maintenance/complaint). | **M4:** Cross-module journeys pass on live PostgreSQL |
| **Phase 5 — Testing & UI/UX Verification** | Permission checks, responsive/mobile checks, accessibility audit, pixel-by-design comparison across all 16 mockups. | **M5:** Acceptance checklist signed off |
| **Phase 6 — Final Integration & Delivery** | Bug triage, CI green, docs/README update, clean demo verification. | **M6:** Final delivery ready |

---

## 2. Effort Summary & Scenario-Based Schedule

**Assumptions:**
- 4 developers with Django template experience, CSS familiarity, and existing context on their own backend domains.
- Estimates represent **focused implementation + self-test + PR effort** (not calendar waiting time for reviews).
- 1 developer-day = 6 focused hours.

| Developer | Flagship / Foundation Tasks | Secondary Rollout & QA | Total Effort |
|---|---|---|---|
| **Team Lead (Dev 1)** | 44 h (7.3 d) | 18 h (3.0 d) | **62 h (10.3 d)** |
| **Younes (Dev 2)** | 14 h (2.3 d) | 20 h (3.3 d) | **34 h (5.7 d)** |
| **Serine (Dev 3)** | 22 h (3.7 d) | 22 h (3.7 d) | **44 h (7.3 d)** |
| **Firas / amine (Dev 4)** | 22 h (3.7 d) | 24 h (4.0 d) | **46 h (7.7 d)** |
| **Total Team Effort** | **102 h (17.0 d)** | **84 h (14.0 d)** | **186 h (31.0 d)** |

### Scenario-Based Calendar Duration (from Phase 1 start)
- **Full-time pace (~6 h/day/dev):** ~2.5 weeks calendar duration (Team Lead critical path ≈ 10.3 d + review/integration buffer).
- **University part-time pace (~3 h/day/dev):** ~4.5–5.5 weeks calendar duration.
- **Weekend/sprint pace (~12 h/week/dev):** ~5–6 weeks calendar duration.

### Critical Path
`FE-00` → `FE-01` → `FE-02` → `FE-03` → `FE-04` (M1 Foundation Merge) → parallel flagship tracks (`FE-12..14` Serine / `FE-15..17` Firas / `FE-10` Younes / `FE-06..09` Lead) → `FE-24` (E2E Workflow QA) → `FE-25` (16-Screen Visual Audit) → `FE-27` (Final Delivery).

---

## 3. Git & Integration Workflow

1. **Foundation branch (Team Lead):** `feature/frontend-foundation` branched from `main`. All `FE-01..FE-05` land here (or in 2 small stacked PRs) and merge into `main` at **M1**.
2. **Parallel feature branches:** After M1, each developer branches from `main` using the existing convention in `docs/conventions.md`:
   - `feature/frontend-properties-unit-form`
   - `feature/frontend-students-applications`
   - `feature/frontend-finance-invoices`
   - `feature/frontend-operations-maintenance`
   - etc.
3. **Shared-file protection rule:** Only Team Lead edits `static/css/tokens.css`, `base.css`, `layout.css`, `components.css`, and `templates/includes/*` during Phase 2. If another developer needs a new token or shared component variant, open a small coordinated PR or request it in the Lead's review queue.
4. **PR hygiene:** Keep each PR scoped to 1–2 closely related screens/workflows. Include before/after screenshots (desktop + mobile) in every frontend PR description.
5. **CI gate:** Every PR must pass `.github/workflows/ci.yml` (`manage.py check`, `makemigrations --check`, `migrate`, `test apps`) plus 1 peer approval (Team Lead reviews cross-app/shared UI).

---

## 4. Backend Dependency Tasks (`BE-FE-*`)

These small backend prerequisites unlock design fidelity without putting business logic in templates or JavaScript:

- **BE-FE-01** *(Team Lead, 2 h, P1)* — Add lightweight `unread_messages_count` context processor in `apps/operations/context_processors.py` and register it in `config/settings.py` so the gold unread badge displays on every portal page.
- **BE-FE-02** *(Team Lead, 3 h, P1)* — Enhance `apps/operations/views.py:message_detail` (and optionally `message_list`) to include the user's inbox list queryset so both URLs render the split-pane inbox cleanly.
- **BE-FE-03** *(Younes, 3 h, P1)* — Clarify `AccommodationForm` location selection: either expose cascading `Residence`/`Building` selectors matching `Parlour — Add Accommodation Unit.png` or label `floor`/`flat` options with full hierarchy (`Residence › Building › Floor`).
- **BE-FE-04** *(Team Lead, 2 h, P2)* — Verify `reception` role permissions in `apps/accounts/management/commands/seed_roles.py` and `apps/accounts/dashboard.py` (since `Manager Accounts Admin.png` shows `Rita Reception`).
- **BE-FE-05** *(Firas / amine, 3 h, P2)* — Verify whether `MaintenanceRequest` supports `target_by` SLA deadline and `internal_triage_note` shown in `Parlour — Maintenance Request Detail.png`. Either compute SLA target in service/context and decide on note field (with coordinated migration), or explicitly simplify the triage card to existing `MaintenanceTriageForm` fields.

---

## 5. Complete Task Specifications

### Phase 0 — Audit & Preparation

#### FE-00 — Finalize Frontend Roadmap & Asset Extraction
- **Task ID:** `FE-00`
- **Title:** Review & approve frontend roadmap and extract static brand assets
- **Phase:** Phase 0 — Audit & Preparation
- **Owner:** Team Lead
- **Priority:** P0
- **Estimated effort:** 2 h (0.3 d)
- **Description:** Merge `docs/frontend/*` docs into `main` after team review. Confirm naming (`Firas / amine`), confirm `BE-FE-*` decisions, and export/copy the Parlour emblem crest and approved background texture into `static/img/`.
- **Design references:** All 16 PNGs in `/Users/Apple/Desktop/Parlour - Emblem/`
- **Affected files/apps:** `docs/frontend/*.md`, `static/img/` *(proposed assets)*
- **Dependencies:** None
- **Backend contract:** None
- **Acceptance criteria:** Team acknowledges ownership table, stack decision, and branch rules; emblem asset stored locally under `static/img/`.
- **Tests:** Visual inspection of exported emblem on dark background.
- **Deliverable:** Approved docs PR + static brand image files.
- **Definition of done:** PR merged into `main`; zero objections on shared CSS/template ownership.

---

### Phase 1 — Team Lead's Frontend Foundation (Blocks Entire Team)

#### FE-01 — Design Tokens, Base Styles, Print CSS & Core JS
- **Task ID:** `FE-01`
- **Title:** Create CSS token system, base typography, print stylesheet, and utility JS
- **Phase:** Phase 1 — Foundation
- **Owner:** Team Lead
- **Priority:** P0
- **Estimated effort:** 6 h (1.0 d)
- **Description:** Author `tokens.css`, `base.css`, `print.css`, and `static/js/app.js` (drawer toggle, FAQ accordion, alert dismiss, print button trigger). Configure display serif (`Cormorant Garamond` / `Playfair Display`) and body sans (`Inter`) with clean fallbacks.
- **Design references:** All 16 PNGs (visual palette, typography, spacing, dividers)
- **Affected files/apps:** Proposed: `static/css/tokens.css`, `static/css/base.css`, `static/css/print.css`, `static/js/app.js`, `static/fonts/` *(optional)*
- **Dependencies:** `FE-00`
- **Backend contract:** `STATIC_URL = "static/"`, `STATICFILES_DIRS = [BASE_DIR / "static"]` in `config/settings.py`.
- **Acceptance criteria:** All Parlour tokens defined; focus-visible gold outlines; print media rule switches to light background; zero JS console errors.
- **Tests:** Manual check in Chrome/Safari/Firefox + responsive viewport check.
- **Deliverable:** Committed CSS/JS foundation files.
- **Definition of done:** Merged into foundation branch; contrast checked (WCAG AA for body/muted text).

#### FE-02 — Layout Shells (Root, Public, Auth Split, Student & Staff Portals)
- **Task ID:** `FE-02`
- **Title:** Build root, public, auth split, and scrollable portal sidebar shells
- **Phase:** Phase 1 — Foundation
- **Owner:** Team Lead
- **Priority:** P0
- **Estimated effort:** 8 h (1.3 d)
- **Description:** Create `static/css/layout.css`, update `templates/base.html`, and add `templates/layouts/public.html`, `auth.html`, `portal.html`, plus `templates/includes/sidebar_student.html` (adding the missing **Complaints** link) and `sidebar_staff.html` (grouped role-gated sections with `overflow-y: auto` so the footer **never overlaps** `Administration` links).
- **Design references:** `landing page.png`, `Parlour — Sign In.png`, `Parlour — Student Home Dashboard.png`, `Parlour — Staff Operations Dashboard.png`
- **Affected files/apps:** `templates/base.html`, proposed `templates/layouts/*.html`, `templates/includes/sidebar_*.html`, `static/css/layout.css`
- **Dependencies:** `FE-01`
- **Backend contract:** Role checks verified in existing `templates/base.html` and `apps/accounts/dashboard.py`; URL names from `config/urls.py`.
- **Acceptance criteria:** No sidebar overlap at 720px viewport height; mobile drawer toggles cleanly; student sidebar includes `Complaints` (`operations:my_complaints`).
- **Tests:** Existing Django template/view tests pass (`python manage.py test apps`); manual test across all 6+ roles.
- **Deliverable:** Complete shell templates + responsive CSS layout.
- **Definition of done:** All existing 69 templates still render without `TemplateSyntaxError` or `NoReverseMatch`.

#### FE-03 — Reusable Component Library & Template Partials
- **Task ID:** `FE-03`
- **Title:** Build reusable Parlour UI components and Django include partials
- **Phase:** Phase 1 — Foundation
- **Owner:** Team Lead
- **Priority:** P0
- **Estimated effort:** 8 h (1.3 d)
- **Description:** Implement `static/css/components.css` (buttons, cards, gold-accent cards, tables, pills, filter bars, form controls, error states, alerts, pagination, empty states, confirmation modal) and corresponding `templates/includes/*.html` partials (`page_header`, `kpi_tile`, `status_badge`, `form_field`, `messages`, `filter_bar`, `pagination`, `empty_state`, `confirm_modal`).
- **Design references:** All 16 PNGs
- **Affected files/apps:** Proposed `static/css/components.css`, `templates/includes/*.html`, `static/js/confirm.js`
- **Dependencies:** `FE-02`
- **Backend contract:** Django `messages` framework, Django `Form` bound field attributes (`field.errors`, `field.label_tag`, `field.help_text`).
- **Acceptance criteria:** Status badge supports gold/slate/danger/success tones; inline field error displays crimson border + text matching `Add Accommodation Unit.png`; modal falls back gracefully to normal POST form.
- **Tests:** Render smoke test on a form with validation errors and a list with empty state.
- **Deliverable:** Component CSS + documented template partials.
- **Definition of done:** Team can build any screen using only `components.css` + partials with zero custom hacks.

#### FE-04 — Foundation Reference Vertical Slice (`Sign In`)
- **Task ID:** `FE-04`
- **Title:** Implement `Parlour — Sign In.png` as the foundation validation slice
- **Phase:** Phase 1 — Foundation
- **Owner:** Team Lead
- **Priority:** P0
- **Estimated effort:** 4 h (0.7 d)
- **Description:** Style `templates/accounts/login.html` using `auth.html`, `form_field.html`, and Parlour emblem panel. Validate end-to-end login, invalid credential errors, CSRF, and `next` redirect.
- **Design references:** `Parlour — Sign In.png`
- **Affected files/apps:** `templates/accounts/login.html`
- **Dependencies:** `FE-03`
- **Backend contract:** `EmailLoginView` (`POST /login/`), `EmailAuthenticationForm` (`username`, `password`).
- **Acceptance criteria:** Matches `Parlour — Sign In.png` desktop split layout and mobile stacked layout; invalid login shows clean inline alert.
- **Tests:** Existing `apps/accounts/tests.py` auth tests pass + manual visual check.
- **Deliverable:** Live styled `/login/` screen validating the foundation.
- **Definition of done:** **M1 Gate passed** — Foundation PR merged to `main`, unblocking Younes, Serine, and Firas (amine).

---

### Phase 2 — Parallel Flagship Implementation (All 16 Designs)

#### FE-05 — Public Landing Page (`landing page.png`)
- **Task ID:** `FE-05`
- **Title:** Extract and style the Parlour public landing page
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Team Lead
- **Priority:** P1
- **Estimated effort:** 6 h (1.0 d)
- **Description:** Split unauthenticated `/` view into `templates/accounts/landing.html` extending `public.html`. Build hero with arched crest, Who We Are section with KPI strip, 4 arched feature cards, 4-step How It Works row, and interactive Q&A accordion.
- **Design references:** `landing page.png`
- **Affected files/apps:** `apps/accounts/views.py` (template selection only), proposed `templates/accounts/landing.html`, `static/css/pages/landing.css`
- **Dependencies:** `FE-04`
- **Backend contract:** `home` view (`GET /`) unauthenticated path.
- **Acceptance criteria:** All 5 sections match mockup hierarchy; accordion expands/collapses with keyboard & mouse; smooth scroll anchor links work; `Log in` and `Sign up` route properly.
- **Tests:** Anonymous `GET /` returns 200 with landing template; mobile viewport check.
- **Deliverable:** Styled public landing page PR.
- **Definition of done:** Merged to `main` with desktop + mobile screenshots.

#### FE-06 — Student & Staff Home Dashboards
- **Task ID:** `FE-06`
- **Title:** Style Student Home Dashboard and Staff Operations Overview
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Team Lead
- **Priority:** P0
- **Estimated effort:** 8 h (1.3 d)
- **Description:** Rebuild `templates/accounts/home.html` (or split `home_student.html` / `home_staff.html`) with gold-bordered summary cards, pure SVG semicircular occupancy gauge (`94.2%`), role-scoped KPI rows, Quick Access favourites POST controls, and Recent Messages feed.
- **Design references:** `Parlour — Student Home Dashboard.png`, `Parlour — Staff Operations Dashboard.png`
- **Affected files/apps:** `templates/accounts/home.html`, proposed `static/css/pages/dashboard.css`
- **Dependencies:** `FE-04`, `BE-FE-01`
- **Backend contract:** `student_kpis`, `officer_kpis`, `residence_kpis`, `finance_kpis`, `favourites`, `available_to_add`, `recent_messages`, `unread_messages_count` (`apps/accounts/dashboard.py`).
- **Acceptance criteria:** Gauge renders accurately for 0%, partial, 100%, and `n/a`; favourite pin/move/remove POSTs work with CSRF; each role only sees its permitted cards; zero sidebar overlap.
- **Tests:** `apps/accounts/tests.py` dashboard tests pass across all roles.
- **Deliverable:** Styled dashboards PR.
- **Definition of done:** Merged with screenshots for student + manager roles.

#### FE-07 — Split-Pane Messages Inbox
- **Task ID:** `FE-07`
- **Title:** Implement master-detail Messages Inbox view
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Team Lead
- **Priority:** P1
- **Estimated effort:** 5 h (0.8 d)
- **Description:** Restyle `templates/operations/message_list.html` and `message_detail.html` into a unified split-pane inbox with unread gold dot, `Mark read` POST button, reading pane metadata (`From`, `Sent`, `Read`), and responsive mobile list→detail navigation.
- **Design references:** `Parlour — Messages Inbox.png`
- **Affected files/apps:** `templates/operations/message_list.html`, `templates/operations/message_detail.html`, proposed `static/css/pages/messages.css`
- **Dependencies:** `FE-04`, `BE-FE-02`
- **Backend contract:** `operations:message_list`, `operations:message_detail`, `operations:message_mark_read`.
- **Acceptance criteria:** Works for both student and staff shells; unread count badge updates after marking read; empty inbox state renders cleanly.
- **Tests:** Manual + `apps/operations/tests.py` message tests.
- **Deliverable:** Split-pane messages PR.
- **Definition of done:** Merged with desktop split-pane + mobile screenshots.

#### FE-08 — Manager Accounts Admin (`accounts:account_list`)
- **Task ID:** `FE-08`
- **Title:** Style Manager Accounts list, filter bar, and related role entry points
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Team Lead
- **Priority:** P1
- **Estimated effort:** 4 h (0.7 d)
- **Description:** Style `templates/accounts/account_list.html` with search/role filter bar, count display, role pills, `Active`/`Inactive` status badges, `Manage roles` link, and gold `Create account` CTA.
- **Design references:** `Parlour — Manager Accounts Admin.png`
- **Affected files/apps:** `templates/accounts/account_list.html`
- **Dependencies:** `FE-04`
- **Backend contract:** `accounts:account_list`, `accounts:account_create`, `accounts:role_list`, GET params `q`, `role`.
- **Acceptance criteria:** Filters preserve state across reload; non-managers remain blocked by view permissions.
- **Tests:** `apps/accounts/tests.py` account list & filter tests.
- **Deliverable:** Styled accounts admin PR.
- **Definition of done:** Merged with screenshot verification.

#### FE-09 — Tenancy Agreement Detail (`agreements:detail`)
- **Task ID:** `FE-09`
- **Title:** Style Tenancy Agreement Detail with lifecycle timeline and actions
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Team Lead
- **Priority:** P1
- **Estimated effort:** 6 h (1.0 d)
- **Description:** Style `templates/agreements/agreement_detail.html` with Terms Snapshot, Occupants list, Right to Rent checks, Inspections rows, and right gold-bordered vertical `Agreement Lifecycle` timeline (`Draft` → `Sent` → `Accepted` → `Active` → `Completed`).
- **Design references:** `Parlour — Tenancy Agreement Detail.png`
- **Affected files/apps:** `templates/agreements/agreement_detail.html`
- **Dependencies:** `FE-04`
- **Backend contract:** `agreements:detail`, `send`, `accept`, `cancel`, `right_to_rent_create`, `inspection_create`.
- **Acceptance criteria:** Conditional action buttons respect both user role and agreement status; cancel action uses confirmation modal; timeline highlights current/completed steps accurately.
- **Tests:** `apps/agreements/tests.py` lifecycle tests.
- **Deliverable:** Styled agreement detail PR.
- **Definition of done:** Merged with screenshots of accepted/draft states.

#### FE-10 — Add Accommodation Unit (`properties:accommodation_create`)
- **Task ID:** `FE-10`
- **Title:** Style Add/Edit Accommodation Unit form with status guidance panel
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Younes
- **Priority:** P0
- **Estimated effort:** 6 h (1.0 d) *(+ 3 h if `BE-FE-03` cascading selector included)*
- **Description:** Style `templates/properties/accommodation_form.html` using 2-col layout (`Location & Classification`, `Capacity & Availability`, right `Unit Status Guidance` card) and crimson inline validation errors matching `Flat 4A` error example.
- **Design references:** `Parlour — Add Accommodation Unit.png`
- **Affected files/apps:** `templates/properties/accommodation_form.html`
- **Dependencies:** `FE-04`, `BE-FE-03` (for Residence/Building UX decision)
- **Backend contract:** `properties:accommodation_create`, `properties:accommodation_edit`, `AccommodationForm`.
- **Acceptance criteria:** Duplicate unit code displays crimson border + inline error message; guidance panel stacks cleanly on tablet/mobile; Cancel returns to `properties:accommodation_list`.
- **Tests:** `apps/properties/tests.py` create/edit & duplicate-code validation tests.
- **Deliverable:** Styled accommodation unit form PR.
- **Definition of done:** Merged with normal + validation-error screenshots.

#### FE-11 — Student Sign Up (`students:signup`)
- **Task ID:** `FE-11`
- **Title:** Style Student Sign Up screen with auth split layout
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Serine
- **Priority:** P0
- **Estimated effort:** 4 h (0.7 d)
- **Description:** Style `templates/students/signup.html` using `auth.html` split layout and `form_field.html` 2-col rows (`First name` / `Last name`, `Email`, `Phone (optional)`, `Password` / `Confirm password`).
- **Design references:** `Parlour — Student Sign Up.png`
- **Affected files/apps:** `templates/students/signup.html`
- **Dependencies:** `FE-04`
- **Backend contract:** `students:signup`, `StudentSignUpForm`.
- **Acceptance criteria:** Matches mockup visual layout; field validation errors display inline; link to Login works.
- **Tests:** `apps/students/tests.py` signup tests.
- **Deliverable:** Styled student sign-up PR.
- **Definition of done:** Merged with desktop + mobile screenshots.

#### FE-12 — Student Application Detail (`students:application_detail`)
- **Task ID:** `FE-12`
- **Title:** Style Student Application Detail with inline choices, guarantors & upload
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Serine
- **Priority:** P0
- **Estimated effort:** 7 h (1.2 d)
- **Description:** Style `templates/students/application_detail.html` with Summary grid, Accommodation Choices ranked rows + inline add form, Linked Guarantors + link form, Documents list + dashed upload zone, and right gold-bordered `Before You Submit` checklist + Submit/Withdraw buttons.
- **Design references:** `Parlour — Student Application Detail.png`
- **Affected files/apps:** `templates/students/application_detail.html`
- **Dependencies:** `FE-04`
- **Backend contract:** `students:application_detail`, `application_add_choice`, `application_remove_choice`, `application_attach_guarantor`, `application_upload_document`, `application_submit`, `application_withdraw`.
- **Acceptance criteria:** All 4 inline sub-forms submit cleanly with CSRF; read-only state hides mutation buttons when submitted/closed; document type options match `DocumentType` enum.
- **Tests:** `apps/students/tests.py` application detail & upload tests.
- **Deliverable:** Styled student application detail PR.
- **Definition of done:** Merged with screenshots of Draft + Submitted states.

#### FE-13 — Staff Applications Queue (`students:staff_application_list`)
- **Task ID:** `FE-13`
- **Title:** Style Staff Applications Queue with filter bar and print button
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Serine
- **Priority:** P0
- **Estimated effort:** 5 h (0.8 d)
- **Description:** Style `templates/students/staff_application_list.html` with search/status/period GET filter bar, `Application report` link, gold `Print list` button, and color-coded status pills across all 8 `ApplicationStatus` values.
- **Design references:** `Parlour — Staff Applications Queue.png`
- **Affected files/apps:** `templates/students/staff_application_list.html`
- **Dependencies:** `FE-04`
- **Backend contract:** `students:staff_application_list`, `students:application_report`.
- **Acceptance criteria:** Every status pill has distinct readable tone; `Print list` uses `print.css`; Clear resets filters.
- **Tests:** `apps/students/tests.py` staff queue filter & permission tests.
- **Deliverable:** Styled staff queue PR.
- **Definition of done:** Merged with screenshot verification.

#### FE-14 — Staff Application Review (`students:staff_application_detail`)
- **Task ID:** `FE-14`
- **Title:** Style Staff Application Review with completeness checklist & decision card
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Serine
- **Priority:** P0
- **Estimated effort:** 6 h (1.0 d)
- **Description:** Style `templates/students/staff_application_detail.html` with Student & Stay summary, Choices list, inline Guarantor Checks review rows, inline Documents review rows, and right gold-bordered `Completeness Checklist` + `Decision` form.
- **Design references:** `Parlour — Staff Application Review.png`
- **Affected files/apps:** `templates/students/staff_application_detail.html`
- **Dependencies:** `FE-04`, `FE-13`
- **Backend contract:** `students:staff_application_detail`, `staff_review_guarantor`, `staff_review_document`, `APPLICATION_TRANSITIONS`.
- **Acceptance criteria:** Invalid transition errors render cleanly; guarantor/doc updates reload with updated check pills; checklist items accurately reflect backend state.
- **Tests:** `apps/students/tests.py` review & transition tests.
- **Deliverable:** Styled staff review PR.
- **Definition of done:** Merged with screenshot verification.

#### FE-15 — Student My Invoices (`finance:my_invoices`)
- **Task ID:** `FE-15`
- **Title:** Style Student My Invoices summary strip and ledger table
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Firas (amine)
- **Priority:** P0
- **Estimated effort:** 4 h (0.7 d)
- **Description:** Style `templates/finance/my_invoices.html` with 3-col KPI strip (`Total outstanding`, `Next due`, `Paid to date`), `See my payments →` link, overdue pill indicators, balance coloring, and `Download PDF` links.
- **Design references:** `Parlour — Student My Invoices.png`
- **Affected files/apps:** `templates/finance/my_invoices.html`
- **Dependencies:** `FE-04`
- **Backend contract:** `finance:my_invoices`, `finance:my_payments`, `finance:invoice_pdf`.
- **Acceptance criteria:** Student only sees own invoices; overdue badge matches backend logic; PDF download works.
- **Tests:** `apps/finance/tests.py` student invoice isolation tests.
- **Deliverable:** Styled student invoices PR.
- **Definition of done:** Merged with desktop + mobile screenshots.

#### FE-16 — Finance Invoice Detail (`finance:invoice_detail`)
- **Task ID:** `FE-16`
- **Title:** Style Finance Invoice Detail with lines, allocations & record panel
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Firas (amine)
- **Priority:** P0
- **Estimated effort:** 6 h (1.0 d)
- **Description:** Style `templates/finance/invoice_detail.html` with 4-col KPI strip, `Invoice Lines` table with total footer, `Payments Allocated` table with receipt links, `Print invoice` & `Download PDF` buttons, and right gold-bordered `Invoice Record` card + `Cancel invoice` action.
- **Design references:** `Parlour — Finance Invoice Detail.png`
- **Affected files/apps:** `templates/finance/invoice_detail.html`
- **Dependencies:** `FE-04`
- **Backend contract:** `finance:invoice_detail`, `invoice_pdf`, `invoice_cancel`, `invoice_add_line`, `invoice_remove_line`.
- **Acceptance criteria:** Draft invoices show line editing controls; issued invoices show audit lock notice; print layout renders cleanly on light paper.
- **Tests:** `apps/finance/tests.py` invoice detail & cancel tests.
- **Deliverable:** Styled invoice detail PR.
- **Definition of done:** Merged with screenshots of Draft + Issued states.

#### FE-17 — Finance Report (`finance:report`)
- **Task ID:** `FE-17`
- **Title:** Style Finance Report with filters, progress bars, deposits & overdue card
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Firas (amine)
- **Priority:** P1
- **Estimated effort:** 6 h (1.0 d)
- **Description:** Style `templates/finance/report.html` with filter bar (`As of`, `Residence`, `From`, `To`), `Export CSV` CTA, 5-col KPI strip, CSS horizontal breakdown bars (`Billing`, `Payment Allocation`), `Deposits Ledger` strip, `Largest Student Balances` table, and crimson-bordered `Overdue Invoices` card.
- **Design references:** `Parlour — Finance Report.png`
- **Affected files/apps:** `templates/finance/report.html`, proposed `static/css/pages/reports.css`
- **Dependencies:** `FE-04`
- **Backend contract:** `finance:report`, `invoice_export_csv`, `payment_export_csv`.
- **Acceptance criteria:** Zero division / empty dataset renders 0% bars gracefully; filters & CSV export preserve query params.
- **Tests:** `apps/finance/tests.py` report filter & reconciliation tests.
- **Deliverable:** Styled finance report PR.
- **Definition of done:** Merged with screenshot verification.

#### FE-18 — Maintenance Request Detail (`operations:request_detail`)
- **Task ID:** `FE-18`
- **Title:** Style Maintenance Request Detail with work orders & triage panel
- **Phase:** Phase 2 — Parallel Flagship
- **Owner:** Firas (amine)
- **Priority:** P0
- **Estimated effort:** 6 h (1.0 d)
- **Description:** Style `templates/operations/request_detail.html` with multi-badge header (`Scheduled`, `High`, `Overdue`), `Print` button, `Incident Summary`, `Description`, `Work Orders` table + `Raise a work order` CTA, and right gold-bordered `Update Request` triage card.
- **Design references:** `Parlour — Maintenance Request Detail.png`
- **Affected files/apps:** `templates/operations/request_detail.html`
- **Dependencies:** `FE-04`, `BE-FE-05`
- **Backend contract:** `operations:request_detail`, `request_triage`, `work_order_create`, `work_order_edit`.
- **Acceptance criteria:** Overdue badge and triage form behave strictly per `BE-FE-05` decision; work order links route properly; print view renders cleanly.
- **Tests:** `apps/operations/tests.py` maintenance detail & triage tests.
- **Deliverable:** Styled maintenance detail PR.
- **Definition of done:** Merged with screenshot verification.

---

### Phase 3 — Secondary Templates Rollout (Consistent Design System Across All 69 Templates)

Apply existing Parlour layout shells, tables, filter bars, `form_field.html`, and status pills to the remaining ~53 functional templates (no new design mockups required — strictly reuse the Phase 1–2 patterns):

- **FE-19** *(Team Lead, 6 h, P1)* — Remaining `accounts/` (`account_detail`, `account_form`, `role_list`, `role_form`), `bookings/` (`my_bookings`, `booking_list`, `booking_detail`, `offer_form`), and `agreements/` (`agreement_list`, `agreement_create`, `booking_agreements`, `inspection_form`, `right_to_rent_form`).
- **FE-20** *(Younes, 14 h, P1)* — Remaining `properties/` (`residence_list`, `residence_form`, `accommodation_list`, `accommodation_detail`, `rate_list`, `rate_form`, `unavailability_form`, `property_report`). *High-impact student/staff browsing pages — reuse `filter_bar`, `kpi_tile`, and `reports.css`.*
- **FE-21** *(Serine, 14 h, P1)* — Remaining `students/` (`profile`, `profile_edit`, `guarantor_list`, `guarantor_form`, `guarantor_confirm_delete`, `student_list`, `application_list`, `application_form`, `my_application_status`, `application_report`).
- **FE-22** *(Firas / amine, 16 h, P1)* — Remaining `finance/` (`invoice_list`, `invoice_form`, `invoice_generate`, `payment_list`, `payment_detail`, `payment_form`, `payment_cancel`, `my_payments`, `deposit_list`, `deposit_detail`, `deposit_form`, `deposit_event_form`) and `operations/` (`request_list`, `request_form`, `my_requests`, `my_request_detail`, `work_order_form`, `complaint_list`, `complaint_detail`, `complaint_form`, `my_complaints`, `report`).

---

### Phase 4 — Cross-Role Workflow Integration

#### FE-23 — End-to-End Cross-Module Journey Walkthrough
- **Task ID:** `FE-23`
- **Title:** Execute full student-to-move-out lifecycle walkthrough on PostgreSQL
- **Phase:** Phase 4 — Workflow Integration
- **Owner:** Team Lead (coordinates Younes, Serine, Firas / amine)
- **Priority:** P0
- **Estimated effort:** 6 h (1.0 d)
- **Description:** Seed clean PostgreSQL DB with `seed_roles` and `seed_demo`, then walk every cross-module handoff in browser: Sign Up → Profile & Guarantor → Application & Docs → Staff Review & Accept → Booking Offer & Confirm → Agreement Send/Accept → Right to Rent & Check-in → Deposit & Invoice Generation → Payment Allocation & Receipt PDF → Maintenance Request & Unavailability Block → Work Order & Resolution → Complaint & Messages.
- **Design references:** All 16 PNGs
- **Affected files/apps:** Cross-app verification (bug fixes in targeted `fix/<app>-*` PRs)
- **Dependencies:** `FE-19`, `FE-20`, `FE-21`, `FE-22`
- **Backend contract:** All app URLs & services in `docs/conventions.md`
- **Acceptance criteria:** Zero broken links (`NoReverseMatch`, 404, 500), zero lost messages, zero unauthorized button leaks, accurate state updates reflected immediately.
- **Tests:** Automated `python manage.py test apps` + full manual walkthrough log.
- **Deliverable:** Completed workflow sign-off notes in `frontend-acceptance-checklist.md`.
- **Definition of done:** All blocker/high integration bugs resolved on `main`.

---

### Phase 5 — Testing & UI/UX Verification

#### FE-24 — 16-Screen Visual Fidelity & Responsive/Accessibility Audit
- **Task ID:** `FE-24`
- **Title:** Compare all 16 live screens against PNG mockups + mobile/a11y checks
- **Phase:** Phase 5 — Testing & UI/UX Verification
- **Owner:** Each owner checks their own screens; Team Lead performs final sign-off
- **Priority:** P0
- **Estimated effort:** 4 h Lead + 4 h Younes + 4 h Serine + 4 h Firas (2.7 d total parallel)
- **Description:** Capture screenshots of every implemented screen at 1440px (desktop), 1024px (laptop), and 390px (mobile). Verify against `/Users/Apple/Desktop/Parlour - Emblem/*.png`. Check keyboard navigation, focus rings, contrast, ARIA attributes, print previews, and empty/error states.
- **Design references:** All 16 PNGs
- **Affected files/apps:** `docs/frontend/frontend-acceptance-checklist.md`
- **Dependencies:** `FE-23`
- **Backend contract:** N/A (verification)
- **Acceptance criteria:** Every item in `frontend-acceptance-checklist.md` checked; zero overlapping nav/text; zero horizontal page overflow on mobile.
- **Tests:** Manual visual + keyboard + print checks.
- **Deliverable:** Checked-off acceptance matrix with any polish issues filed.
- **Definition of done:** All critical/major visual discrepancies fixed.

---

### Phase 6 — Final Integration & Delivery

#### FE-25 — Polish Fixes, CI Verification & Runbook Documentation
- **Task ID:** `FE-25`
- **Title:** Close polish bugs, verify clean CI & update README frontend section
- **Phase:** Phase 6 — Final Integration & Delivery
- **Owner:** Team Lead (final sign-off with team)
- **Priority:** P0
- **Estimated effort:** 4 h (0.7 d)
- **Description:** Merge final polish PRs, confirm `manage.py check`, `makemigrations --check`, `migrate`, and `test apps` pass in CI on Python 3.12 / PostgreSQL 16, verify clean checkout setup matches `README.md`, and archive final acceptance checklist.
- **Design references:** All 16 PNGs
- **Affected files/apps:** `README.md`, `docs/frontend/frontend-task-board.md`, `docs/frontend/frontend-acceptance-checklist.md`
- **Dependencies:** `FE-24`
- **Backend contract:** Existing CI workflow `.github/workflows/ci.yml`
- **Acceptance criteria:** CI green on `main`, zero untracked scratch files, all tasks marked Done.
- **Tests:** Full CI suite.
- **Deliverable:** Final delivery tag/release summary.
- **Definition of done:** Complete, verified frontend ready for demonstration.
