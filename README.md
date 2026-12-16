# Continuity: Student Group Continuity Management System

Django (REST API, SQLite) backend + React (Vite) frontend.

## Backend (terminal 1)
    cd backend
    python -m venv .venv
    source .venv/Scripts/activate     # Git Bash. In Anaconda Prompt / cmd use: .venv\Scripts\activate
    pip install -r requirements.txt
    python manage.py makemigrations core
    python manage.py migrate
    python manage.py seed
    python manage.py runserver        # http://127.0.0.1:8000  (admin at /admin)

## Frontend (terminal 2, needs Node.js LTS)
    cd frontend
    npm install
    npm run dev                       # http://localhost:5173

Demo logins: morgan.lee@example.edu / Staff-pass-2026! (staff), alex.chen@example.edu / Student-pass-2026! (student).
Create a Django admin login with: python manage.py createsuperuser

## Tests
    cd backend
    python manage.py test core        # 10 automated tests: auth, roles, groups, forms, peer review, issues, flags, extensions

After pulling an update that changes models, run `python manage.py makemigrations core` then `python manage.py migrate`.
