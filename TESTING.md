## Isolated release checks

Use the repository's Python environment. Run each command in its own process.

* Run `python -m unittest -q security_tests school_tests image_ocr_tests` with the local OCR executable configured. The privacy tests use a synthetic creator, an actual authenticator calculation, a simulated clock and a captured outbox. They never deliver external email.
* Run `python -m ops.recovery_drill --bin /path/to/postgresql/18/bin` as a non-root user. This creates a temporary loopback database, takes a host-bound backup, restores it to a new schema and checks a synthetic media archive, vault, newer erasure register and stale sessions. The disposable folder holds test data only. This does not exercise a live volume, bucket, key recovery file or outbound email. Rehearse those separately before relying on hosted recovery.
* Run `python -m ops.scan_drill --clamd /path/to/clamd` to run a private loopback scanner with one harmless fixture signature. It never uses the production signature directory. It checks both a clean file and the matching fixture, then shuts down. Do not treat this as a test of current threat coverage.

### Optional upload checks

By default no scanner service is required. Leave both NEXOVIA_CLAMAV_HOST and NEXOVIA_CLAMAV_REQUIRED unset until an isolated scanner has been provisioned and tested. After approval, set the host to a loopback address or private Railway service hostname and set REQUIRED to 1. The socket must be isolated from the internet and untrusted services. No identity or filename is sent. The scanner can see file bytes. Vault and backup contents must stay outside this interface.

Use fresh signatures, monitor their age and set the scanner to report encrypted files and scan-limit failures. Match StreamMaxLength, MaxFileSize and MaxScanSize to the allowed file sizes and resource budget. Rehearse clean, rejected, oversized, offline, busy and timeout cases before rollout. A required check that cannot finish blocks the upload. A blocked file stays in the private request spool until the request is closed. No permanent quarantine copy is retained. Existing files are not rescanned. Check that the public disclosures match the deployment before activating.

### Private live export check

Only use an approved, disposable individual creator with its own sign-in and verified mailbox. Request the copy under Account & security. Verify the immediate notice, wait at least eight hours, and open the email link while signed in as the same creator. Enter the separate emailed code and confirm the request yourself. Check the ZIP locally for the synthetic profile and personal test upload. It must exclude team files and credentials. Confirm a second download is rejected. Delete local test files and close the disposable account. Keep links, codes, the archive and screenshots of personal records out of logs and issue reports.

### Walkthrough usability checks

Open /guide as a guest at phone, tablet and desktop widths. Step through each example, restart halfway and try again after completion. Check keyboard focus, both themes and the script-free fallback. Then use isolated accounts to check actual publishing, parallel team editing and a private classroom hand-in. An external usability session should record confusing steps and completion outcomes only, without collecting account data.

## Local capacity check

Run `python -m ops.local_capacity --requests 80 --workers 4` from the repository with the project environment active. It reports status counts, requests per second and p95 latency across public pages. It calls Flask in-process against a fresh temporary database and never targets a live host. Results measure the application on your machine, excluding Railway ingress, network latency and production data.

## V0.19.3.2 manual checks

Verify community at 375, 767, 768, 1024 and 1280px; check long titles, voting buttons, goal counts and no horizontal overflow. Browser testing pending.


## V0.18.5
Check collapsed and expanded policy on mobile and desktop, acceptance, and new account activation.

## V0.17.6
Test profile with and without banner, long names and narrow screens. Test all API writes with valid/missing CSRF, malformed JSON, duplicate keys, nonfinite values, and cross-site headers. Test MOV conversion and team upload permissions. Runtime testing pending.

## V0.16.2
- Verify black, white, saturated and mid-tone themes in People and profile previews in both site modes. Verify banner and friend label. Syntax and sampled contrast checks passed; browser tests pending.

## V0.16.1 — Profile and chat UI

Profile banners (10 MB, personal quota), profile accent, circular avatars, aligned member cards and grouped conversations. Test public/private banner visibility, upload/remove, theme save, chat search and mobile layout.

# V0.15.11 Beta — Mobile Workspace Fix

Mobile conversation list and Back navigation, responsive modal sizing, touch controls and stacked moderation. Test on iOS Safari and Android Chrome, including keyboard, search, drafts and nested menus.

## V0.15.9
Test five valid concurrent attempts, logout and immediate login, expired session, wrong password, review permissions, backdrop and Escape, dirty close and save.

# V0.10.3 Beta — local acceptance tests
Use disposable portfolios, separate browser profiles, and a copy of the database. Do not use real private content. This is a partial integration, not a public launch candidate.

## Regression
- [ ] Owner and collaborator login/logout; duplicate session blocked; capacity lowered without eviction.
- [ ] Existing portfolio themes, mobile layout, media, publication, backup, storage, requests.
- [ ] Collaborator cannot access owner settings or unassigned draft/media.

## History and holds
- [ ] Owner edits project; history shows before/after and Owner.
- [ ] Collaborator edits title/description; history shows account name.
- [ ] Two users edit same project; stale save rejected; download remains available.
- [ ] Owner reverts latest unchanged revision; new history entry appears.
- [ ] Revert older conflicting revision rejected.
- [ ] Owner holds project; collaborator save rejected immediately; release allows saving.
- [ ] Collaborator cannot call hold/revert endpoints directly.
- [ ] Unchanged collaborator polling omits full data; changed state updates hub when safe.

## Moderation
- [ ] Owner opens Moderation inbox and assigns inbox permission to test account.
- [ ] Manager sees inbox, not owner settings; ordinary account cannot access inbox API.
- [ ] Authenticated member reports assigned portfolio from project detail.
- [ ] Manager claims case; second manager cannot claim or resolve until released/expired.
- [ ] Owner overrides claim; old manager cannot resolve it.
- [ ] Claim expires after five minutes; claiming again renews it.
- [ ] Manager without removal permission cannot remove portfolio.
- [ ] Manager with removal permission claims case and confirms removal of disposable portfolio.
- [ ] Removed portfolio disappears from public and draft; old revision cannot republish it.
- [ ] Cancel removal leaves portfolio intact.
- [ ] Revoked manager loses API access immediately.
- [ ] Backup includes history and quarantine data; no restore interface yet.

## Not implemented / do not mark as passed
Portfolio ownership, portfolio admin roles, project assignments, invitations, team chat, notifications, component merge, event cursor sync, moderation appeals, automatic claim renewal, recovery UI, full audit UI, retention limits, public report submissions. Existing signed media URLs may remain valid for 15 minutes. No runtime or browser tests were performed by the assistant.

## V0.10.1 revision interface
- [ ] History opens from project details and matches portfolio theme.
- [ ] Changed fields show expandable before/after values, including multiline text.
- [ ] Older revisions pagination and Latest/Refresh work.
- [ ] Owner restores an older version; new revision is recorded; later history remains.
- [ ] Cancel restore leaves data unchanged.
- [ ] Concurrent change after opening history rejects restore.
- [ ] Collaborator sees history but no restore controls; direct restore request denied.
- [ ] Restore updates owner interface and remains draft until published.

## V0.10.1 upload limits
- [ ] Owner opens Storage manager > Upload size limits.
- [ ] Defaults: overall 95, video 95, audio 50, image 20, PDF 30 MB.
- [ ] Settings persist after refresh and restart.
- [ ] Each category accepts valid files below its limit and rejects valid files above it.
- [ ] Exactly at limit accepted if storage quota allows; one byte above rejected.
- [ ] Overall ceiling overrides larger category limit.
- [ ] Zero disables category; overall zero disables all uploads.
- [ ] Negative, fractional, missing, and >95 values rejected by server.
- [ ] Manager/collaborator/visitor cannot read or change limits or upload directly.
- [ ] Rejected uploads do not create local or bucket objects.
- [ ] Existing media still plays after limits lowered; migration still works.
- [ ] Storage quota still applies independently.
- [ ] Mobile history and upload settings remain readable.

## V0.10.2 roles and scoped portfolio editing
- [ ] Version V0.10.2 Beta visible in management drawer.
- [ ] Owner creates access key with no assigned portfolios; account can log in.
- [ ] Website Manager label appears in management status after delegated inbox permission.
- [ ] Manager and collaborator can create individual portfolios and group portfolios.
- [ ] Created portfolio shows Admin role; owner sees it after refresh.
- [ ] Creator can edit title, theme, projects, custom sections, and save across restart.
- [ ] Another account cannot edit or claim the creator's portfolio by ID.
- [ ] Team access opens from hub even with no projects; actual account roles shown.
- [ ] Owner assigns existing account as Admin; account can edit portfolio after reload.
- [ ] Owner assigns Collaborator to one project; other project edit denied.
- [ ] Existing legacy edit keys still work until explicit assignment replaces legacy access.
- [ ] Admin cannot appoint other admins or grant access to new accounts without owner authorization.
- [ ] Creator cannot be demoted through team assignment.
- [ ] Held project cannot be edited or deleted by Admin.
- [ ] Two Admins editing same portfolio: stale save rejected and local draft retained.
- [ ] Non-owner cannot add arbitrary stored media references, publish, or access global settings.
- [ ] New portfolios start private; owner can publish using existing publication manager.
- [ ] Existing moderation, revision history, upload limits and backups still work.

Pending: per-account uploads, scoped publication, invitations, real team chat, notifications, per-role rollback, membership removal, incremental event sync. Existing legacy assignments remain portfolio-wide until explicitly changed. Collaborator polling currently returns full scoped state to refresh permissions. Do not deploy publicly before runtime security tests.

## V0.10.3 personal workspace
- [ ] Owner, manager and collaborator can open My profile & library; visitor cannot edit.
- [ ] Save headline, biography, skills and featured portfolios; refresh and restart retain values.
- [ ] Own library lists owned portfolios only; team memberships appear separately.
- [ ] Private profile inaccessible to other accounts; team visibility requires shared membership; public visibility allows visitors.
- [ ] Other viewers never receive unpublished portfolio IDs or titles through profile library.
- [ ] Account cannot edit another profile or feature a portfolio it does not own.
- [ ] Group About section shows compact account cards with actual roles.
- [ ] Clicking visible profile opens library; relevant published portfolio link opens destination.
- [ ] Admin can edit responsibility, reason and relevant published portfolio; ordinary member cannot.
- [ ] Selection reason is not returned to public visitors.
- [ ] Unpublishing relevant portfolio removes link on next fetch.
- [ ] Legacy linked members remain intact; mobile layout and existing features still work.

## V0.10.4 account, folder and publication tests
- [ ] Rotate active key: old key and session invalid, account identity and login usage preserved.
- [ ] Copy/download newly issued key; no plaintext key in list or database.
- [ ] Account settings update label, allowance and future session duration.
- [ ] Owner removes member; legacy access does not return; creator cannot be removed.
- [ ] Team member selection uses existing accounts; old portfolio references appear in collapsible folder.
- [ ] Personal library appears as folder; folder links do not grant membership.
- [ ] My publication manager lists only owned portfolios for each account, including owner.
- [ ] Publish one portfolio with selected projects; unrelated public snapshots unchanged.
- [ ] Unpublish own portfolio; draft retained; other portfolios unaffected.
- [ ] Non-owner cannot publish another account's portfolio, including assigned Admin portfolios.
- [ ] Stale publication revision rejected; held project blocks publication.
- [ ] Private blocks and modules excluded from public snapshot.
- [ ] Owner emergency unpublish still works.
- [ ] Drafts persist across devices; account draft quota rejects oversized saves without deleting prior draft.

## V0.10.5 creator accounts, team notifications and media
- [ ] Public visitor cannot register without issued key; first login retains display name.
- [ ] New duplicate/reserved display names rejected; Creator global label, team role separate.
- [ ] Portfolios and Teams tabs filter correctly, including after creation.
- [ ] Creator uploads allowed media to own portfolio; refresh, publish and playback work.
- [ ] Creator media library excludes other accounts' private uploads.
- [ ] Forged reference to another account's private media rejected.
- [ ] Owner changes individual quota; zero disables new uploads; existing files retained.
- [ ] Per-file and global storage limits still enforced.
- [ ] Team admin posts announcement; collaborator reads; unrelated account and visitor denied.
- [ ] Collaborator cannot post or delete even through API.
- [ ] Unread counts update and mark read; admin deletes announcement; other teams unaffected.
- [ ] Rate and length limits enforced; backup includes new tables and media.
- [ ] Revoked account cannot post or upload; removed team member cannot read announcements.

## V0.10.6
- [ ] Sign in again after deployment (old sessions expire).
- [ ] Admin posts once per minute; collaborator once per 30 minutes per team.
- [ ] Deleting message does not reset cooldown; unrelated accounts denied.
- [ ] Admin disables chat; members cannot toggle; announcements unaffected.
- [ ] Five minutes idle shows warning; confirm within next five minutes.
- [ ] Ten minutes idle expires server session even without browser timer.
- [ ] Background polling does not renew session; new login frees expired slot.
- [ ] Upload suspends warning; completed upload resumes timer; lease bounded to 30 minutes per upload window.
- [ ] Failed save attempts private recovery download; no global chat.

## V0.10.7
- [ ] Owner security panel visible only to owner; direct unauthorized POST denied.
- [ ] Defaults: 15 minute warning, 5 minute grace, 15/60 second chat cooldowns.
- [ ] Change settings, reload, restart; values persist.
- [ ] Disable idle expiration; absolute session expiry still enforced.
- [ ] Change cooldowns; backend enforces new values, including zero.
- [ ] Invalid settings rejected; upload exemption configurable.
- [ ] Other authenticated tabs refresh policy within 30 seconds when active.

## V0.10.8
- [ ] Automatic idle logout redirects to correct login with security notice.
- [ ] Manual End session does not show inactivity notice.
- [ ] Normal login and failed login remain unchanged.

## V0.11.0
- [ ] Owner and manager see global media usage; ordinary creators and visitors cannot retrieve it.
- [ ] Manager global storage dialog is read-only.
- [ ] Creator personal quota shown; team quota visible in admin editor only.
- [ ] Manager can create beyond normal team and portfolio count limits.
- [ ] Existing storage, draft-size and upload limits still apply.
- [ ] Indicators update after upload and navigation.

## V0.13.0
Use test accounts and non-sensitive dummy messages. Verify mobile scrolling during polling, friend request acceptance and rejection, cross-account isolation, blocking, cooldown, unread counts, report review permission, audit entries, account deletion, and existing team chat. Verify unrelated accounts cannot request friendship or retrieve messages. No attachments supported. Runtime tests not executed in build environment.

## V0.13.4
Test policy acceptance on two dummy accounts, default rejection of new requests, shared-team opt-in, daily request cap, Inbox navigation, creation date visibility and sorting. Verify unrelated accounts cannot contact each other or retrieve private creation dates. Runtime tests pending.

## V0.13.5
Test creation button desktop/mobile, Ctrl+K, deletion/restoration with dummy portfolio, quota enforcement, media cleanup references, rate limit and save error recovery. Runtime tests pending.

## Password login regression tests
- Sign in with an existing key via Account login > Activate or sign in with access key. Activate password login in Account & security; log out and sign in using username/password. Verify old key is rejected.
- Verify wrong current password, duplicate username, short password, frozen account, expired account and exhausted login allowance are rejected.
- Owner rotation disables password login and issues a new key; verify same account data remains.
- Check storage overview links and combined friend controls on mobile and desktop.

## V0.15.1 activation tests
- Activate unused key with display name, username and matching password; verify password login and rejection of reused key.
- Reject duplicate username, invalid key, short/mismatched password, expired or frozen account.
- Rotate key as Owner and recover existing account; verify identity, portfolios and teams remain unchanged.
- Check concurrent activation and existing password login.

## V0.15.8
- Publish a draft, edit it, click Save changes and verify public view.
- Verify private/new projects remain private and visibility is unchanged.
- Search moderation by title, ID, username and creator ID; verify force confirmation remains required.

## V0.15.13
- Logged out: People tab loads without a query; search name/headline/skills; open card and public portfolio.
- Private/frozen/expired profiles must not appear or open through public token.
- Owner: Moderation > Account reports > Search all accounts; search private accounts by username, name and ID; open Manage.
- Non-owner: owner-accounts endpoint must return 403.
- Mobile: cards wrap; back from profile retains search.

## V0.15.16
Verify friend badge on both profile types, report submission, duplicate/rate limits, five distinct reports without freeze or session loss, and moderator review. Existing holds remain until manually released.

## V0.16.0
Test assigning and clearing projects, direct PUT denial for unassigned projects, cross-team denial, readonly denial, stale revision rejection and admin editing. Reload member workspace after assignment changes. Runtime tests pending.


V0.17.0: isolated SQLite tests passed for duplicate counts, 24/25 threshold, protection and resolution. Runtime tests pending: private report rejection, duplicate submission, owner/manager/mod authorization, public badge, normal removal, malformed JSON and existing features.


## V0.17.1
Notification counts for chats, friend requests, invitations, announcements and lifecycle notices; team chat read cursors; profile/publication order and logout confirmation. Verify with two accounts, mobile and desktop, including pending counts and access revocation.


## V0.17.2 Beta
Account-scoped sidebar ordering, combined Inbox & chats, separate friend request preferences. Test order save/reset across reload, account isolation, notification totals, friend policy navigation, mobile layout.


Test owner download, non-owner rejection, CSRF rejection, SQLite quick_check, account login after offline restore and absence of session records. Runtime testing pending.

## V0.17.4
- On a disposable empty database, log in as Owner: workspace must be empty. Create a real portfolio, reload, publish and delete it. Existing saved portfolios must remain unchanged.


Test staff chat with Owner, Website Manager, Server Mod and ordinary account; verify revocation, unread counts, and normal user cooldowns.

V0.17.9: Python and JS syntax, encryption roundtrip, incorrect passphrase and tamper rejection tested. Flask runtime and browser deployment tests pending.


Test successful, failed and rate-limited 2FA, enrolment and recovery, search/pagination and non-owner denial. Runtime pending.


V0.17.11: isolated SQLite threshold, lockout, quarantine, session revocation and Owner exemption tests passed. Flask/browser integration not tested.


Test rotation locally: wrong old/new code leaves old factor intact; cancel leaves it intact; success invalidates old factor and recovery codes; new factor works after logout. Runtime tests pending.

## V0.18.0 manual tests
Test light/dark login, MFA and replacement; opening and closing portfolios with unsaved edits; activation without checkbox; existing account acceptance; visitor browse without acceptance, like/request decline and accept; direct API rejection; new policy version reacceptance. Flask/browser integration not executed.

V0.19.5: Python and JS syntax checked; isolated XLSX parser tests passed. Flask/browser integration not run. Test owner and creator Add module, publish/private visibility, spreadsheet import, existing Gantt/BOM, and community opt-in.

V0.19.8.1.1: Python compilation passed. Runtime tests unavailable (Flask not installed). Test fallback disabled/enabled, incorrect password, correct password then mandatory MFA, and private route with fallback off before deploying.

## V0.19.9
Run `.\.venv\Scripts\python.exe -m unittest -v security_tests` in a fresh local process. Tests use synthetic sessions and a temporary database; they do not prove the real password/TOTP flow. Manually test private portal, fallback, MFA enrolment/login, re-verification, logout, and staff access before deploying. Python compilation passed; runtime tests not executed.

### Release policy review
For each release compare changes to data collection, account access, billing and integrations with the platform disclosures and the providers’ published terms. Record the reviewed release in `portfolio_hub/features/policies.py` and update its policy review note. Bump the relevant consent version when disclosures materially change. The release regression test compares the recorded review against the newest changelog entry. YouTube’s existing revision monitor handles upstream changes between releases.
