# Architecture

## App ownership

- `accounts`: user identities and roles.
- `properties`: properties, rooms, rates, and availability.
- `students`: student profiles and applications.
- `bookings`: reservations and booking workflows.
- `agreements`: agreements and inspections.
- `finance`: payments, invoices, and finance records.
- `operations`: maintenance, complaints, and dashboards.

Keep Django models in `models.py`, HTTP handling thin in `views.py`, and reusable business rules in `services.py`. Views should validate input and call services rather than contain domain logic.
