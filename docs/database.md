# Database setup

The PostgreSQL schema is stored in `db/schema.sql`.

Docker Compose mounts this file into PostgreSQL's init directory. PostgreSQL runs it automatically when the database volume is created for the first time.

To rebuild from this schema, remove the existing database volume, then start the database stack. Only do this when existing database data can be discarded.

The SQL schema is currently the source of truth for tables and enum types. Django models and migrations must be kept in sync with it before application code uses Django ORM.
