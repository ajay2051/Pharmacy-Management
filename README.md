# Mini Pharmacy Management Backend

Multi-branch pharmacy backend built with **Django + Django REST Framework + PostgreSQL**.
It provides role-based access (Super Admin / Branch Admin / Staff), branch-level data isolation,
a medicine catalogue with expiry-tracked batches, per-branch inventory with a full stock ledger,
and transactional billing that stays correct under concurrent sales.

## Technologies
Python 3.12, Django, Django REST Framework, PostgreSQL 16, SimpleJWT (authentication),
drf-yasg (Swagger / OpenAPI), Gunicorn, Docker & Docker Compose, Git/GitHub.

## Project structure
```
config/      project settings, root urls, wsgi        (your settings package may have a different name)
accounts/    AuthUser (role + branch), signup, login, token refresh, create_super_admin command
branches/    Branch management
medicines/   Categories and medicine catalogue
inventory/   Stock batches (per branch / medicine / batch), stock movement ledger, stock services
billing/     Invoices and line items, transactional sale service
utils/       permissions, branch-scoping mixin, branch resolution, exception handling, swagger helpers, test fixtures
```

## Quick start with Docker (recommended)
```bash
git clone <your-repo-url> pharmacy && cd pharmacy
cp .env.example .env                 # then edit the secrets
docker compose up --build -d         # starts PostgreSQL + the API (migrations run automatically)

# create the first Super Admin
docker compose exec web python manage.py create_super_admin --email root@example.com --password 'MyPassword123!'
```
The API is now at **http://localhost:8000/api/** and the Swagger UI at **http://localhost:8000/swagger/**
(use the swagger path configured in your `urls.py`).

Useful commands:
```bash
docker compose logs -f web                     # follow API logs
docker compose exec web python manage.py migrate
docker compose down                            # stop (data is kept in the pgdata volume)
docker compose down -v                         # stop and DELETE the database volume
```

## Local setup without Docker
Requirements: Python 3.12+, PostgreSQL 14+.
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
createdb pharmacy                                      # or create the database in pgAdmin
cp .env.example .env                                   # set DB_HOST=localhost and your DB credentials
python manage.py migrate
python manage.py create_super_admin --email root@example.com --password 'MyPassword123!'
python manage.py runserver
```

## Environment variables
| Variable | Purpose | Default |
|---|---|---|
| `DJANGO_SECRET_KEY` | Django secret key (required in production) | – |
| `DJANGO_DEBUG` | `True` for local development only | `False` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated host names | `localhost,127.0.0.1` |
| `TIME_ZONE` | Used to decide what "today" is when checking expiry | `UTC` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | PostgreSQL credentials | `pharmacy`, `postgres`, `postgres` |
| `DB_HOST`, `DB_PORT` | Database location (`db:5432` is set by Docker Compose) | `localhost`, `5432` |
| `RUN_MIGRATIONS` | Docker only: run `migrate` on container start | `true` |
| `RUN_COLLECTSTATIC` | Docker only: run `collectstatic` on container start | `true` |

## Database migrations
```bash
python manage.py makemigrations     # only after changing models
python manage.py migrate
```
With Docker, `migrate` runs automatically on every start of the `web` container.

## Running the tests
```bash
python manage.py test                       # all tests
python manage.py test billing               # one app
python manage.py test billing.tests.ConcurrentSalesTests   # one class
```
With Docker:
```bash
docker compose run --rm web python manage.py test
```
The database user must be allowed to create databases (Django creates and drops `test_<DB_NAME>`).
The concurrency tests use real threads and therefore require PostgreSQL.

## API documentation
Swagger UI and ReDoc are served by drf-yasg (paths as configured in `urls.py`, typically `/swagger/` and `/redoc/`).
Click **Authorize** and enter `Bearer <access token>` to try protected endpoints.

### Endpoints (all under `/api/`)
| Area | Endpoints |
|---|---|
| Auth | `POST login/`, `POST create_users/`, `POST auth/token/refresh/` |
| Branches | `GET/POST branches/`, `GET/PUT/PATCH/DELETE branches/{id}/` |
| Categories | `GET/POST categories/`, `GET/PUT/PATCH/DELETE categories/{id}/` |
| Medicines | `GET/POST medicines/`, `GET/PUT/PATCH/DELETE medicines/{id}/` |
| Inventory | `GET/POST inventory/batches/`, `GET inventory/batches/{id}/`, `POST inventory/batches/{id}/adjust/` |
| Stock movements | `GET inventory/movements/`, `GET inventory/movements/{id}/` |
| Billing | `GET/POST invoices/`, `GET invoices/{id}/` |

Lists are paginated (`?page=`), most are searchable (`?search=`), and Super Admin can narrow by `?branch=<id>`.

## Roles and permissions
| Capability | Super Admin | Branch Admin | Staff |
|---|---|---|---|
| Create / edit / delete branches | yes | no | no |
| View branches | all | own | own |
| View medicines & categories | yes | yes | yes |
| Create / edit medicines & categories | yes | yes | no |
| Delete medicines & categories | yes | no | no |
| Receive / adjust stock | any branch | own branch | no |
| View stock, movements, invoices | all (or `?branch=`) | own branch | own branch |
| Create invoices | any branch (must send `branch`) | own branch | own branch |

## Key design decisions
- **Branch isolation:** every branch-owned list is filtered by the caller's branch before any lookup, so other branches' records return 404. Writes resolve the branch from the user; naming another branch is a 403.
- **Role/branch consistency:** a database `CHECK` constraint guarantees Super Admins have no branch and every other role has exactly one.
- **Batches:** quantity and expiry live on per-branch stock batches, so one medicine can hold several batches with different expiry dates. The medicine API returns `quantity` (unexpired units) and `nearest_expiry` for the caller's branch.
- **Stock ledger:** quantities are never overwritten directly. Every change (receipt, adjustment, sale) locks the batch row and appends an immutable stock movement.
- **Billing transaction:** one `transaction.atomic()` locks batches with `SELECT ... FOR UPDATE` (fixed lock order, so no deadlocks), sells earliest-expiry stock first, never sells expired batches, and creates the invoice, items and movements together. Any failure rolls everything back; insufficient stock returns 409.
- **No duplicate deductions:** an `Idempotency-Key` header makes retries safe; a replay returns the original invoice (200) without deducting stock again.
- **Database constraints:** non-negative stock, unique batch per branch/medicine/number, non-negative prices, valid discount, `total = subtotal - discount`, `line_total = unit_price x quantity`, `PROTECT` on relations (surfaced as 409 on delete).

## Settings the Docker setup expects
```python
import os

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() == "true"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost").split(",")

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.environ.get("DB_NAME", "pharmacy"),
    "USER": os.environ.get("DB_USER", "postgres"),
    "PASSWORD": os.environ.get("DB_PASSWORD", "postgres"),
    "HOST": os.environ.get("DB_HOST", "localhost"),
    "PORT": os.environ.get("DB_PORT", "5432"),
}}

# static files (Swagger UI assets) when running under Gunicorn
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# MIDDLEWARE: add "whitenoise.middleware.WhiteNoiseMiddleware" right after SecurityMiddleware
```
`requirements.txt` must include: `Django`, `djangorestframework`, `djangorestframework-simplejwt`, `drf-yasg`,
`psycopg[binary]`, `gunicorn`, `whitenoise` (and `django-debug-toolbar` only if you use it in development).