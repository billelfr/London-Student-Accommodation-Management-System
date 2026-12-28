# Frontend Acceptance Checklist — Parlour (LSAMS)

> Use this checklist during **Phase 4 (`FE-23`)**, **Phase 5 (`FE-24`)**, and **Phase 6 (`FE-25`)**. Mark `[x]` only when verified against the running app and real PostgreSQL database.

---

## 1. Screen-by-Screen UI/UX Verification (All 16 Designs)

For every screen below verify: visual match to PNG, dark navy + gold token fidelity, serif heading font, mobile (390px) & tablet (768px) layout, no horizontal page overflow, keyboard focus rings, CSRF on POST forms, empty/error states.

- [ ] **01 `landing page.png`** (`/` unauth) — Pill top bar, hero + arched crest, Who We Are stats, 4 arched feature cards, 4-step How It Works, FAQ accordion expands/collapses, footer links.
- [ ] **02 `Parlour — Sign In.png`** (`/login/`) — 50/50 split layout, back link, email/password fields, invalid login error, gold Login CTA, signup link.
- [ ] **03 `Parlour — Student Sign Up.png`** (`/students/signup/`) — 50/50 split layout, 2-col name & password rows, optional phone, inline validation errors.
- [ ] **04 `Parlour — Student Home Dashboard.png`** (`/` student) — Sidebar includes **Complaints** + unread badge, arched room summary card, balance & upcoming invoices card, favourites add/move/remove, recent messages.
- [ ] **05 `Parlour — Staff Operations Dashboard.png`** (`/` staff) — Scrollable sidebar (**zero footer overlap**), SVG occupancy gauge (`n/a` when no lettable rooms), role-scoped KPI cards, overdue highlight, favourites & messages.
- [ ] **06 `Parlour — Messages Inbox.png`** (`/operations/messages/`) — Split-pane master-detail inbox on desktop, list→detail on mobile, unread gold dot, Mark read updates sidebar badge.
- [ ] **07 `Parlour — Manager Accounts Admin.png`** (`/users/` or `/accounts/`) — Search & role filter bar, account count, role & Active/Inactive pills, Manage roles & Create account CTAs.
- [ ] **08 `Parlour — Add Accommodation Unit.png`** (`/properties/accommodations/add/`) — Location & Classification + Capacity & Availability groups, inline validation error styling, right status guidance card.
- [ ] **09 `Parlour — Student Application Detail.png`** (`/students/applications/<pk>/`) — Summary, inline Add/Remove Choice, Link Guarantor, dashed Document Upload, right Before You Submit checklist, Submit & Withdraw buttons.
- [ ] **10 `Parlour — Staff Applications Queue.png`** (`/students/staff/applications/`) — Search/status/period filters, Clear, Application report link, Print list works cleanly on light paper, distinct status pills.
- [ ] **11 `Parlour — Staff Application Review.png`** (`/students/staff/applications/<pk>/`) — Student & Stay summary, inline Guarantor & Document review forms, Completeness Checklist (`Met`/`Not met`), Decision form respecting valid transitions.
- [ ] **12 `Parlour — Tenancy Agreement Detail.png`** (`/agreements/<pk>/`) — Terms Snapshot, Occupants, Right to Rent checks, Inspections, vertical Lifecycle Timeline, role/status-gated action buttons.
- [ ] **13 `Parlour — Student My Invoices.png`** (`/finance/my/invoices/`) — 3-col summary strip, overdue badge, color-coded balances, PDF download works, `See my payments →` link.
- [ ] **14 `Parlour — Finance Invoice Detail.png`** (`/finance/invoices/<pk>/`) — 4-col KPI strip, Invoice Lines + total footer, Payments Allocated, audit lock notice on issued invoices, Print & PDF download, Cancel confirmation.
- [ ] **15 `Parlour — Finance Report.png`** (`/finance/reports/`) — Date/residence filter bar, Export CSV, 5-col KPI strip, horizontal breakdown bars, Deposits Ledger, Largest Student Balances, crimson Overdue Invoices card.
- [ ] **16 `Parlour — Maintenance Request Detail.png`** (`/operations/maintenance/<pk>/`) — Multi-badge header, Print, Incident Summary, Description, Work Orders table + Raise work order CTA, Update Request triage form.

---

## 2. Cross-Role End-to-End Workflow Matrix (`FE-23`)

- [ ] **Student onboarding:** Sign up → Log in → Edit profile → Add guarantor → Create application → Add choice → Link guarantor → Upload document → Submit application.
- [ ] **Admissions review:** Staff (`accommodation_officer`) opens queue → Reviews guarantor & doc → Transitions `submitted → under_review → accepted`. Verify student sees updated status & message.
- [ ] **Booking & agreement:** Officer creates offer → Student accepts/confirms booking → Agreement created & sent → Student accepts agreement → Right to Rent recorded → Check-in inspection recorded → Agreement becomes `active`.
- [ ] **Finance cycle:** Finance creates deposit from agreement snapshot → Generates/issues invoices → Student sees invoices & downloads PDF → Finance records & allocates partial payment → Balance updates → Export CSV works.
- [ ] **Maintenance & unavailability:** Student submits maintenance request → Residence/maintenance staff triages & raises work order → Property availability reflects blocking status → Resolve request → Availability unblocks.
- [ ] **Complaints & messaging:** Student submits complaint → Staff views & responds → Unread count updates across sidebar badge & split-pane inbox.
- [ ] **Access boundaries:**
  - [ ] Student cannot access `/accounts/`, `/finance/invoices/`, `/students/staff/applications/`, or another student's records.
  - [ ] `maintenance` role cannot view complaint summaries or finance ledger.
  - [ ] `finance` role cannot manage accounts/roles.

---

## 3. Technical, Accessibility & CI Sign-Off (`FE-24` / `FE-25`)

- [ ] Keyboard-only navigation works through header/sidebar, forms, accordion, and modals with visible gold `:focus-visible` outlines.
- [ ] Body and muted text contrast meets WCAG AA (≥ 4.5:1) against dark navy surfaces.
- [ ] `print.css` produces clean, ink-friendly white-background printouts for Applications Queue, Invoice Detail, and Maintenance Request Detail.
- [ ] Zero browser console errors or missing static asset 404s.
- [ ] No overlapping sidebar links at `1280×720` or `1440×900` viewports.
- [ ] GitHub Actions CI passes on `main`:
  - [ ] `python manage.py check`
  - [ ] `python manage.py makemigrations --check`
  - [ ] `python manage.py migrate`
  - [ ] `python manage.py test apps`
- [ ] `README.md` accurately describes running the application with the finished frontend.
