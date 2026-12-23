# Nexovia Sharing Hub

Nexovia is a self-hostable sharing and portfolio workspace built with Flask.
It supports personal and team portfolios, private drafts, publishing, media uploads,
comments and chats, moderation, classroom workspaces, and public creator profiles.
This repository contains software, not a centrally operated hosted service. Each
instance is independently configured and operated by its owner.

Commerce, payment processing, paid plans, sponsorship, sales, commissions, jobs,
and business verification are outside this project's scope. These features are
removed from the application and fresh-install schemas. Limited compatibility
handling may remain to safely process older user data or support account deletion
and data export.

Optional adult-supervised group sharing is described in
[SUPERVISED_SHARING.md](SUPERVISED_SHARING.md). Each instance operator is
responsible for enabling it, confirming moderators and setting local safety rules.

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
It does not connect to or reuse data from another installation.

Keep these local files private and outside version control:

- `.env.local.json`
- `data/local-dev/`
- database and media backups
- recovery and key files

## Testing

Run the available isolated unit suites:

```powershell
py -m unittest -q security_tests privacy_tests school_tests image_ocr_tests vault_tests
```

Tests use disposable databases and synthetic identities. Read [TESTING.md](TESTING.md)
before running recovery or malware-scanner drills.

## Hosting

Use a Python-compatible host with HTTPS and persistent storage. Configure:

- `SECRET_KEY` to a long random value
- `OWNER_PASSWORD_HASH` to a Werkzeug password hash
- `DATA_DIR` to a persistent writable directory
- PostgreSQL with `DATABASE_URL` when persistent relational storage is required
- `PUBLIC_DOMAIN` to the hostname used for canonical links and external callbacks

The instance operator is responsible for account access, privacy disclosures,
moderation, support, backups, incident response and ongoing maintenance. Do not
assume that maintainers operate or monitor your deployment.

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
