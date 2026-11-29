# MediAssist

MediAssist is a FastAPI-based healthcare API project for managing
patient information and clinical records, with authentication,
role-based access, and AI-assisted clinical summaries.

> **Important:** This is a learning/development project, not a
> substitute for professional medical advice, diagnosis, or treatment.
> Use synthetic data during development. Do not use real patient
> information in an unapproved deployment.

## Features

-   REST API built with FastAPI
-   Patient and clinical-record management
-   SQLAlchemy database integration
-   Alembic database migrations
-   JWT authentication and password hashing
-   Role-based access for administrators and medical staff
-   Token revocation / logout support
-   AI-assisted clinical summaries and streaming responses, when
    configured
-   Interactive API documentation with Swagger UI

Features and endpoints may change as development continues.

## Tech Stack

-   Python, FastAPI, Uvicorn
-   SQLAlchemy and Alembic
-   SQLite for local development (depending on database configuration)
-   JWT authentication
-   Google Gemini API for AI features (API key required)

## Project Structure

``` text
mediassist/
├── ai/
│   ├── client.py
│   ├── cache.py
│   └── prompts.py
├── alembic/
├── auth/
│   ├── dependencies.py
│   ├── hashing.py
│   └── jwt.py
├── middleware/
├── routers/
│   ├── auth.py
│   ├── patients.py
│   ├── records.py
│   ├── ai.py
│   └── admin_router.py
├── config.py
├── database.py
├── models.py
├── schemas.py
├── crud.py
├── main.py
├── requirements.txt
└── .env
```

This structure reflects the project as currently described; file names
may change during development.

## Requirements

-   Python
-   [uv](https://docs.astral.sh/uv/) package manager

## Setup on Windows (PowerShell)

### 1. Open the project directory

``` powershell
cd "D:\FastAPI\part 3"
```

### 2. Create and activate a virtual environment

If you do not already have one:

``` powershell
uv venv fnv
```

Activate it:

``` powershell
.\fnv\Scripts\Activate.ps1
```

### 3. Install dependencies

``` powershell
uv pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root. Use the exact variable names
required by `config.py`.

Example settings:

``` env
ENVIRONMENT=development
DEBUG=true
SECRET_KEY=replace-with-a-long-random-secret
GEMINI_API_KEY=your-gemini-api-key
```

Check `config.py` for required settings and defaults. Do not commit
`.env` or expose secret keys/API keys.

Generate a secret key in PowerShell:

``` powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Copy the generated value into `.env` as `SECRET_KEY`.

### 5. Run the application

The project has `main.py` in the root folder and the FastAPI instance is
named `app`:

``` powershell
uv run uvicorn main:app --host 0.0.0.0 --port 8010 --reload
```

## API Documentation

With the server running locally:

-   Base URL: http://127.0.0.1:8010
-   Swagger UI: http://127.0.0.1:8010/docs
-   ReDoc: http://127.0.0.1:8010/redoc

Use `/docs` to inspect the routes currently registered in the
application.

## Database Migrations

MediAssist uses Alembic. Check the configured database URL and migration
setup before running commands.

Apply migrations:

``` powershell
uv run alembic upgrade head
```

Create a migration after changing SQLAlchemy models:

``` powershell
uv run alembic revision --autogenerate -m "describe the change"
```

Review generated migration files before applying them.

## Deployment Notes

For production:

-   Set `ENVIRONMENT=production` and `DEBUG=false`.
-   Configure a stable, secret `SECRET_KEY` using the hosting platform's
    environment variables.
-   Configure the production database and required API keys.
-   Listen on the hosting platform's `PORT` environment variable.
-   Configure a health-check path only if that endpoint exists in the
    application.
-   Never use real patient data in an unapproved or unsecured
    environment.

PowerShell example using a local port:

``` powershell
$env:PORT = "8010"
uv run uvicorn main:app --host 0.0.0.0 --port $env:PORT
```

## Security Notes

-   Keep `.env` out of version control.
-   Never hard-code passwords, JWT secrets, or API keys.
-   Use HTTPS in production.
-   Apply patient-level authorization in addition to role checks.
-   Use synthetic patient data for testing.
-   AI-generated summaries can be inaccurate and must be reviewed by
    qualified clinical staff.

## Development Workflow

1.  Update models, schemas, CRUD functions, or routers.
2.  Create and review an Alembic migration when the database schema
    changes.
3.  Run the application locally and test endpoints in `/docs`.
4.  Test authentication and authorization for the relevant roles.
5.  Test AI features with non-sensitive sample data.

## License

Add your chosen license here before publishing or distributing the
project.
