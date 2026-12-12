# London Student Accommodation Management System

Django and PostgreSQL application for managing student accommodation, applications, bookings, agreements, finance, and operations.

## Requirements

- Python 3.12 or later
- Docker with Docker Compose
- PostgreSQL is provided by Docker; PostgreSQL does not need to be installed locally

## Setup

### Windows (PowerShell)

```powershell
Copy-Item .env.example .env
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
docker compose up -d db
```

### Linux

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
docker compose up -d db
```

To recreate the database container while discarding existing database data:

```bash
docker compose down -v
docker compose up -d db
```

The `.env` values must match the Docker PostgreSQL values. The default `.env.example` uses `POSTGRES_HOST=localhost`, which allows local Django commands on Windows or Linux to connect to the database published by Docker.

## Running Django

Windows:

```powershell
python manage.py check
python manage.py runserver
```

Linux:

```bash
python manage.py check
python manage.py runserver
```

Open `http://127.0.0.1:8000/`.

## Database migrations

Do not run `python manage.py migrate` until a custom Django `User` model has been created and `AUTH_USER_MODEL` has been configured.

Django models and migrations are the only source of truth for the database schema.

When a custom User model is added, create migrations only through the team leader's process and follow the migration convention in `docs/conventions.md`.

## Useful Docker commands

```bash
docker compose ps
docker compose logs db
docker compose down
docker compose down -v
```

Use `docker compose down -v` only when existing database data may be discarded.

## Folder map

```text
config/         Django project settings and URL configuration
apps/           Django applications
  accounts/     Users and roles
  properties/   Residences, accommodation, rates, and availability
  students/     Students and applications
  bookings/     Accommodation offers and bookings
  agreements/   Agreements and inspections
  finance/      Invoices, payments, and deposits
  operations/   Maintenance and complaints
templates/      Shared and app-specific HTML templates
static/         CSS, JavaScript, and images
docs/           Architecture, conventions, and team tasks
```

## Documentation

- [Architecture](docs/architecture.md)
- [Conventions](docs/conventions.md)
- [Team tasks](docs/tasks.md)
