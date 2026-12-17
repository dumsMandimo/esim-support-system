# eSIM Customer Activation & Support Management System

A small Flask + SQLite demo of how a telecom manages business eSIM customers.

## Run
    pip install -r requirements.txt
    python app.py
Open http://127.0.0.1:5000. The first run creates `esim.db` with 100 sample eSIMs
for "Acme Logistics". Delete `esim.db` to reset the demo data.

## Features
- Dashboard: status counts, activation success rate, failed activations, top failure reasons, ticket stats
- eSIM list with status filter and search, plus "Activate all pending"
- Per-eSIM page: assign, activate, retry, suspend, reactivate, release, activation history
- Status rules enforced in code (`ALLOWED` in app.py), so illegal moves are rejected
- Simulated activations that fail 15% of the time (`FAIL_RATE`) with realistic reasons and fixes
- Support tickets with resolution notes (required to resolve or close) and time-to-resolve tracking
- Troubleshooting guide by symptom

## Structure
    app.py          routes, business logic, schema, seed data
    templates/      Jinja pages (Bootstrap 5 via CDN)
