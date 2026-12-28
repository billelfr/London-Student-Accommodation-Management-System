# Frontend Task Board — Parlour (LSAMS)

> Initial implementation tasks are marked **Todo**. Existing prerequisites verified in the repository are marked **Verified / Ready** or **Needs Verification**.
> **Developer 4 naming note:** Listed as **Firas (amine)** (`amine` in planning prompt §2; `Firas` in prompt §5–6, `docs/conventions.md`, and `docs/team-roadmap.md`).

---

## Verified Repository Prerequisites

| Ref | Item | Status | Evidence |
|---|---|---|---|
| PR-36 | Backend models, services, URLs, views, reports & occupancy filters | **Verified / Ready** | `/Users/Apple/Desktop/uni/si/project` matches GitHub `main` (`60e02ac`) |
| ENV-01 | Python & Django environment | **Verified / Ready** | `.venv` has Python 3.15.2, Django 5.2.20, psycopg 3.3.10; CI uses Python 3.12 + PostgreSQL 16 |
| UI-16 | All 16 UI/UX design PNGs located & inspected | **Verified / Ready** | `/Users/Apple/Desktop/Parlour - Emblem/` (16 of 16 inspected) |
| TPL-69 | Baseline unstyled HTML templates | **Verified / Ready** | 69 HTML files under `templates/` |
| STATIC-0 | Static CSS/JS/img directories | **Empty (`.gitkeep` only)** | No frontend build tooling or `package.json` |

---

## Backend Dependency Tasks (`BE-FE-*`)

| Task ID | Title | Owner | Priority | Effort | Status | Blocks |
|---|---|---|---|---|---|---|
| `BE-FE-01` | Add `unread_messages_count` global context processor | Team Lead | P1 | 2 h | Todo | `FE-06` |
| `BE-FE-02` | Pass inbox queryset into `message_detail` for split-pane view | Team Lead | P1 | 3 h | Todo | `FE-07` |
| `BE-FE-03` | Resolve `AccommodationForm` Residence/Building cascading selector UX | Younes | P1 | 3 h | Todo | `FE-10` |
| `BE-FE-04` | Verify `reception` role permissions in `seed_roles.py` & `dashboard.py` | Team Lead | P2 | 2 h | Todo | `FE-06`, `FE-08` |
| `BE-FE-05` | Verify `target_by` SLA deadline & `internal_triage_note` on `MaintenanceRequest` | Firas (amine) | P2 | 3 h | Todo | `FE-18` |

---

## Team Lead (Developer 1)

| Task ID | Title | Phase | Priority | Effort | Dependencies | Status |
|---|---|---|---|---|---|---|
| `FE-00` | Approve roadmap & extract Parlour static brand assets | P0 | P0 | 2 h | — | **Done** |
| `FE-01` | Design tokens, base typography, print CSS & core JS | P1 | P0 | 6 h | `FE-00` | **Done** |
| `FE-02` | Root, public, auth split & scrollable portal shells | P1 | P0 | 8 h | `FE-01` | **Done** |
| `FE-03` | Reusable component library & template partials | P1 | P0 | 8 h | `FE-02` | **Done** |
| `FE-04` | Reference vertical slice: `Parlour — Sign In.png` | P1 | P0 | 4 h | `FE-03` | **Done** |
| `FE-05` | Public landing page (`landing page.png`) | P2 | P1 | 6 h | `FE-04` | Todo |
| `FE-06` | Student Home & Staff Operations Dashboards | P2 | P0 | 8 h | `FE-04`, `BE-FE-01` | Todo |
| `FE-07` | Split-pane Messages Inbox | P2 | P1 | 5 h | `FE-04`, `BE-FE-02` | Todo |
| `FE-08` | Manager Accounts Admin list & filters | P2 | P1 | 4 h | `FE-04` | Todo |
| `FE-09` | Tenancy Agreement Detail + lifecycle timeline | P2 | P1 | 6 h | `FE-04` | Todo |
| `FE-19` | Secondary `accounts/`, `bookings/`, `agreements/` rollout | P3 | P1 | 6 h | `FE-08`, `FE-09` | Todo |
| `FE-23` | Coordinate cross-module E2E walkthrough | P4 | P0 | 6 h | `FE-19..22` | Todo |
| `FE-24` | Visual fidelity, responsive & a11y audit (Lead slice + sign-off) | P5 | P0 | 4 h | `FE-23` | Todo |
| `FE-25` | Final polish, CI green & delivery docs | P6 | P0 | 4 h | `FE-24` | Todo |

---

## Younes (Developer 2 — Properties, Units, Rates & Availability)

| Task ID | Title | Phase | Priority | Effort | Dependencies | Status |
|---|---|---|---|---|---|---|
| `BE-FE-03` | Resolve `AccommodationForm` Residence/Building hierarchy UX | P0/P2 | P1 | 3 h | — *(can start immediately)* | Todo |
| `FE-10` | Add/Edit Accommodation Unit form + status guidance card | P2 | P0 | 6 h | `FE-04`, `BE-FE-03` | Todo |
| `FE-20` | Secondary `properties/` rollout (Residences, Units, Detail, Rates, Unavailability, Report) | P3 | P1 | 14 h | `FE-10` | Todo |
| `FE-24` | Visual fidelity, responsive & a11y audit (Properties slice) | P5 | P0 | 4 h | `FE-23` | Todo |

---

## Serine (Developer 3 — Students, Guarantors, Documents & Applications)

| Task ID | Title | Phase | Priority | Effort | Dependencies | Status |
|---|---|---|---|---|---|---|
| `FE-11` | Student Sign Up (`Parlour — Student Sign Up.png`) | P2 | P0 | 4 h | `FE-04` | Todo |
| `FE-12` | Student Application Detail + inline choices/guarantors/upload | P2 | P0 | 7 h | `FE-04` | Todo |
| `FE-13` | Staff Applications Queue + filters + print | P2 | P0 | 5 h | `FE-04` | Todo |
| `FE-14` | Staff Application Review + checklist + decision card | P2 | P0 | 6 h | `FE-04`, `FE-13` | Todo |
| `FE-21` | Secondary `students/` rollout (Profile, Guarantors, Directory, App list/form, Status, Report) | P3 | P1 | 14 h | `FE-12`, `FE-14` | Todo |
| `FE-24` | Visual fidelity, responsive & a11y audit (Students slice) | P5 | P0 | 4 h | `FE-23` | Todo |

---

## Firas / amine (Developer 4 — Finance, Maintenance & Complaints)

| Task ID | Title | Phase | Priority | Effort | Dependencies | Status |
|---|---|---|---|---|---|---|
| `BE-FE-05` | Verify `target_by` SLA & `internal_triage_note` on `MaintenanceRequest` | P0/P2 | P2 | 3 h | — *(can start immediately)* | Todo |
| `FE-15` | Student My Invoices (`Parlour — Student My Invoices.png`) | P2 | P0 | 4 h | `FE-04` | Todo |
| `FE-16` | Finance Invoice Detail + lines + allocations + lock notice | P2 | P0 | 6 h | `FE-04` | Todo |
| `FE-17` | Finance Report + filters + breakdown bars + overdue card | P2 | P1 | 6 h | `FE-04` | Todo |
| `FE-18` | Maintenance Request Detail + work orders + triage panel | P2 | P0 | 6 h | `FE-04`, `BE-FE-05` | Todo |
| `FE-22` | Secondary `finance/` & `operations/` rollout (Payments, Deposits, Requests, Complaints, Ops Report) | P3 | P1 | 16 h | `FE-15..18` | Todo |
| `FE-24` | Visual fidelity, responsive & a11y audit (Finance/Ops slice) | P5 | P0 | 4 h | `FE-23` | Todo |

---

## Progress Counts

- **Total frontend tasks:** 26 (`FE-00..FE-25`, with `FE-24` shared across all 4 devs)
- **Backend prerequisite tasks:** 5 (`BE-FE-01..BE-FE-05`)
- **Flagship UI/UX screens covered:** **16 / 16 (100%)**
- **Current status:** Planning complete — 0 implementation tasks started (awaiting **M0** approval).
