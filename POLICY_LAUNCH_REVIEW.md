# Nexovia Hub policy launch review

Use this list to finish the operator disclosures and validate the payment and moderation workflows before enabling paid plans. The repository changes are a candidate for release review.

## Operator, privacy and schools

- Confirm the actual operator's legal identity, public business contact address and monitored legal and privacy contact. Add the applicable KvK and VAT details once they exist. Keep personal contact information out of public release drafts.
- Inventory actual processors and external recipients. Match each data category and purpose to its legal basis, recipients, retention period or criteria, and deletion workflow. Confirm Railway hosting and backup regions and the subprocessors involved. Resend publishes its US storage and transfer terms. Confirm the actual Stripe products and roles. Document each applicable transfer mechanism and how users can obtain a copy of the relevant safeguards.
- Confirm whether Nexovia Hub is controller or processor for each school workflow. Review school contracts, child data, teacher access, retention and deletion with a qualified reviewer before accepting real student records.
- Exercise access, correction, export and deletion requests end to end using disposable accounts. Confirm how backups, security logs and reported chats are handled.

## Notices and moderation

- From a signed-out browser, submit an illegal-content notice with the exact URL and explanation. Check the receipt and locate the notice in the private owner support queue.
- Designate a monitored reviewer. Record the decision, send it and available redress options to the reporter where applicable, and tell affected users the specific reasons and challenge route where required. Keep notice contact details private. The form records receipt; decision notices are currently manual.
- Verify which Digital Services Act duties apply to the service, including points of contact, reasons for restrictions and any applicable complaint and transparency duties. The form alone does not implement all duties.
- Evaluate a machine-readable text-and-data-mining reservation for material whose rights holder authorizes it. The policy language does not technically block scraping or override statutory exceptions.

## Paid plans

- Keep checkout disabled until operator disclosures, pricing and tax configuration, cancellation and withdrawal workflows are checked. Test with Stripe test fixtures and verify the actual returned hosted URL shapes against Stripe prior to enabling live checkout.
- Review the point at which the contract is concluded. Verify total price, renewal and cancellation disclosure, optional express immediate-start request, confirmation on a durable medium, and the statutory withdrawal mechanism. The 48-hour voluntary refund window is separate.
- A customer can leave checkout without ordering. This build offers immediate activation on confirmed payment. It does not schedule an order to begin after the withdrawal period.
- Run a withdrawal drill covering cancellation of future charges, the appropriate refund and timestamped confirmation. Confirm the model withdrawal form and statutory timing. Do not charge a proportionate amount unless the service, requested start and disclosures justify it under applicable law.

## Primary references

- [GDPR, including Article 13](https://eur-lex.europa.eu/eli/reg/2016/679)
- [Digital Services Act, including Articles 16 and 17](https://eur-lex.europa.eu/eli/reg/2022/2065)
- [Copyright Directive, Article 4](https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX%3A32019L0790)
- [ACM consumer withdrawal guidance](https://www.acm.nl/nl/verkoop-aan-consumenten/klantenservice/bedenktijd)
- [Rome I, Article 6](https://eur-lex.europa.eu/legal-content/EN/ALL/?uri=celex%3A32008R0593)

## US copyright procedure

Before relying on section 512, designate and register an agent, publish the matching agent contact details alongside the reporting form, and keep both current. Route incoming notices to the agent. Rehearse prompt removal, uploader notification, forwarding a valid counter-notice and tracking the 10–14 US business-day reinstatement window and any court filing. Apply the repeat-infringer policy consistently and accommodate qualifying standard technical measures. The form records reports for manual review. See the [US Copyright Office procedure](https://www.copyright.gov/512/) and [agent directory](https://www.copyright.gov/dmca-directory/).


## GDPR operations before public launch

Confirm the controller name and working privacy contact. Document purposes, lawful bases, recipients, processors, international transfers and real retention periods for accounts, logs, proofs and backups. Test an access and deletion request with dummy data. Assign someone to monitor the private queue and track the standard one-month response deadline. Decide when a breach requires notification to the authority within 72 hours of awareness and when a high risk requires notifying affected people without undue delay. Record breaches and decisions. See the [Dutch Data Protection Authority reporting guidance](https://autoriteitpersoonsgegevens.nl/themas/beveiliging/datalekken/zo-meldt-u-een-datalek).

## Illegal content and backup erasure

- For open reports marked immediate threat or child safety, restrict access promptly when warranted and use the relevant emergency or specialist reporting route. Record a minimal reference, the decision and the time. Do not copy suspected child sexual abuse material into tickets, email, personal devices or backups. Assess the DSA Article 18 reporting duty for suspected criminal offences threatening life or safety.
- Give accurate acknowledgements and decisions. Where required, tell the affected uploader why access was restricted, whether a tool helped detect it, and how to challenge the decision. For grey areas, restrict access proportionately, consult qualified help and review again. Use malware, OCR and other automated checks as signals for human review.
- Keep the latest owner-only erasure register in encrypted independent storage. Export an updated copy after confirmed erasures and before any recovery. It contains internal account IDs, dates and account types. Treat them as pseudonymous personal data. Restrict access and retire entries once all affected recovery points have expired, subject to legal retention duties.
- Restore database snapshots privately, replay the latest erasure register, then verify that erased accounts cannot sign in, deleted pages stay inaccessible and personal media is excluded before reconnecting storage. The replay removes account data from the new portable copy. Never put a raw Railway volume snapshot or native PostgreSQL dump directly into service. A historical archive, bucket replica, downloaded backup or restore marker missing from the register needs separate handling. Do not claim physical erasure until all applicable copies have expired or been removed and the outcome is documented.
- Inventory and document actual retention for Railway volume backups, PostgreSQL exports, bucket copies and local files. Limit stored snapshots to the documented recovery window, restrict restores, and require an isolated restore drill. Keep records needed for a specific legal duty or claim only as long as that purpose requires.

Corroborated urgent reports from independently email-verified, established accounts can pause public access. Anonymous reports still enter the urgent review queue. Review the content and case promptly. If abuse is confirmed, use Restore and protect against report abuse and record a reason. Any saved content edit ends this protection and opens a fresh review. Check that the release resolves only the corresponding temporary account hold.
