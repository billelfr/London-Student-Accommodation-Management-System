# Tasks
Field definitions: docs/schema.dbml. One small PR per step.

## Models, in this order
1. Leader: Role, User, AUTH_USER_MODEL
2. Dev 2: University, AcademicPeriod, Student, Guarantor
3. Dev 1: properties (add Unavailability.request later)
4. Dev 2: applications, documents (students app), Booking
   with no-overlap constraints (needs BtreeGistExtension)
5. Dev 3: agreements, finance
6. Leader: operations, messages, favourites, audit log

## Features
- Dev 1: property CRUD, rates, availability search, facility
  booking, demo data
- Dev 2: sign-up, profile, guarantors, applications, offers, bookings
- Dev 3: agreements, check-in/out, invoices, payments, deposits
- Leader: login, roles, layout, maintenance, complaints, dashboards

## Done means
Role checks, search and filters, printable list, tests,
screenshot for the manual, your report section.
