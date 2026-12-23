# Developing Nexovia as a team

## Roles

The founder owns product priorities, user interviews, acceptance criteria, release decisions and the roadmap. A technical lead should own architecture, security review, database changes and production recovery. A designer or test reviewer can review the main user flows and accessibility. One person can cover several roles at first.

## Local development

Use the local setup described in README.md. Work with disposable accounts and a local database, or with an isolated staging deployment that has its own data, domain and provider credentials. Keep production credentials and private backups out of the repository, development chats and AI prompts.

Use feature branches and pull requests in GitHub. Include the intended user outcome, screenshots for UI changes, how you verified it, and any migration or rollback steps. Use repository settings to require review and checks before merging main when the team can maintain them. Keep Railway production access limited to maintainers.

## Reviewing AI-assisted changes

Treat AI output like any proposed contribution. The author should be able to explain what changed and why. A human reviewer should trace the route from the interface to the database, check authorization at each server entry point, and look at existing callers and stored records. Give authentication, minors' privacy, uploads, payments, and integrations dedicated review.

Run the isolated tests with `python -m unittest security_tests -q`. Test the affected flow with separate roles, including a denied action and a recovery path. For UI work, test a narrow phone viewport and keyboard navigation. Test billing and provider integrations with sandbox or mock credentials. Add automated checks alongside repeatable regression cases as the project grows.

Before a release, review the data changes and rehearse migrations against a staging copy with sensitive data removed. Keep backups encrypted and test restoring them. After merging, verify the Railway deployment and run public read-only smoke checks.

## Capacity and deployment checks

For each release that adds traffic, polling or uploads, review peak request rate, p95 latency, memory and the database connections waiting in Server diagnostics. Run the local capacity check in TESTING.md with comparable settings. If queues persist, check expensive queries and database CPU before raising the connection limit. The web service uses up to 16 PostgreSQL connections per process by default. Set `NEXOVIA_DB_POOL_MAX` between 4 and 128 to adjust it. Budget for all replicas, overlapping deployments, migrations and administrative access within the database connection allowance. Review upload and storage quotas separately against available storage.

Apply additive migrations before publishing code that needs them. Test with the production-equivalent restricted database role. Railway checks `/health/ready` before promoting the deployment. After deployment, check the homepage, activation page and people search on the official domain.

## Where to start

New developers can begin with the standalone feature modules under portfolio_hub/features and their Jinja templates. The shared Flask app and workspace JavaScript remain larger integration points. Refactor those in small pull requests that preserve behaviour and can be reverted independently.
