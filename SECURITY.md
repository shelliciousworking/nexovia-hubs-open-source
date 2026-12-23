
# Reporting a vulnerability

Do not open a public issue for a vulnerability that could expose accounts, private records,
payments, recovery material, or hosted deployments.

When a private vulnerability-reporting channel is available for the repository, use it.
Until a private channel is configured, contact the repository maintainers through GitHub
and ask for a private communication path. Include:

- a minimal reproduction using disposable accounts and data;
- affected routes, files, and versions;
- impact and likely exploit conditions;
- suggested remediation, if available.

Never include active credentials, recovery codes, production database exports, private
uploaded files, or personal information in reports. Use an isolated instance and synthetic
data for proof-of-concept work.

The project may contain security-sensitive features but has not completed an independent
security audit. Reporters and maintainers should not treat test results or this document
as a guarantee of production readiness.

V0.15.9: flags are advisory, threshold five per session; invalid credential throttling is separate and per remote address.

# V1.3.0 security hardening
Back up before deployment. Deploy the Flask package, templates, and static assets together. Workspace scripts are served from the same origin through the asset allowlist in `portfolio_hub/web/pages.py`. Existing owner sessions are invalidated; one active owner session at a time, maximum eight hours. Local setup remains HTTP on localhost. Production HTTPS redirect must be verified at Railway; HSTS is sent by Flask in production. HTTP external links are upgraded to HTTPS, which may break HTTP-only destinations. File signature checks are not malware scanning or full decoding. Draft validation is structural, not a complete schema. No live security audit was performed.

Test locally: login, draft save, publish, unpublish, requests, backup, logout, images/audio/video/PDF, theme changes and mobile navigation. Check browser console for CSP violations. Verify a logged-out browser cannot read private data or modify state. Verify expired/previous sessions are rejected. Verify Railway HTTPS redirect and secret scanning in GitHub. Never commit backups, secrets or database files.


V0.17.0 is a partial hardening release, not a full audit. Protection is informational and does not block manual moderation. Counts are distinct unresolved reporters, not verified distinct humans.


Database exports contain sensitive private records and credential hashes; never publish or commit them. The new export excludes owner/access sessions and session activity. Existing legacy backup endpoint remains available.


Staff chat uses separate tables and checks current staff membership on every request. Global API rate limits remain. Latest 100 messages retained.

V0.17.9: Backup passphrases are not stored. Authenticated encryption protects exported files, not the live database. Preserve original application secret separately for restored MFA.


Authentication activity stores account identity, time, context, result and successful method only. No submitted codes or secrets.


V0.17.11: independent quarantine, Owner-only incident actions with recent 2FA, no automatic deletion from failed authentication. Reports are aggregated per account.


Owner rotation is atomic, requires an already verified Owner session, password, fresh old TOTP or recovery code, and new TOTP. Pending encrypted setup expires in 10 minutes. Existing failure limiter and audit logging apply.

## V0.18.0
Policy acceptance is checked server-side; account records are versioned, visitor acceptance is session-based. This is not a substitute for GDPR lawful basis or optional consent. No security audit completed.

## Repository and tour publishing

Keep the deployment repository private and grant collaborator or installation access only to people and tools that need it. Railway should deploy the reviewed branch. Client-side JavaScript and CSS are delivered to visitors. Keep credentials, authorization decisions and private records on the server.

The frontend uses an explicit public asset list. The owner tour editor requires recent two-factor verification and a CSRF token. Uploaded movies and captions are stored as data in the application database, independently of the source tree. Release chapter graphics are rendered only from the shipped changelog. Local credential and recovery files belong outside version control.

### Owner bookmark and sign-in recovery
Open /sign-in and enter the verified security email. Confirm in the same browser, then enter the owner password and complete two-factor verification. Keep the authenticator and recovery codes available. The old OWNER_PORTAL_PATH is ignored. For emergency access during an email outage, an authorised infrastructure administrator can temporarily configure a new random OWNER_EMERGENCY_PORTAL_PATH (32-128 URL-safe characters) and use /owner-login#key=<new value>. Remove it after recovery. Never reuse a shared value.

Ten failed owner password attempts in five minutes or twelve failed authenticator attempts trigger a 15-minute owner sign-in hold. A configured verified security address receives a single-use restoration code. Restoring sign-in still requires password and MFA. A decoy ends the submitting session and holds its network for one hour. Public browsing stays online. Configure `TRUST_RAILWAY_CLIENT_IP=1` only after confirming the app receives requests exclusively through a Railway ingress that supplies X-Real-IP. On Railway without that setting, the guard revokes the session and holds the submitting browser to avoid blocking everyone behind a shared proxy. Direct deployments use the peer address. Device recognition is optional, host-only, HttpOnly, SameSite=Strict and Secure in production, lasts 30 days, and never exempts a device from MFA. Sensitive owner actions retain their five-minute step-up window.
