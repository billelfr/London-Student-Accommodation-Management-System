# UI/UX Design Inventory — All 16 Parlour Designs

> **Inspection status:** **16 of 16 design files located and individually inspected** from `/Users/Apple/Desktop/Parlour - Emblem/`.
> **Repository verified:** `/Users/Apple/Desktop/uni/si/project` (matching GitHub `main` / PR #36).
> **Developer 4 naming note:** Referred to as `amine` in the planning prompt Section 2 and `Firas` in Sections 5–6 and `docs/conventions.md` / `docs/team-roadmap.md`. Listed as **Firas (amine)** throughout these docs.

---

## Summary Matrix

| # | Design File | Page Title | Role / Access | Existing Django URL Name | Assigned Owner | Backend Readiness |
|---|---|---|---|---|---|---|
| 01 | `landing page.png` | Parlour Public Landing Page | Public (unauthenticated) | `home` (unauth branch) | **Team Lead** | Ready (needs split from dashboard template) |
| 02 | `Parlour — Sign In.png` | Sign In | Public | `login` | **Team Lead** | Ready |
| 03 | `Parlour — Student Sign Up.png` | Create your student account | Public (new student) | `students:signup` | **Serine** | Ready |
| 04 | `Parlour — Student Home Dashboard.png` | Welcome back, \<name\> | Student | `home` (auth student branch) | **Team Lead** | Ready (minor: sidebar unread badge & Complaints link) |
| 05 | `Parlour — Staff Operations Dashboard.png` | Operations Overview | Staff / Manager | `home` (auth staff branch) | **Team Lead** | Ready (needs SVG gauge + sidebar scroll fix) |
| 06 | `Parlour — Messages Inbox.png` | Messages | All authenticated roles | `operations:message_list`, `operations:message_detail`, `operations:message_mark_read` | **Team Lead** | Ready (needs split-pane view/context enhancement) |
| 07 | `Parlour — Manager Accounts Admin.png` | Accounts | Manager / Superuser | `accounts:account_list`, `accounts:account_create`, `accounts:role_list` | **Team Lead** | Ready |
| 08 | `Parlour — Add Accommodation Unit.png` | Add Accommodation Unit | Staff (Officer / Res. Mgr / Mgr) | `properties:accommodation_create` | **Younes** | Partial (form lacks cascading Residence/Building fields) |
| 09 | `Parlour — Student Application Detail.png` | Application #\<id\> | Student (owner) | `students:application_detail` | **Serine** | Ready (verify document type labels) |
| 10 | `Parlour — Staff Applications Queue.png` | Applications | Staff (Officer / Res. Mgr / Mgr) | `students:staff_application_list` | **Serine** | Ready (verify print button + filter params) |
| 11 | `Parlour — Staff Application Review.png` | Review Application #\<id\> | Staff (Officer / Res. Mgr / Mgr) | `students:staff_application_detail` | **Serine** | Ready (verify completeness checklist context) |
| 12 | `Parlour — Tenancy Agreement Detail.png` | Agreement \<ref\> · v\<n\> | Staff / Occupant (scoped) | `agreements:detail` | **Team Lead** | Ready |
| 13 | `Parlour — Student My Invoices.png` | My Invoices | Student | `finance:my_invoices` | **Firas (amine)** | Ready |
| 14 | `Parlour — Finance Invoice Detail.png` | Invoice \<number\> | Finance / Manager | `finance:invoice_detail` | **Firas (amine)** | Ready |
| 15 | `Parlour — Finance Report.png` | Finance Report | Finance / Manager | `finance:report` | **Firas (amine)** | Ready |
| 16 | `Parlour — Maintenance Request Detail.png` | Request \<ref\> | Maintenance / Res. Mgr / Mgr | `operations:request_detail` | **Firas (amine)** | Partial (SLA target & internal triage note need check) |

---

## Detailed Design-by-Design Specification

### 01 — `landing page.png`
- **Page title:** `A calm place to settle into student life in London.`
- **Intended user/role:** Public (unauthenticated visitors, prospective students, staff entry).
- **Layout & navigation:** `public.html` shell — centered pill-framed top bar with emblem + `PARLOUR`, anchor links (`Who We Are`, `Residences`, `How It Works`, `Q&A`), right CTAs (`Sign up`, `Log in`). Footer with brand mark + links (`Login`, `Student Sign Up`, `Who We Are`, `Q&A`) + copyright.
- **Sections & components:**
  1. Hero split: serif H1, short description, `Log in` (gold primary) & `Sign up as a student` (outlined secondary) CTAs, arched ornate Parlour emblem frame.
  2. Who We Are / overview: arched London residence night photo with caption overlay + prose + 3 KPI stats (`7 Integrated Modules`, `7 Role-Scoped Portals`, `1 Auditable Record`).
  3. Residences / Portal capabilities: 4 arched photo cards (`Applications & Room Offers`, `Tenancy Agreements & Check-in`, `Rent & Deposit Ledger`, `Maintenance & Resident Care`).
  4. How It Works: 4 numbered steps (`01 Apply & Rank Choices`, `02 Review & Room Offer`, `03 Agreement & Check-in`, `04 Settle In & Support`).
  5. Q&A: 5-item expandable accordion (`How do I apply for a room at Parlour?` expanded by default).
- **Interactions & states:** Smooth anchor scrolling, accordion expand/collapse (`+`/`×`, `aria-expanded`), mobile hamburger nav.
- **Responsive notes:** Hero stacks vertically on tablet/mobile; 4-card grid collapses 4 → 2 → 1; stats row stacks cleanly.
- **Backend data & ops:** Static marketing content (no DB query required). Redirects or renders dashboard when authenticated.
- **Related pages:** `login`, `students:signup`.
- **Backend readiness:** **Ready.** Existing `templates/accounts/home.html` handles both unauth and auth states; extract unauth branch into `templates/accounts/landing.html`.
- **Owner:** **Team Lead**.

### 02 — `Parlour — Sign In.png`
- **Page title:** `Sign in`
- **Intended user/role:** All users (students, officers, residence managers, finance, maintenance, reception, managers).
- **Layout & navigation:** `auth.html` 50/50 split shell — left emblem panel with `← Back to welcome` link & `LONDON` mark; right form panel.
- **Form fields & controls:** `Email` (`username` field with `EmailAuthenticationForm`), `Password`, gold full-width `Login` button. Below divider: `New student? Create an account` link + note `Staff accounts are provisioned by the residence manager.`
- **Interactions & validation states:** Inline invalid credentials error, disabled/loading submit state optional, password visibility toggle optional, focus rings.
- **Responsive notes:** Stack vertically on `< 768px`; keep compact brand crest above form.
- **Backend data & ops:** `EmailLoginView` (`POST /login/`), CSRF token, `next` redirect support.
- **Related pages:** `home`, `students:signup`.
- **Backend readiness:** **Ready** (`apps/accounts/forms.py:EmailAuthenticationForm`, `templates/accounts/login.html`).
- **Owner:** **Team Lead**.

### 03 — `Parlour — Student Sign Up.png`
- **Page title:** `Create your student account`
- **Intended user/role:** Prospective student (public).
- **Layout & navigation:** `auth.html` 50/50 split shell (identical left branding panel as Sign In).
- **Form fields & controls:** 2-col row `First name` / `Last name`, full-width `Email`, full-width `Phone (optional)`, 2-col row `Password` / `Confirm password`, gold full-width `Create account` button, `Already have an account? Login` link.
- **Interactions & validation states:** Field-level Django validation (unique email, password match, password strength validators).
- **Responsive notes:** 2-col form rows collapse to 1-col on `< 640px`.
- **Backend data & ops:** `students:signup` (`StudentSignUpForm` — verify exact field names in `apps/students/forms.py`).
- **Related pages:** `login`, `home` / `students:profile`.
- **Backend readiness:** **Ready** (`templates/students/signup.html`).
- **Owner:** **Serine**.

### 04 — `Parlour — Student Home Dashboard.png`
- **Page title:** `Welcome back, <first_name>` + current date (right).
- **Intended user/role:** Student (`student`).
- **Layout & navigation:** `portal_student.html` sidebar (`Home`, `Profile`, `Guarantors`, `Applications`, `Bookings`, `Invoices`, `Maintenance`, `Complaints`, `Messages` with gold unread pill).
- **Sections & components:**
  1. Left gold-bordered card `My Accommodation Summary` + status pill (`Confirmed`): arched room photo, residence/flat/type title, tenancy period, bullet note, footer row (`Latest application: Accepted` + `View application` link).
  2. Right gold-bordered card: `Outstanding balance` (large serif £ amount), `Ongoing maintenance requests` count, `Upcoming Due Invoices` list (invoice number, due date, £ amount), gold `View invoices` button.
  3. Bottom-left `Quick Access (Favourites)`: reorderable list (`↑`, `↓`, `Remove`) + `Add shortcut` dropdown + `Pin` button.
  4. Bottom-right `Recent Messages`: unread count, 3 latest message items (subject, sender, read/unread indicator, timestamp) + `View all messages` link.
- **Interactions & states:** POST forms with CSRF for favourite add/move/remove. Graceful empty states when student has no application, booking, invoices, favourites, or messages.
- **Responsive notes:** Top 2-card row and bottom 2-col row stack on `< 1024px`.
- **Backend data & ops:** `student_kpis`, `favourites`, `available_to_add`, `recent_messages`, `unread_messages_count` from `apps/accounts/dashboard.py`.
- **Related pages:** `students:application_detail`, `bookings:booking_detail`, `finance:my_invoices`, `operations:message_list`, `operations:my_requests`, `operations:my_complaints`.
- **Backend readiness:** **Ready.** Add `Complaints` link to `sidebar_student.html` and confirm room thumbnail fallback when no `AccommodationPhoto` exists.
- **Owner:** **Team Lead**.

### 05 — `Parlour — Staff Operations Dashboard.png`
- **Page title:** `Operations Overview` + current date.
- **Intended user/role:** Manager / Superuser (and role-scoped KPI subsets for Officer, Residence Manager, Finance, Maintenance).
- **Layout & navigation:** `portal_staff.html` grouped sidebar (`Overview`, `Admissions`, `Properties`, `Finance`, `Operations`, `Reports`, `Administration`). **Layout fix required:** prevent sidebar footer collision with `Administration` links.
- **Sections & components:**
  1. Full-width gold-bordered KPI hero card: SVG semicircular `Occupancy Rate` gauge (e.g. `94.2%`, `134 / 142 lettable rooms`) + 2×4 metric grid (`Available rooms`, `Maintenance / Unavailable`, `Arrivals (7d)`, `Departures (7d)`, `Open incidents`, `Overdue jobs`, `Open complaints`).
  2. Middle 2-col row: `Applications & Bookings` card (4 metric rows with counts) and `Finance Overview` card (`Total outstanding balance`, `Payments received this month`, `Upcoming due (14 days)`, `Unpaid issued invoices`, `Overdue invoices` in crimson).
  3. Bottom 2-col row: `Quick Access (Favourites)` + `Recent Messages` (`3 unread`).
- **Interactions & states:** Role-scoped visibility (hide cards whose KPI dict is absent). Empty/zero states + `n/a` when `occupancy_rate is None`.
- **Responsive notes:** Hero gauge stacks above metric grid on `< 768px`; 2-col rows stack cleanly.
- **Backend data & ops:** `residence_kpis`, `officer_kpis`, `finance_kpis`, `favourites`, `recent_messages`, `unread_messages_count`.
- **Related pages:** All staff module queues and reports.
- **Backend readiness:** **Ready.** SVG semicircle gauge can be rendered server-side via simple stroke-dasharray math.
- **Owner:** **Team Lead**.

### 06 — `Parlour — Messages Inbox.png`
- **Page title:** `Messages` + `<n> unread` counter.
- **Intended user/role:** Every authenticated role (student & staff).
- **Layout & navigation:** Portal shell matching the signed-in user's role (`portal_student.html` or `portal_staff.html`).
- **Sections & components:** Master-detail split layout:
  1. Left inbox list: message rows with gold unread dot, subject, sender, timestamp, `Mark read` action button, highlighted active row.
  2. Right reading pane (gold-bordered card): subject heading, metadata row (`From`, `Sent`, `Read`), formatted message body, contextual footer CTA link (e.g., `View request MNT-204 →`).
- **Interactions & states:** Selecting a message opens it in the right pane and marks read (or explicit `Mark read` POST). Empty inbox state and "select a message" state.
- **Responsive notes:** On mobile (`< 768px`), show inbox list first; clicking a message navigates to the detail pane with a `← Back to inbox` link.
- **Backend data & ops:** `operations:message_list`, `operations:message_detail`, `operations:message_mark_read`.
- **Backend readiness:** **Ready, with minor enhancement (`BE-FE-02`):** current views render list and detail on separate pages; pass the message list into `message_detail` context (and auto-select first/latest optional on desktop) so both URLs share the split-pane template seamlessly.
- **Owner:** **Team Lead**.

### 07 — `Parlour — Manager Accounts Admin.png`
- **Page title:** `Accounts` + right actions (`Manage roles` link, gold `Create account` button).
- **Intended user/role:** Manager / Superuser.
- **Layout & navigation:** `portal_staff.html`.
- **Sections & components:**
  1. Filter bar: search input (`Search email or name...`), role `<select>` (`All roles`), `Filter` button, `Showing N accounts` count.
  2. Data table: columns `Email`, `Name`, `Role` (slate pill), `Status` (`Active` gold/green pill, `Inactive` crimson pill), `Action` (`View →`).
- **Interactions & states:** GET query filtering (`q`, `role`), empty search state, links to `account_detail`, `account_create`, `role_list`.
- **Responsive notes:** Table wrapped in horizontal scroll container on mobile; filter bar stacks vertically.
- **Backend data & ops:** `accounts:account_list`, `accounts:account_create`, `accounts:role_list`.
- **Backend readiness:** **Ready** (`templates/accounts/account_list.html`).
- **Owner:** **Team Lead**.

### 08 — `Parlour — Add Accommodation Unit.png`
- **Page title:** `Add Accommodation Unit` with `← Back to accommodations` link.
- **Intended user/role:** Staff (`accommodation_officer`, `residence_manager`, `manager`, superuser).
- **Layout & navigation:** `portal_staff.html`, 2-column layout (main form ~70%, right guidance panel ~30%).
- **Form fields & controls:**
  - `Location & Classification`: `Residence`, `Building`, `Floor`, `Unit code` (shown with crimson validation border + inline error `A unit with this code already exists in East Wing.`), `Accommodation type`.
  - `Capacity & Availability`: `Capacity`, `Area (m²)`, `Status`, `Available from`.
  - Actions: gold `Save unit`, muted `Cancel` link.
  - Right sidebar card: `Unit Status Guidance` (`Available`, `Maintenance`, `Unavailable` definitions).
- **Interactions & states:** Field-level server validation error display, date picker, cancel back navigation.
- **Responsive notes:** Guidance card moves below form on `< 1024px`; 2-col input pairs stack on `< 640px`.
- **Backend data & ops:** `properties:accommodation_create` (`AccommodationForm`).
- **Backend readiness:** **Partial — Contract gap (`BE-FE-03`):** `AccommodationForm` uses `("code", "floor", "flat", "type", "room_number", "capacity", "area", "private_bathroom", "available_from")` and does **not** expose separate `Residence`/`Building` dropdown fields (they are parent FKs above `Floor`/`Flat`). Either render `floor`/`flat` clearly with Residence/Building labels or add cascading selector support in `apps/properties/forms.py`.
- **Owner:** **Younes**.

### 09 — `Parlour — Student Application Detail.png`
- **Page title:** `Application #<id>` + status pill (`Draft`) + `Edit details` link + `← Back to applications`.
- **Intended user/role:** Student (owner of the application).
- **Layout & navigation:** `portal_student.html`, 2-column layout (details/sub-forms left, gold-bordered `Before You Submit` checklist + actions right).
- **Sections & components:**
  1. `Summary`: `Academic period`, `Stay dates`, `Max budget`, `Preferences`.
  2. `Accommodation Choices`: ranked list (`Rank 1`, `Rank 2`, `Remove` action) + inline dropdown + `Add choice` button.
  3. `Linked Guarantors`: guarantor name + status pill (`Pending check`) + inline select + `Link guarantor` button.
  4. `Documents`: list of uploaded docs (`Passport / ID`, `University Offer Letter`) with status pills (`Verified`, `Pending`) + dashed inline upload box (document type select, file chooser, `Upload document` button).
  5. Right card `Before You Submit`: 4-row checklist (`Done` / `To do`) + gold `Submit application` + crimson-outlined `Withdraw application`.
- **Interactions & states:** Read-only lock when status is non-editable; POST forms for add/remove choice, link guarantor, upload doc, submit, withdraw. File type/size hint (`PDF or JPG, max 10 MB`).
- **Responsive notes:** Right action card moves below summary or sticks appropriately on tablet/mobile.
- **Backend data & ops:** `students:application_detail`, `application_add_choice`, `application_remove_choice`, `application_attach_guarantor`, `application_upload_document`, `application_submit`, `application_withdraw`.
- **Backend readiness:** **Ready.** Verify `DocumentType` enum labels (`passport`, `visa`, `proof_of_enrolment`, `proof_of_funds`, `guarantor_id`, `guarantor_income`, `other`) vs mockup label `Visa / Share Code`.
- **Owner:** **Serine**.

### 10 — `Parlour — Staff Applications Queue.png`
- **Page title:** `Applications` + top-right `Application report` link and gold `Print list` button.
- **Intended user/role:** Staff (`accommodation_officer`, `residence_manager`, `manager`, superuser).
- **Layout & navigation:** `portal_staff.html` (needs sidebar scroll fix).
- **Sections & components:**
  1. Filter bar: search input (`Search student name, email, number...`), `All statuses` select, `All periods` select, `Filter` button, `Clear` link, `Showing N applications` count.
  2. Table: `#`, `Student` (name + email), `University`, `Stay Dates`, `Status` (color-coded pills: `Under review`, `Submitted`, `Incomplete`, `Wait-listed`, `Accepted`, `Rejected`), `Submitted`, `Action` (`Review →`).
- **Interactions & states:** GET query filters, clear button, print view via `print.css`, empty state.
- **Responsive notes:** Scrollable table wrapper on `< 1024px`.
- **Backend data & ops:** `students:staff_application_list`, `students:application_report`.
- **Backend readiness:** **Ready.**
- **Owner:** **Serine**.

### 11 — `Parlour — Staff Application Review.png`
- **Page title:** `Review Application #<id>` + status pill (`Under review`) + `← Back to applications`.
- **Intended user/role:** Staff (`accommodation_officer`, `residence_manager`, `manager`, superuser).
- **Layout & navigation:** `portal_staff.html`, 2-column layout (main review sections left, gold-bordered `Completeness Checklist` & `Decision` form right).
- **Sections & components:**
  1. `Student & Stay`: Student name/email, University, Stay dates, Max budget, Preferences.
  2. `Accommodation Choices`: numbered preference list.
  3. `Guarantor Checks`: inline row per guarantor with status select (`Pending`…), `Verification note...` input, `Update check` button.
  4. `Documents`: row per document with filename, status select (`Verified`, `Pending`…), `Update document` button.
  5. Right card: `Completeness Checklist` (`Met` gold / `Not met` crimson) + `Decision` form (`Status transition` select, `Decision reason` textarea, gold `Save decision` button).
- **Interactions & states:** Separate POST forms for guarantor review, document review, and application status transition (respecting `APPLICATION_TRANSITIONS`).
- **Responsive notes:** Right checklist/decision panel stacks cleanly on `< 1024px`.
- **Backend data & ops:** `students:staff_application_detail`, `staff_review_guarantor`, `staff_review_document`.
- **Backend readiness:** **Ready.** Confirm exact context keys for completeness checklist rows in `apps/students/views.py`.
- **Owner:** **Serine**.

### 12 — `Parlour — Tenancy Agreement Detail.png`
- **Page title:** `Agreement <ref> · v<n>` + status pill (`Accepted`) + `← All booking versions`.
- **Intended user/role:** Staff & authorized occupant/student (scoped read).
- **Layout & navigation:** `portal_staff.html` (or student portal when accessed by occupant), 2-column layout.
- **Sections & components:**
  1. `Terms Snapshot`: Rent (`£245.00 / week`), Deposit (`£980.00`), Sent date, Accepted date, Property.
  2. `Occupants`: list with lead tenant label.
  3. `Right to Rent Checks`: header link `Record Right to Rent check` + check rows with status pill (`Verified`).
  4. `Inspections`: header link `Record check-in` + check-in / check-out rows with status pills (`Pending`, `Not started`).
  5. Right gold-bordered card `Agreement Lifecycle`: vertical step timeline (`Draft` ✓, `Sent` ✓, `Accepted` Current, `Active` Next, `Completed` —) + gold `Record check-in inspection` button + crimson-outlined `Cancel version` button.
- **Interactions & states:** Conditional actions by status and role (e.g., occupant sees `Accept`, staff sees `Send` / `Record check-in` / `Cancel version`).
- **Responsive notes:** Lifecycle card stacks below terms on `< 1024px`.
- **Backend data & ops:** `agreements:detail`, `agreements:send`, `agreements:accept`, `agreements:cancel`, `agreements:right_to_rent_create`, `agreements:inspection_create`.
- **Backend readiness:** **Ready.**
- **Owner:** **Team Lead** *(coordinate with Serine/Younes for booking/property display labels)*.

### 13 — `Parlour — Student My Invoices.png`
- **Page title:** `My Invoices` + top-right `See my payments →` link.
- **Intended user/role:** Student (`student`).
- **Layout & navigation:** `portal_student.html`.
- **Sections & components:**
  1. 3-column summary KPI strip: `Total outstanding` (gold), `Next due`, `Paid to date`.
  2. Invoice table: `Invoice`, `Accommodation`, `Period`, `Due` (with inline crimson `Overdue` badge when overdue), `Total`, `Paid`, `Balance` (color-coded), `PDF` (`Download PDF` gold link).
- **Interactions & states:** Direct PDF download links (`finance:invoice_pdf`), empty state when no invoices issued.
- **Responsive notes:** KPI strip stacks 3 → 1; table scrolls horizontally on mobile.
- **Backend data & ops:** `finance:my_invoices`, `finance:my_payments`, `finance:invoice_pdf`.
- **Backend readiness:** **Ready.**
- **Owner:** **Firas (amine)**.

### 14 — `Parlour — Finance Invoice Detail.png`
- **Page title:** `Invoice <number>` + status pill (`Issued`) + `← Back to invoices` + right actions (`Print invoice`, gold `Download PDF`).
- **Intended user/role:** Finance / Manager / Superuser (read-only for authorized student if linked).
- **Layout & navigation:** `portal_staff.html`, 4-col KPI strip + 2-column detail layout.
- **Sections & components:**
  1. KPI strip: `Total`, `Allocated`, `Balance due` (gold), `Due date`.
  2. `Invoice Lines` table: description, amount, bold gold `Total` footer row.
  3. `Payments Allocated` table: receipt link (`REC-2026-088`), amount, status pill (`Active`), received date.
  4. Right gold-bordered card `Invoice Record`: `Agreement`, `Student`, `Accommodation`, `Billing Period`, `Issued`, audit lock note (`Issued invoices are locked for audit integrity.`), crimson-outlined `Cancel invoice` button.
- **Interactions & states:** Conditional edit/add/remove line controls when `draft`; locked read-only view when `issued`/`cancelled`; cancel POST with confirmation.
- **Responsive notes:** KPI strip 4 → 2 → 1; sidebar card stacks on `< 1024px`.
- **Backend data & ops:** `finance:invoice_detail`, `finance:invoice_pdf`, `finance:invoice_cancel`, `finance:invoice_add_line`, `finance:invoice_remove_line`.
- **Backend readiness:** **Ready.**
- **Owner:** **Firas (amine)**.

### 15 — `Parlour — Finance Report.png`
- **Page title:** `Finance Report` + `As of <date>` + top-right gold `Export CSV` button.
- **Intended user/role:** Finance / Manager / Superuser.
- **Layout & navigation:** `portal_staff.html`.
- **Sections & components:**
  1. Filter bar: `As of`, `Residence` (`All residences`), `From`, `To`, `Apply filters` button, `Clear` link.
  2. 5-col KPI strip: `Active invoices`, `Total billed`, `Outstanding` (gold), `Overdue (N)` (crimson), `Deposits held` (gold).
  3. Left column: `Billing Breakdown` horizontal progress bars (`Collected`, `Current unpaid`, `Overdue`), `Payment Allocation Breakdown` bars (`Allocated`, `Unapplied cash`), `Deposits Ledger` 5-col mini-strip (`Required`, `Received`, `Deducted`, `Refunded`, `Held`).
  4. Right column: `Largest Student Balances` table + crimson-bordered `Overdue Invoices` card (badge `3 overdue`, clickable rows).
- **Interactions & states:** GET date/residence filter params, CSV export (`finance:invoice_export_csv` / `payment_export_csv`), pure CSS/HTML width-percentage bars (zero charting library needed!).
- **Responsive notes:** KPI strip 5 → 2 → 1; 2-col report body stacks on `< 1024px`.
- **Backend data & ops:** `finance:report`.
- **Backend readiness:** **Ready** (PR #36 explicitly unified occupancy & finance report filters and bar charts!).
- **Owner:** **Firas (amine)**.

### 16 — `Parlour — Maintenance Request Detail.png`
- **Page title:** `Request <ref>` + status pills (`Scheduled`, `High`, `Overdue`) + `← Back to requests` + top-right `Print` button.
- **Intended user/role:** Maintenance / Residence Manager / Manager / Superuser.
- **Layout & navigation:** `portal_staff.html`, 2-column layout (incident + work orders left, gold-bordered `Update Request` triage form right).
- **Sections & components:**
  1. `Incident Summary`: `Student`, `Residence`, `Location`, `Category`, `Reported`, `Target by` (crimson when overdue).
  2. `Description`: resident issue text.
  3. `Work Orders`: header button `Raise a work order` + table (`Order`, `Assigned to`, `Scheduled`, `Work done`, `Duration`, `Action: Edit`).
  4. Right gold-bordered card `Update Request`: `Status` select, `Urgency` select, `Internal triage note` textarea, gold `Save changes` button.
- **Interactions & states:** POST triage update, links to `work_order_create` and `work_order_edit`, printable via `print.css`.
- **Responsive notes:** Update card moves below work orders on `< 1024px`; work order table scrolls horizontally on mobile.
- **Backend data & ops:** `operations:request_detail`, `operations:request_triage`, `operations:work_order_create`, `operations:work_order_edit`.
- **Backend readiness:** **Partial — Contract gap (`BE-FE-05`):** Current `MaintenanceTriageForm` only exposes `("category", "urgency", "status", "description")`. Verify whether `internal_triage_note` and SLA `target_by` exist on `MaintenanceRequest` model or should be computed/added before rendering those exact controls.
- **Owner:** **Firas (amine)**.
