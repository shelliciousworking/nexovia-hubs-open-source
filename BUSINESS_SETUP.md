# Nexovia business and payment setup

## Registration for a Netherlands-based business

- Confirm your legal form and registration with KVK. If you are under 18, arrange parent or guardian permission or ask KVK whether limited legal capacity applies. Stripe separately requires a legal guardian to own the Stripe account before an under-18 user can accept payments or receive payouts.
- Publish the verified legal business name, trade name, required contact and address details, KVK number and VAT ID where applicable. Ask KVK about shielding a home address before publishing one. Enter bank payout details in Stripe.
- Confirm with an accountant how to record voluntary support, subscription income, Stripe fees, chargebacks and VAT. Keep Stripe statements and reconciled receipts.
- Before enabling paid subscriptions, review statutory withdrawal and cancellation requirements with a Dutch adviser. In particular, check the required online withdrawal function where applicable and publish understandable renewal, cancellation, pricing and privacy details. Nexovia's 48-hour request period is an additional service policy. Statutory rights take precedence.
- Ask Stripe to confirm that your one-time voluntary support arrangement is allowed. Disclose that Nexovia is a paid platform where applicable and avoid implying that support is a tax-deductible charitable donation.

Sources include [KVK registration for minors](https://www.kvk.nl/en/registration/registering-a-business-as-a-minor/), [Dutch online business rules](https://business.gov.nl/starting-your-business/starting-situations/step-by-step-plan-for-starting-an-online-business/), [business disclosure requirements](https://business.gov.nl/regulations/rules-business-correspondence/), [Stripe age rules](https://support.stripe.com/questions/age-requirement-to-create-a-stripe-account) and [Stripe tip and donation requirements](https://support.stripe.com/questions/requirements-for-accepting-tips-or-donations).

## Payment launch on or after June 1, 2027

Register or prepare the business before launch with the consent or legal capacity required in your jurisdiction. The site holds public checkout until a recently verified owner publishes it once, on or after June 1, 2027, Amsterdam time. Leave it closed until Stripe onboarding, tax setup, business disclosures, cancellation and withdrawal handling, and receipt delivery are confirmed. If payment access must be suspended later, set `PAYMENTS_PAUSED=1` in Railway. This stops Nexovia from starting new checkouts; expire any already issued sessions in Stripe separately.

Configure a restricted live Stripe key for creating and retrieving Checkout Sessions as `STRIPE_CHECKOUT_API_KEY`; keep `STRIPE_WEBHOOK_SECRET` separate. Enable Stripe Tax with the registrations that apply to your business. Plan checkout opens monthly Stripe subscriptions. Set `STRIPE_MONTHLY_PRICE_BASIC`, `STRIPE_MONTHLY_PRICE_PRO`, `STRIPE_MONTHLY_PRICE_CREATOR`, `STRIPE_MONTHLY_PRICE_BUSINESS` and `STRIPE_MONTHLY_PRICE_WORLD` to active fixed EUR Stripe monthly Prices with tax-inclusive behavior and amounts matching the corresponding Nexovia plans. Set `STRIPE_BILLING_PORTAL_CONFIGURATION` to a Stripe portal configuration that allows payment updates and cancellation at period end. Keep subscription plan changes disabled in the portal until Nexovia supports switching active subscriptions. Subscribe the signed webhook to `invoice.paid` and `customer.subscription.deleted` in addition to the existing checkout events. The restricted key also needs access to read Prices and create billing portal sessions. Existing prepaid access runs to its stated end. Deactivate any older shared plan Payment Links directly in Stripe so nobody can use an old URL to buy a duplicate plan. Plan prices are inclusive of applicable taxes. Run an end-to-end test in a separate Stripe test environment before publication. Do not share API keys, payout details or personal identity documents through support.

## Production PostgreSQL and recovery

Nexovia Hub uses Railway's private PostgreSQL 18 service. The production web service sets `NEXOVIA_DB_BACKEND=postgres` and reads `DATABASE_URL` from Railway. Its application role can read and write the `nexovia` schema. Schema changes use a separate administrative session. Keep the service URL and passwords in Railway. Local development defaults to SQLite.

During the December 18 cutover, the maintenance service stopped application and worker writes. The final import checked all 1,239 records from 169 existing SQLite tables. An owner-format snapshot was then restored into an isolated PostgreSQL schema. It retained 1,186 records across the 184 tables defined in this release. The portable backup deliberately omits transient sessions and designated credentials. Media files are recovered separately from the web volume and bucket.

The original SQLite database and the on-volume cutover snapshot were removed after the owner confirmed a fresh backup. Use current encrypted owner backups for database recovery. The web volume and bucket still hold media.

### Rehearse a restore

1. Unpack a trusted owner backup into a private directory with the offline recovery utility. Verify media separately with `backup_inventory.py`.
2. Point libpq's `PG*` connection settings at an isolated UTF-8 test database. Install the packages from `ops/postgres/requirements.txt`.
3. Run `python -m ops.postgres_import PATH_TO_SNAPSHOT`. This creates a fresh schema in one transaction, copies and verifies each table, then rolls back. To retain a verified test copy, specify `--apply --schema nexovia_rehearsal`. Existing schemas are protected against replacement.
4. Run `python -m ops.postgres_import_tests` against a disposable test database from the application environment. Exercise sign-in, concurrent enrollment, billing receipt handling and recovery before routing traffic to a restored instance.

## Moving to your own .com domain

1. Register the domain with a registrar. Choose one canonical hostname, such as nexovia.example.com or the apex you own.
2. In Railway, add the hostname under Service Settings → Networking → Public Networking. Copy both the CNAME and TXT records Railway provides into your DNS provider. For an apex, use its CNAME flattening or equivalent where required. Wait for Railway to issue the HTTPS certificate before changing app configuration. [Railway domain setup](https://docs.railway.com/networking/domains/working-with-domains)
3. Add the new OAuth callbacks in each provider dashboard. GitHub uses /github/callback. Twitch, LinkedIn and Discord use /external/PROVIDER/callback. YouTube, if resumed, uses /youtube-analytics/callback and its own configured redirect URI. Add the new Stripe endpoint at /stripe/webhook and use its signing secret. Keep the existing hostname and endpoint reachable while pending requests drain. [Stripe webhooks](https://docs.stripe.com/webhooks)
4. Register the new callbacks in each provider dashboard before cutting over. For Nexovia Hub use `nexoviahubs.com`. In Railway set PUBLIC_DOMAIN to the canonical hostname only, without https:// or a path. This updates SEO URLs, Stripe checkout returns and supported OAuth callbacks. Use the same private owner-login path on the new host. Sign in again on the new host because logins use host-specific cookies.
5. Update Resend when changing your sender address. Verify its sending domain using the DNS records Resend provides and set RESEND_FROM to an address on that verified domain. Check owner 2FA, password recovery, public links and a provider test checkout before redirecting the old domain. [Resend domain setup](https://resend.com/docs/dashboard/domains/introduction)

## Provider review before opening payments

Railway’s Acceptable Use Policy prohibits fraud and other abuse. It does not impose a blanket ban on ordinary hosted Stripe checkout. Nexovia plan payments go to Nexovia through Stripe-hosted checkout. Creator transactions stay between their participants. Review the actual live business model, moderation practices and descriptions with providers before publishing checkout. [Railway Acceptable Use Policy](https://railway.com/legal/acceptable-use) [Stripe restricted businesses](https://stripe.com/legal/restricted-businesses)

Stripe currently limits donations to a specific charitable purpose and tips to goods or services provided. Leave STRIPE_DONATION_APPROVED unset unless Stripe confirms Nexovia’s particular one-time support model in writing. If Stripe confirms eligibility, set it to 1 after the approved setup is in place. The existing launch and owner-publication checks still apply. [Stripe requirements for tips and donations](https://support.stripe.com/questions/requirements-for-accepting-tips-or-donations)

Review the age confirmation and guardian consent process with a privacy adviser before relying on it. Use a proportionate external process and keep identity documents and dates of birth out of Nexovia. Nexovia stores the access decision and guardian relationship. [EDPB guidance on age assurance](https://www.edpb.europa.eu/our-work-tools/our-documents/statements/statement-12025-age-assurance_en)

## Discord community and account linking

Create an application in the [Discord Developer Portal](https://discord.com/developers/applications). In OAuth2 add https://nexoviahubs.com/external/discord/callback, or use your configured canonical hostname. In Railway set DISCORD_CLIENT_ID and DISCORD_CLIENT_SECRET from that application. Then test the Discord card in Manage External Apps with a separate Nexovia account. Discord identity linking uses the identify scope and does not request access to messages or Discord servers. [Discord OAuth guide](https://docs.discord.com/developers/topics/oauth2)

When the community is ready, set DISCORD_SUPPORT_INVITE to its public Discord invite URL. The About page will show the invite. A private ticket bot is a separate Discord server setup. Configure staff-only channels and permissions in Discord before accepting tickets there, and keep sensitive account and payment information in the website's support tools.

## Preparing a private investor introduction

Lead with one use case a first group already values. For example, invite-only creative or school teams can publish their work and connect tools they already use from one workspace. Show the Nexovia tour and offer a short demo. Use genuine pilot numbers, such as activated accounts, published portfolios, weekly repeat users, or school interviews. Label projections separately.

Prepare a short deck or one-page brief with the problem, first customer group, evidence of demand, proposed business model, and a twelve-month spending plan. Describe how funding would support hosting, accessibility, moderation, onboarding and integrations, and which milestone you would aim to reach. Keep expansion into native streaming as a longer-term option contingent on demand and capacity. Future discounts for returning customers should be explained as a product goal until checkout supports them.

Start with a private introduction through KVK, a founder network, or a business-angel group. Ask for feedback and a short meeting. Separate sponsorship conversations, which concern visibility or another agreed benefit, from investment discussions, which may involve equity or repayment. Before taking money, signing, or publicly promoting investment terms, talk to a Dutch business adviser about your company structure, age and signing authority, and the rules that apply to the proposed offer. [Finding an investor through KVK](https://www.kvk.nl/en/finance/finding-an-investor/) [KVK for founders under 18](https://www.kvk.nl/en/starting/starting-a-business-as-a-minor-a-checklist/)

## Reviewing school applications and catalogue safety

New school enquiries arrive under the School application subject in the private support inbox. Verify the institution and representative through independently obtained contact information before issuing an invitation. Keep student records out of the application process. Agree on access, privacy duties, retention, and safeguards with an institution before a real classroom rollout.

The Sales Catalogue lets participants advertise goods and contact each other. It leaves payments, delivery, returns and transaction disputes with the parties and their independent providers. Review the actual workflow and seller disclosures with a Dutch adviser before widening access. Platform and seller obligations depend on how the service operates. [Dutch online sales guidance](https://business.gov.nl/regulations/long-distance-sales-and-purchases/) [Digital Services Act guidance](https://business.gov.nl/regulations/digital-services-act/)

## School pilots

Use **Server management → School setup** after independently verifying the institution and its authorized representative. Agree the shared storage allowance, setup and import scope, pricing, support coverage and exit/export process in writing. The owner provisions the private workspace and gives the administrator the staff activation address. Staff verify their registered email before choosing a password and again when signing in. Test email delivery with a school-controlled test address.

Before importing live pupil records, agree who controls each use of the data, the processor agreement where applicable, subprocessors, retention and deletion (including backups), incident contacts, access/correction requests and the school’s risk assessment. Rehearse a backup restore and access termination using synthetic data. Review liability and insurance with the school’s adviser. The public admissions prospectus and private learning workspace have separate audiences. The prospectus should contain only institution-approved marketing text. Source: [Dutch data protection authority, education and personal data](https://autoriteitpersoonsgegevens.nl/nl/themas/onderwijs/gebruik-van-persoonsgegevens-het-onderwijs).

For verified students set `STRIPE_MONTHLY_PRICE_STUDENT_PRO` to a separate inclusive EUR monthly Pro price of €15.99. The owner confirms student status in Account & plans after verification. The rate applies at the start of a new subscription. Existing subscriptions retain the price agreed at checkout.
