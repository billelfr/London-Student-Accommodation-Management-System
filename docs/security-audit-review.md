# P4-04 authorization and audit review

**Scope:** server-rendered sensitive endpoints in accounts, students, properties,
bookings, agreements, finance, and operations. **Review date:** 2026-12-20.

Authentication is session based. `login_required` redirects anonymous users;
`role_required` denies authenticated users outside the named roles and allows
superusers. Object ownership is checked separately for student-facing records.
Successful state changes write `operations.AuditLog` through
`apps.accounts.services.log_action`; its `user`, `action`, `entity`,
`entity_id`, and `created_at` fields identify actor, action, object, and time.
Audit writes share the state change's database transaction. Notification calls
are not audit records.

## Sensitive endpoint matrix

| Area and endpoints | Access rule | State-change audit |
|---|---|---|
| Account and role administration: account/user list, detail, create, edit, toggle-active, role list/create/edit | `manager`; superuser bypass through `role_required` | Create, update, activate, and deactivate events identify the account; role create/update events identify the role. Create/edit/toggle handlers are atomic with their audit write. Route aliases use the same guarded views. |
| Django admin: user and role changes; audit log list/detail | Django AdminSite first requires an active `is_staff` user. Account administration forms never grant `is_staff`, so accounts created through the application cannot reach Django admin; current practical access is superuser-only. Per-model manager/superuser checks remain defense in depth, and audit-log viewing additionally requires manager role or superuser after the AdminSite gate. User deletion is disabled; role deletion is audited. Audit log is read-only. | User/role changes through admin are logged in an atomic save; role deletion is logged before removal. |
| Signup, login, logout | Signup is public; login/logout use Django authentication views | Successful student signup logs `student_registered`. Login attempts and reads do not currently create audit rows. |
| Student profile, guarantors, applications, choices, attachments, and document upload | `student` role; record queries are scoped to the signed-in student's profile/application. Staff directory and review pages require `accommodation_officer`, `residence_manager`, or `manager`. | Student writes and application transitions log the student or staff actor and affected object. Document upload and document/guarantor review are logged. Service mutations are atomic with audit writes. |
| Residence, accommodation, rate, and unavailability management | `accommodation_officer`, `residence_manager`, or `manager` | Create/update/status/unavailability writes log actor and affected record. Property service mutations are atomic with audit writes. Django admin is limited to the same roles and audits model/inline writes; status history is read-only. |
| Booking lists, offer creation, and staff cancellation | Staff roles above. Students can view and change only bookings belonging to their student profile. | Offer creation and accept/decline/cancel events log the acting user and booking. Expired offers are system actions (`user=NULL`, `details.actor="system"`) logged per booking. |
| Agreement list/create/send/cancel and inspections | Staff roles above. Agreement detail is limited to staff or agreement occupants; acceptance is limited to student-role users and the service checks actual occupant membership. Booking agreement pages are limited to staff, the booking student, or an occupant. | Agreement, right-to-rent, room status, and inspection changes log actor/action/object. |
| Finance invoices, payments, allocations, deposits, deductions, refunds | `finance` or `manager`. Student invoice/payment pages require `student` and query only records for that student. | Invoice, line, issue/cancel, payment, allocation, receipt, deduction, and refund changes log actor/action/object. Direct invoice/payment/deposit form writes are atomic with the audit write; workflow services already own transactions. |
| Maintenance requests and work orders | Students see/create only their own requests. Maintenance list/detail/triage/work-order pages require `maintenance`, `residence_manager`, or `manager`. Django admin is read-only for maintenance requests. | Request creation, triage, work-order, and availability changes are logged with actor/action/object. Incident-category admin changes are role restricted and audited. |
| Complaints | Students see/create only their own complaints. Staff complaint pages require `residence_manager` or `manager`; maintenance-only users are denied. Django admin is read-only for complaints. | Complaint creation and response/status changes are logged. Complaint-type admin changes are role restricted and audited. |

## Findings and changes

- Account administration was guarded but not audited. Manager account and role
  changes now create audit events.
- Some direct form/service writes logged after saving in autocommit mode. Those
  mutations now share an atomic transaction with the audit insert, so an audit
  failure rolls the change back.
- Finance invoice-line events now point to the affected line record. Generated
  invoice audit details include the generated invoice IDs and whether generation
  was user initiated or automated.
- Offer expiry used a bulk update with no audit trail. It now locks and records
  each expired booking, identifying the actor as the system. Both expiry paths
  use the same system actor/details; scheduled sweeps lock in primary-key order
  and skip rows held by a concurrent sweep. Offer creation expires rows only in
  its target accommodation instead of sweeping unrelated rooms.
- Booking and agreement lifecycle services now require callers to pass the real
  actor. They no longer attribute staff/system changes to the booking student.
- User/role changes through Django admin are audited too; account deletion is
  disabled there to preserve linked business and audit history. The audit log is
  now available as a read-only manager/superuser admin view.
- Finance records are read-only in Django admin; their audited finance workflows
  remain the only admin-facing mutation path. Maintenance requests and complaints
  are also read-only in admin so lifecycle rules cannot be bypassed there.

## Test evidence

The module suites already cover role separation and owner scoping for student,
finance, property, booking, agreement, and operations views. P4-04 adds explicit
actor/action/object/time assertions for account, property, document, booking
expiry, agreement, finance, and maintenance audit events, plus rollback checks
when account, property, or invoice audit writes fail.

Read access is protected by the matrix but is not recorded in `AuditLog`; this
review treats audit events as successful state changes. Login attempts and
failed authorization attempts are also not recorded. If policy requires a
read/access trail, that needs a separate event-volume and retention decision.
