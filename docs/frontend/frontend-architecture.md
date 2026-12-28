# Frontend Architecture & Design System — Parlour (LSAMS)

> **Status:** Approved plan — **no packages installed and no application code modified yet.**
> **Source of truth:** `/Users/Apple/Desktop/uni/si/project` (identical to GitHub `main`, PR #36) and all 16 PNG mockups in `/Users/Apple/Desktop/Parlour - Emblem/`.

---

## 1. Recommended Frontend Stack

### Decision: **Django Templates + Modular CSS (Custom Properties Design System) + Minimal Vanilla JavaScript** (with optional progressive-enhancement **HTMX** evaluated for Phase 2+)

We evaluated four options against the actual repository (`Django 5.2.20`, `psycopg 3.3.10`, 69 existing server-rendered HTML templates, session auth, CSRF middleware, and zero existing JS/CSS build tooling):

| Option | Fit for LSAMS | Verdict |
|---|---|---|
| **Django Templates + Modular CSS Design System + Vanilla JS** | Zero Node/npm requirement, preserves all 69 templates, views, forms, session auth, CSRF, and GitHub Actions CI (`python manage.py test apps`). Fast to learn for all 4 developers. | **Recommended (Primary)** |
| **Django Templates + Tailwind CSS (Standalone CLI)** | Great utility classes and fast styling, avoids `node_modules`, single binary. Slightly adds learning curve and binary management across macOS/Windows/Linux laptops. | Viable alternative if team prefers utilities over semantic CSS |
| **Django Templates + Bootstrap 5** | Quick defaults, but heavily fights the bespoke dark-navy + antique-gold Parlour serif aesthetic (requires extensive overrides). | **Not recommended** |
| **Separate React / Next.js SPA** | Would force building a full REST/JWT API layer, duplicating auth/CSRF/validation rules, and rewriting 69 working Django views. Violates `docs/conventions.md` session-auth contract. | **Rejected** |

### Why this stack fits the team and repository
1. **Rendering approach:** Server-rendered Django Templates (`config/settings.py` already configures `TEMPLATES` with `DIRS: [BASE_DIR / "templates"]`). Every view already passes rich context dicts and Django `Form` objects.
2. **CSS framework & design tokens:** Hand-crafted modular CSS under `static/css/` layered cleanly using CSS Custom Properties (`:root` tokens), `@layer` ordering (`tokens`, `base`, `layout`, `components`, `utilities`, `print`). No compiler or `node_modules` needed; works identically on Windows, macOS, Linux, and CI.
3. **JavaScript strategy:** Minimal ES6 vanilla JS in `static/js/` strictly for progressive enhancements:
   - Mobile sidebar drawer open/close + focus trap.
   - Public landing page FAQ accordion (`aria-expanded`).
   - Print button triggers (`window.print()`) on queues, invoices, and maintenance requests.
   - Auto-dismissible flash messages / close buttons.
   - Optional confirmation modal wrapper for destructive actions (cancel invoice, withdraw application, cancel agreement) with standard form fallback.
   - Lightweight occupancy semicircle gauge animation (pure SVG rendered server-side from Django template context — zero charting library required!).
   - *Optional Phase 2+ enhancement:* Add vendored `htmx.min.js` (single static file, ~14 KB) **only if** the team wants seamless in-place message reading pane updates in `Parlour — Messages Inbox.png` without full page reload. Standard links remain as no-JS fallback.
4. **Asset & font management:**
   - **Parlour emblem crest & arched photography:** Store optimized assets in `static/img/` (SVG/WebP/PNG). Never hotlink external image URLs.
   - **Typography:** Load `Cormorant Garamond` / `Playfair Display` (serif display headings) and `Inter` (UI/body sans) via local self-hosted `.woff2` files in `static/fonts/` (recommended for offline/reliability in university demos) OR Google Fonts `<link>` with clean system fallback stack.
5. **Form validation & error display:**
   - Render Django `Form` fields through a shared template partial (`templates/includes/form_field.html`) so every label, input, select, textarea, help text, and error message automatically matches the Parlour design system.
   - Server-side `ValidationError` remains the single source of truth; inline error styling uses `--color-danger` border + message directly beneath the offending field (matching `Flat 4A` error in `Parlour — Add Accommodation Unit.png`).
   - Never duplicate business rules in JavaScript.
6. **Authentication, authorization & CSRF:**
   - Retains Django session authentication (`SessionMiddleware`, `AuthenticationMiddleware`, `CsrfViewMiddleware`).
   - All state-changing buttons (Logout, Pin/Unpin/Move favourite, Mark read, Accept/Decline/Submit/Withdraw/Cancel) use `<form method="post">` with `{% csrf_token %}`.
   - Navigation visibility is convenience only; views and services remain the authoritative permission gate (`docs/security-audit-review.md`).
7. **Frontend-to-backend data contract:** Templates consume existing Django context variables directly. Where a mockup requires a value not yet in context (e.g., overdue target date or unread message count in the sidebar), we track a dedicated `BE-FE-*` task rather than hacking logic into templates.
8. **Development & testing workflow:**
   - Developers run `docker compose up -d db` and `python manage.py runserver` as documented in `README.md`.
   - CSS/JS changes load immediately with browser refresh (`DEBUG=True`).
   - Existing CI checks (`manage.py check`, `makemigrations --check`, `migrate`, `test apps`) continue to pass without adding Node.js to `.github/workflows/ci.yml`.
   - If the team later wants `whitenoise` for serving static files in non-debug mode, add it explicitly via a PR; do not install it during this planning phase.

---

## 2. Parlour Design System Tokens

Extracted directly from all 16 inspected PNG designs in `/Users/Apple/Desktop/Parlour - Emblem/`.

### 2.1 Color Palette (`static/css/tokens.css`)

```css
:root {
  /* Backgrounds & Surfaces */
  --bg-canvas:        #0B111E; /* Primary app/page canvas (deep midnight navy) */
  --bg-sidebar:       #080D17; /* Left portal navigation rail */
  --bg-surface:       #0F1726; /* Cards, panels, tables, auth form half */
  --bg-surface-hover: #151F33; /* Table row hover, nav item hover, inbox active */
  --bg-input:         #0D1524; /* Form inputs, selects, textareas */

  /* Gold Brand Accents */
  --gold-primary:     #E5BE4D; /* Primary CTA button fill, key figures */
  --gold-hover:       #F0CE68; /* Primary CTA hover */
  --gold-muted:       #C6A241; /* Eyebrow labels, links, icons, accents */
  --gold-border:      #6F5D2B; /* Highlighted card borders (Summary, Checklist) */
  --gold-border-soft: rgba(229, 190, 77, 0.25);
  --gold-tint:        rgba(229, 190, 77, 0.10);

  /* Text Hierarchy */
  --text-primary:     #F3F4F6; /* Headings, body primary values */
  --text-secondary:   #B8C1D1; /* Descriptions, form labels, secondary copy */
  --text-muted:       #7E8A9E; /* Meta text, captions, placeholders, table headers */
  --text-inverse:     #0B111E; /* Text on gold primary CTA buttons */

  /* Borders & Dividers */
  --border-subtle:    #1F2A3F; /* Section dividers, table rows, standard cards */
  --border-input:     #2A3852; /* Default form control border */
  --border-focus:     #E5BE4D; /* Active input focus ring */

  /* Semantic Status Colors */
  --status-gold-bg:     rgba(229, 190, 77, 0.12);
  --status-gold-border: rgba(229, 190, 77, 0.45);
  --status-gold-text:   #E5BE4D;

  --status-slate-bg:     rgba(148, 163, 184, 0.10);
  --status-slate-border: rgba(148, 163, 184, 0.30);
  --status-slate-text:   #B8C1D1;

  --status-danger-bg:     rgba(239, 68, 68, 0.12);
  --status-danger-border: rgba(239, 68, 68, 0.45);
  --status-danger-text:   #F87171;

  --status-success-bg:     rgba(52, 211, 153, 0.10);
  --status-success-border: rgba(52, 211, 153, 0.35);
  --status-success-text:   #6EE7B7;

  /* Typography */
  --font-display: "Cormorant Garamond", "Playfair Display", Georgia, serif;
  --font-sans:    "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;

  /* Type Scale */
  --text-hero:   clamp(2.25rem, 4vw, 3.5rem);
  --text-h1:     clamp(1.75rem, 2.5vw, 2.25rem);
  --text-h2:     1.35rem;
  --text-h3:     1.05rem;
  --text-body:   0.9375rem; /* 15px */
  --text-sm:     0.8125rem; /* 13px */
  --text-xs:     0.75rem;   /* 12px */

  /* Spacing Scale (4px base) */
  --space-1: 0.25rem;  --space-2: 0.5rem;   --space-3: 0.75rem;
  --space-4: 1rem;     --space-5: 1.25rem;  --space-6: 1.5rem;
  --space-8: 2rem;     --space-10: 2.5rem;  --space-12: 3rem;
  --space-16: 4rem;

  /* Radius & Elevation */
  --radius-sm:   4px;
  --radius-md:   8px;
  --radius-lg:   12px;
  --radius-pill: 9999px;
  --radius-arch: 999px 999px 12px 12px; /* Signature Parlour arched image frame */

  --shadow-card: 0 8px 24px rgba(0, 0, 0, 0.28);
  --shadow-cta:  0 0 20px rgba(229, 190, 77, 0.18);

  /* Layout */
  --sidebar-width: 240px;
  --container-max: 1280px;
  --topbar-height: 72px;
}
```

### 2.2 Breakpoints
- **Desktop wide:** `>= 1280px` (full sidebar + two-column detail/action layouts)
- **Laptop / Tablet landscape:** `1024px – 1279px` (compact sidebar, slightly tighter padding)
- **Tablet portrait:** `768px – 1023px` (sidebar collapses to slide-out drawer with hamburger toggle; two-column detail grids stack cleanly)
- **Mobile:** `< 768px` (single column, scrollable tables with `overflow-x: auto`, stacked KPI rows, full-width primary buttons)

---

## 3. Four Distinct Layout Shells

The designs intentionally use **four shell layouts** sharing the same design tokens:

1. **Public Marketing Shell (`templates/layouts/public.html`)**
   - Used by: `landing page.png` (unauthenticated `/`).
   - Top horizontal pill-framed navigation bar (brand emblem + centered anchor links `Who We Are`, `Residences`, `How It Works`, `Q&A` + right `Sign up` / `Log in` buttons).
   - Full-width sections with generous vertical rhythm, arched emblem frame & London residence photography, 4-column feature cards, 4-step process row, FAQ accordion, footer.
2. **Auth Split-Screen Shell (`templates/layouts/auth.html`)**
   - Used by: `Parlour — Sign In.png`, `Parlour — Student Sign Up.png`.
   - 50/50 split on desktop (`min-height: 100vh`): left column showcases the Parlour arched emblem crest + subtle dark watermark texture + `← Back to welcome` link + `LONDON` mark; right column holds the centered form card (`Sign in` / `Create your student account`).
   - On mobile (`< 768px`), hides or condenses the left panel into a compact brand header above the form.
3. **Student Portal Shell (`templates/layouts/portal_student.html` extending `base_portal.html`)**
   - Used by: Student Home Dashboard, Application Detail, My Invoices, Messages Inbox, plus all secondary student pages (Profile, Guarantors, Applications list, Bookings, Maintenance, Complaints).
   - Single flat sidebar list: `Home`, `Profile`, `Guarantors`, `Applications`, `Bookings`, `Invoices`, `Maintenance`, `Complaints`, `Messages` (with gold unread count badge).
   - **Verified gap fix:** Current `templates/base.html` omits the `Complaints` link for students even though `operations:my_complaints` exists! Add it to the shared student sidebar.
4. **Staff Portal Shell (`templates/layouts/portal_staff.html` extending `base_portal.html`)**
   - Used by: Staff Operations Dashboard, Manager Accounts Admin, Add Accommodation Unit, Staff Applications Queue, Staff Application Review, Tenancy Agreement Detail, Finance Invoice Detail, Finance Report, Maintenance Request Detail, plus secondary staff pages.
   - Grouped sidebar sections gated by role (`Overview`, `Admissions`, `Properties`, `Finance`, `Operations`, `Reports`, `Administration`).
   - **Critical mockup bug fix:** In `Parlour — Staff Operations Dashboard.png`, `Staff Applications Queue.png`, and `Staff Application Review.png`, the bottom `Administration` links collide with the fixed user/logout footer. Our CSS **must** enforce:
     ```css
     .sidebar { display: flex; flex-direction: column; height: 100dvh; position: sticky; top: 0; }
     .sidebar__nav { flex: 1 1 auto; min-height: 0; overflow-y: auto; }
     .sidebar__footer { flex: 0 0 auto; border-top: 1px solid var(--border-subtle); }
     ```

---

## 4. Planned Template & Static File Structure

```text
static/
  css/
    tokens.css          # Colors, typography, spacing, radii, shadows
    base.css            # Reset, typography defaults, focus rings, scrollbars
    layout.css          # Public navbar, auth split, portal sidebar + main grid
    components.css      # Cards, buttons, badges, tables, forms, alerts, accordion
    pages/
      landing.css       # Public landing page arched imagery & section spacing
      dashboard.css     # KPI panels, SVG semicircular occupancy gauge
      messages.css      # Split-pane inbox layout
      reports.css       # Horizontal proportion bars, filter bars
    print.css           # Clean light-background print styles for invoices/queues
  js/
    app.js              # Mobile drawer, FAQ accordion, alert dismiss, print button
    confirm.js          # Optional accessible confirmation modal for destructive POSTs
    messages.js         # Optional progressive enhancement for split inbox navigation
  img/
    parlour-emblem.png  # Extracted Parlour crest asset
    hero-pattern.svg    # Subtle dark gothic/architectural background texture
    (residence/room photos from approved project assets)
  fonts/                # Optional self-hosted woff2 fonts

templates/
  base.html                   # Root HTML skeleton (CSS/JS includes, skip link, blocks)
  layouts/
    public.html               # Top nav + footer (unauthenticated marketing)
    auth.html                 # 50/50 split auth layout
    portal.html               # Shared sidebar + main content + messages area
  includes/
    sidebar_student.html      # Student navigation items + unread badge
    sidebar_staff.html        # Role-gated grouped staff navigation + unread badge
    messages.html             # Django flash messages (success, info, warning, error)
    page_header.html          # Back link + serif H1 + status badge + right actions
    kpi_tile.html             # Reusable stat/KPI display block
    status_badge.html         # Consistent pill badge mapping status -> tone
    form_field.html           # Label + widget + help_text + inline error styling
    empty_state.html          # Clean dark-theme empty state panel
    pagination.html           # Standard Django paginator component
    confirm_modal.html        # Accessible dialog for destructive actions
    filter_bar.html           # Reusable search/select/date GET filter bar
```

---

## 5. Role-to-Navigation Matrix (Verified Against Repository)

Verified against `templates/base.html`, `apps/accounts/dashboard.py`, and `apps/accounts/views.py`:

| Role (`user.role.name`) | Sidebar Shell | Key Visible Sections |
|---|---|---|
| Unauthenticated | `public.html` / `auth.html` | Landing page, Login, Student Sign Up |
| `student` | Student portal | Home, Profile, Guarantors, Applications, Bookings, Invoices, Maintenance, **Complaints** *(missing in current `base.html`)*, Messages |
| `accommodation_officer` | Staff portal | Overview, Admissions (Students, Applications, Bookings, Agreements), Properties, Reports (Property, Applications), Messages |
| `residence_manager` | Staff portal | Overview, Admissions, Properties, Operations (Maintenance, Complaints), Reports (Property, Applications, Operations), Messages |
| `finance` | Staff portal | Overview, Finance (Invoices, Payments, Deposits), Reports (Finance), Messages |
| `maintenance` | Staff portal | Overview, Operations (Maintenance), Reports (Operations), Messages |
| `reception` | Staff portal | *(Verify permissions in `seed_roles.py` / `BE-FE-04` — shown in `Manager Accounts Admin.png`, no dedicated KPI branch in `dashboard.py` yet)* |
| `manager` / `is_superuser` | Staff portal | All sections including `Administration` (`Accounts`, `Roles`) |

---

## 6. Component Conventions & Rules

- **One CSS owner:** Only the **Team Lead** modifies `tokens.css`, `base.css`, `layout.css`, `components.css`, and `templates/includes/*` during Phase 1–2 without PR coordination. Feature developers add page-specific styles in `static/css/pages/<app>.css` when needed.
- **No inline style hacks:** Avoid `style="display:inline"` (currently in `base.html` and `home.html`); use utility classes like `.inline-form`.
- **Accessibility floor:** Visible keyboard focus rings (`:focus-visible` gold outline), semantic `<nav>`, `<main>`, `<header>`, `<button type="submit">` vs `<a>`, `aria-label` on icon-only buttons, `aria-expanded` on accordions/drawers, WCAG AA contrast (verify `--text-muted` on `--bg-canvas` is ≥ 4.5:1 during Phase 1).
- **Printability:** `docs/tasks.md` notes printable lists are part of "Done means"; `print.css` flips dark navy to crisp white background + dark text so printing invoices, queues, and maintenance sheets never wastes toner.
- **Template context processor:** Add a small `unread_messages_count` context processor (`BE-FE-01`) so the sidebar badge renders live on **every** authenticated page (not only on the home dashboard).
