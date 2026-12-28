# BuildTrust

A web platform for finding and comparing construction contractors, built with FastAPI, SQLite and Jinja2 templates.

## Features

- Contractor profiles with project galleries
- Search, filter and compare contractors
- Reviews, complaints and trust scores
- Badges for contractors
- Separate dashboards for clients, contractors and admin
- Licence and GST verification by admin
- Password reset by email

## Tech stack

Python, FastAPI, SQLite, Jinja2, HTML, CSS, JavaScript

## Run locally

```bash
python -m venv .venv
.venv\Scripts\activate        # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env`, fill in your own values, then start the app:

```bash
uvicorn main:app --reload
```

Open http://127.0.0.1:8000

## Demo accounts

Sample contractors are created on first run (for local testing only), for example `shree_builders` with password `contractor123`. Create a client account from the signup page.
## Screenshots

### Home
![Home page](screenshot/home.png)

### Contractors
![Contractors page](screenshot/contractors.png)

### Dashboard
![Dashboard](screenshot/dashboard.png)
