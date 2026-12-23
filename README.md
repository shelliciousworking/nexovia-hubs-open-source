# Nexovia Sharing Hub

Nexovia is a self-hostable sharing and portfolio workspace built with Flask.
It supports personal and team portfolios, private drafts, publishing, media uploads,
comments and chats, moderation, classroom workspaces, and public creator profiles.

Commerce, payment processing, paid plans, sponsorship, sales, commissions, jobs,
and paid storage features are intentionally not part of this sharing-focused build.

## License

This project is licensed under the GNU Affero General Public License v3.0.
See [LICENSE](LICENSE).

## Local development

Requirements:

- Python 3.11 or newer
- Windows PowerShell for the included setup script

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_local.py
```

The setup script creates an isolated owner account and a local SQLite database.
It never reuses or opens the original production database.

Keep these local files private and outside version control:

- `.env.local.json`
- `data/local-dev/`
- database and media backups
- recovery and key files

## Testing

Run the available isolated unit suites:

```powershell
py -m unittest security_tests school_tests image_ocr_tests -q
```

Tests use disposable databases and synthetic identities. Read [TESTING.md](TESTING.md)
before running recovery or malware-scanner drills.

## Hosting

Use a Python-compatible host with HTTPS and persistent storage. Configure:

- `SECRET_KEY` to a long random value
- `OWNER_PASSWORD_HASH` to a Werkzeug password hash
- `DATA_DIR` to a persistent writable directory
- PostgreSQL with `DATABASE_URL` when persistent relational storage is required

Do not enable `LOCAL_DEV` in production.

Do not place secrets or database files in the repository. Back up the complete data
directory and media store separately, using encrypted storage and isolated recovery tests.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
For bugs and feature proposals, use the GitHub issue templates.

## Project layout

- `app.py`: Flask application entry point and shared routes
- `portfolio_hub/`: database, authentication, feature modules, and web helpers
- `templates/`: Jinja templates
- `static/`: browser JavaScript, CSS, and public assets
- `ops/`: backup, restore, scanner, and recovery utilities
