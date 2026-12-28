# Frontend Dependency Graph & Parallel Execution Plan — Parlour (LSAMS)

---

## 1. Visual Dependency Graph

```mermaid
flowchart LR
  subgraph P0["Phase 0 — Prep & Backend Gaps"]
    FE00["FE-00 Roadmap & Assets (Lead)"]
    BE01["BE-FE-01 Unread Count CP (Lead)"]
    BE02["BE-FE-02 Split Inbox Context (Lead)"]
    BE03["BE-FE-03 AccommodationForm Hierarchy (Younes)"]
    BE04["BE-FE-04 Reception Role Check (Lead)"]
    BE05["BE-FE-05 Maintenance SLA/Note Check (Firas)"]
  end

  subgraph P1["Phase 1 — Shared Foundation (BLOCKS TEAM)"]
    FE01["FE-01 Tokens, Base, Print, JS"]
    FE02["FE-02 Layouts & Scrollable Sidebars"]
    FE03["FE-03 Component Library & Partials"]
    FE04["FE-04 Sign In Slice — M1 GATE"]
    FE01 --> FE02 --> FE03 --> FE04
  end

  subgraph P2["Phase 2 — Parallel Flagship Screens (16 Designs)"]
    direction TB
    subgraph LEAD["Team Lead Track"]
      FE05["FE-05 Landing Page"]
      FE06["FE-06 Student & Staff Dashboards"]
      FE07["FE-07 Messages Inbox"]
      FE08["FE-08 Accounts Admin"]
      FE09["FE-09 Agreement Detail"]
    end
    subgraph YOUNES["Younes Track"]
      FE10["FE-10 Add Accommodation Unit"]
    end
    subgraph SERINE["Serine Track"]
      FE11["FE-11 Student Sign Up"]
      FE12["FE-12 Student App Detail"]
      FE13["FE-13 Staff Apps Queue"]
      FE14["FE-14 Staff App Review"]
      FE13 --> FE14
    end
    subgraph FIRAS["Firas (amine) Track"]
      FE15["FE-15 Student My Invoices"]
      FE16["FE-16 Finance Invoice Detail"]
      FE17["FE-17 Finance Report"]
      FE18["FE-18 Maintenance Request Detail"]
    end
  end

  subgraph P3["Phase 3 — Secondary Rollout (~53 Templates)"]
    FE19["FE-19 Accounts/Bookings/Agreements"]
    FE20["FE-20 Properties Rollout"]
    FE21["FE-21 Students Rollout"]
    FE22["FE-22 Finance/Ops Rollout"]
  end

  subgraph P456["Phases 4–6 — Integration, QA & Delivery"]
    FE23["FE-23 E2E Cross-Role Walkthrough"]
    FE24["FE-24 16-Screen Visual & A11y Audit"]
    FE25["FE-25 Final Polish & CI Delivery"]
    FE23 --> FE24 --> FE25
  end

  FE00 --> FE01
  FE04 --> FE05
  FE04 --> FE06
  BE01 --> FE06
  FE04 --> FE07
  BE02 --> FE07
  FE04 --> FE08
  FE04 --> FE09
  FE04 --> FE10
  BE03 --> FE10
  FE04 --> FE11
  FE04 --> FE12
  FE04 --> FE13
  FE04 --> FE15
  FE04 --> FE16
  FE04 --> FE17
  FE04 --> FE18
  BE05 --> FE18

  FE08 --> FE19
  FE09 --> FE19
  FE10 --> FE20
  FE12 --> FE21
  FE14 --> FE21
  FE15 --> FE22
  FE16 --> FE22
  FE17 --> FE22
  FE18 --> FE22

  FE19 --> FE23
  FE20 --> FE23
  FE21 --> FE23
  FE22 --> FE23
```

---

## 2. Dependency Categories

- **Tasks that block the entire team:**
  - `FE-00` → `FE-01` → `FE-02` → `FE-03` → `FE-04` (**M1 Foundation Gate**). No feature template PR merges before `FE-04` lands on `main`.
- **Tasks that block only one developer:**
  - `BE-FE-01` → Team Lead (`FE-06` live sidebar unread badge)
  - `BE-FE-02` → Team Lead (`FE-07` split-pane Messages Inbox)
  - `BE-FE-03` → Younes (`FE-10` Accommodation unit form Residence/Building fields)
  - `BE-FE-05` → Firas / amine (`FE-18` Maintenance triage note & SLA target)
  - `FE-13` → Serine (`FE-14` Staff Application Review follows queue conventions)
- **Tasks that can start immediately (while Team Lead builds the foundation):**
  - Younes: `BE-FE-03` (audit/resolve `AccommodationForm` location selection + prepare photo/sample unit fixtures)
  - Serine: Audit `apps/students/forms.py` & `views.py` context keys for `application_detail` checklist and `DocumentType` labels vs mockups
  - Firas (amine): `BE-FE-05` (verify `MaintenanceRequest` SLA target & `internal_triage_note` + prepare sample overdue invoice/request seed check)
- **Tasks that can proceed with static/mock data safely if needed:**
  - `FE-05` (Public landing page — completely static content, zero DB dependency)
  - Visual prototyping of `FE-06` SVG occupancy gauge & `FE-17` horizontal report bars
- **Tasks that require real backend integration:**
  - All authenticated Phase 2 & Phase 3 tasks (`FE-06..FE-22`), because CSRF, role gates, status transitions, and PostgreSQL constraints must be verified against live Django views.
- **Tasks that require cross-developer coordination:**
  - `FE-09` (Tenancy Agreement Detail) — Team Lead coordinates display labels with Younes (property/unit) and Serine (student/occupant).
  - `FE-06` (Dashboards) — Team Lead renders KPIs computed by Younes, Serine, and Firas's apps.
  - `FE-23` (E2E Walkthrough) — All 4 developers participate across their respective module handoffs.
- **Tasks safe to run concurrently without editing the same files:**
  - Once `FE-04` is merged, `FE-05..09` (`accounts`/`agreements`/`messages`), `FE-10` (`properties`), `FE-11..14` (`students`), and `FE-15..18` (`finance`/`operations/maintenance`) touch **disjoint template directories** and can all run in parallel in separate PRs!
  - Note the one overlap to coordinate: Team Lead edits `templates/operations/message_*.html` (`FE-07`), while Firas edits `templates/operations/request_*.html` and `complaint_*.html` (`FE-18`, `FE-22`). Different files → zero conflict.

---

## 3. Developer-by-Developer Execution Plan

### Team Lead (Dev 1)
1. **Start immediately:** `FE-00` (extract Parlour emblem assets, merge `docs/frontend/*`), then `FE-01` → `FE-02` → `FE-03` → `FE-04` on `feature/frontend-foundation`.
2. **Parallel backend prep (optional during P1/early P2):** `BE-FE-01`, `BE-FE-02`, `BE-FE-04`.
3. **After M1 merge:** `FE-06` (Dashboards) → `FE-05` (Landing Page) → `FE-09` (Agreement Detail) → `FE-07` (Messages Inbox) → `FE-08` (Accounts Admin) → `FE-19` (Secondary rollout).
4. **Reviews & handoffs:** Review all shared-CSS/component requests and cross-app PRs from Younes, Serine, and Firas (amine).
5. **Final integration:** Coordinate `FE-23`, final sign-off on `FE-24`, execute `FE-25`.

### Younes (Dev 2)
1. **Start immediately (while Lead builds foundation):** `BE-FE-03` — decide & implement (if needed) Residence/Building hierarchy clarity in `AccommodationForm` + verify `properties/` view context keys and seed photos.
2. **Wait for M1 (`FE-04`):** `FE-10` (Add/Edit Accommodation Unit form).
3. **Remaining sequence:** `FE-20` (Residences, Accommodations list/detail, Rates, Unavailability, Property Report).
4. **Reviews & handoffs:** Coordinate accommodation display fields used by Team Lead in `FE-09` and student browsing links from Serine's `application_detail`.
5. **Final integration:** Verify property/availability steps in `FE-23` + Properties slice of `FE-24`.

### Serine (Dev 3)
1. **Start immediately (while Lead builds foundation):** Audit `StudentSignUpForm`, `ApplicationDetail` completeness checklist context, and `DocumentType` enum display labels against mockups 03, 09, 10, 11.
2. **Wait for M1 (`FE-04`):** Start `FE-11` (Student Sign Up) and `FE-13` (Staff Applications Queue) in parallel or back-to-back.
3. **Remaining sequence:** `FE-12` (Student Application Detail) → `FE-14` (Staff Application Review) → `FE-21` (remaining `students/` templates).
4. **Reviews & handoffs:** Coordinate with Team Lead on `accepted application → offer creation` transition button visibility.
5. **Final integration:** Verify student admissions journey in `FE-23` + Students slice of `FE-24`.

### Firas / amine (Dev 4)
1. **Start immediately (while Lead builds foundation):** `BE-FE-05` — verify `MaintenanceRequest` SLA target & `internal_triage_note` support; check `finance:report` template context keys from PR #36.
2. **Wait for M1 (`FE-04`):** Start `FE-15` (Student My Invoices) and `FE-16` (Finance Invoice Detail).
3. **Remaining sequence:** `FE-17` (Finance Report) → `FE-18` (Maintenance Request Detail) → `FE-22` (remaining `finance/` & `operations/` templates — **excluding** `message_*.html` owned by Team Lead).
4. **Reviews & handoffs:** Coordinate with Younes on maintenance-driven `Unavailability` status display.
5. **Final integration:** Verify finance/maintenance/complaint steps in `FE-23` + Finance/Ops slice of `FE-24`.
