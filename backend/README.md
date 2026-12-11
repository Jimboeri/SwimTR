# SwimTR backend

Django 5.2 (Python 3.12) with PostgreSQL 16, run with Docker Compose.
Requirements are in [../SwimTR-Specification.md](../SwimTR-Specification.md).

## Run locally

From the repository root:

```bash
cp .env.example .env          # first time only, then edit the secrets
docker compose up --build     # starts db + web; migrations run automatically
```

- App health check: <http://localhost:8000/health/> → `{"status": "ok"}`
- Django admin: <http://localhost:8000/admin/>

Create an admin login (first time):

```bash
docker compose exec web python manage.py createsuperuser
```

## Everyday commands

```bash
docker compose up -d                                         # start in background
docker compose logs -f web                                   # follow app logs
docker compose exec web python manage.py makemigrations      # after model changes
docker compose exec web python manage.py migrate
docker compose exec web python manage.py shell
docker compose down                                          # stop (data is kept)
docker compose down -v                                       # stop and DELETE the database
```

The `backend/` folder is mounted into the container, so code changes reload automatically.
New files created inside the container (e.g. by `makemigrations`) are owned by root;
add `--user "$(id -u):$(id -g)"` to `docker compose exec` to avoid that.

## Layout

```text
backend/
├── Dockerfile
├── requirements.txt
├── manage.py
├── config/        # project settings, URLs, WSGI/ASGI
└── accounts/      # custom User model (super users and organizers)
```

## Configuration

All settings come from environment variables in `.env` (see [../.env.example](../.env.example)).
The development server is used for now; production settings are plan card P5-02.
