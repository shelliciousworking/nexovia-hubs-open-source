from .reader_protection import PUBLIC_ACCOUNT_LIMIT
from .browser_preferences import browser_choice, clear_hint, save_hint, set_browser_choice
"""Versioned platform policies, acceptance and integration disclosures."""
import hmac
import re
import time
from contextlib import closing
from urllib.parse import urlencode
from flask import Blueprint, abort, current_app, g, jsonify, redirect, render_template, request, session
from itsdangerous import BadData, URLSafeTimedSerializer
from portfolio_hub.web.origin import public_origin


POLICY_VERSION='2026-12-20-v49'
VISITOR_POLICY_COOKIE='ph_platform_policy'
VISITOR_POLICY_AGE=180*24*60*60
POLICY_SECTIONS=[
('Email confirmation at sign-in','Eligible accounts can request a short-lived sign-in code at their verified address. We use a browser session, protected code checks and request times to limit unwanted messages. Codes expire after ten minutes. Requests count for up to a day and the email limit resets after a completed sign-in. Email confirmation alone does not grant account access.'),
('Optional passkeys','Before registering a passkey, regular users must complete a username and password sign-in and continue past a short security notice. We remember completion on the account until account deletion. Regular accounts without two-factor authentication can register a passkey using their current password, then sign in with a username and passkey. Changing the password or enabling two-factor authentication requires setting up the passkey again. Owners and creators with an authenticator can use a passkey at the second sign-in step. Schools can use one instead of a password at sign-in. Required email checks still apply. The device or passkey provider manages the private key. We store a public credential, a random account handle and verification data to check sign-ins. We do not receive your fingerprint, face scan or device PIN. You can remove or replace a registered passkey. The site owner can manage up to three passkeys separately. Removing it here does not delete the copy on your device.'),
('File safety and service monitoring','We use file checks to reduce risks. A file that passes a check can still be harmful. Our optional malware scanner is in testing and is not active on the live site. The optional offline tool encrypts text before upload. We can check the package format but cannot inspect its contents or recover your offline keys. Keep a separate backup and receipt. The usual vault retention and access rules still apply. School administrators can download or hide a file for their school with a separate five-minute email code. A confirmed removal request hides a vault record and blocks downloads. Hidden records remain encrypted and count towards storage pending review. We review applicable retention obligations and written authorisation before manual erasure. An active hold blocks erasure through its recorded date. Expiry does not automatically erase the file. Contact support to exercise your privacy rights. This procedure does not limit those rights. Erasing the live file does not erase downloaded copies or immediately clear existing backups. We count successful vault uploads, download responses and their sizes to monitor service use. These totals do not include file contents, names or account identifiers.'),
('Personal data copies','Eligible individual creators can request a copy in Account & security. The download requires identity checks and a waiting period. Keep the ZIP private. School records, other people’s private data, passwords and confidential records are excluded. Use a privacy request for additional information or if you cannot use the download. Closing a school workspace requires manual confirmation by official email and phone.'),
('File privacy','We rebuild new portfolio photos to remove embedded metadata. Check the visible content and remove sensitive information before uploading. Other formats and earlier uploads may still contain metadata. Deleting a project schedules unused files for cleanup. Published copies, shared work and recoverable items can keep a file in use. Backup retention is separate.'),
('Confidential records','School administrators may store authorised confidential text files separately from class work. Current administrators at the same institution can request access. Students and teachers cannot open this area. The platform owner has a separate space for operational records and source files. We use verified email to confirm sensitive actions. Security notifications to the site owner exclude file contents. Temporary confirmation data expires within 20 minutes. An access restriction can last one hour. Records remain until an authorised administrator removes them or the agreed institutional retention period ends. Backup copies expire on the backup schedule. Keep downloads secure and do not upload unnecessary personal data.'),
('Using Nexovia Hub','Anyone may browse published portfolios and public creator profiles without an account. We issue creator accounts by invitation and moderate their use. Some interactions require acceptance of these terms. Use the service lawfully and respect other people. If you are under the age required to agree to these terms in your country, involve a parent or guardian.'),
('Creator sign-in','Activate your invitation before connecting a sign-in provider. Google and GitHub sign-in are optional and require prior linking. Nexovia Hub continues to check your account access and any applicable two-factor requirements. You can keep using your Nexovia password. Owner and school sign-in use separate processes.'),
('School and institution applications','We collect an institution’s official name and website, the representative’s role and work email, and an optional introduction. The owner or an authorized website manager privately reviews the application and may approve a school workspace. An application does not grant account access or establish a verified school relationship. Do not include student records.'),
('Storage availability','Storage is allocated within the configured capacity of the service. We may stop adding new allocations when capacity is committed. A storage emergency can temporarily pause uploads and messages while existing content is preserved. Changes to storage capacity require additional owner verification.'),
('Private school workspaces','Approved institutions arrange their service, pooled storage, import assistance, retention and data-handling terms separately. School staff use registered email verification. Student invitations must be shared privately. Each enrolled student has a separate account. Teachers assigned to a class and school administrators can manage coursework, grades and class chat. A founding school administrator can give an activated teacher administrator access across that school after an email confirmation. Schools can set file and class storage limits. Video submissions require permission on the assignment. Text drafts stay in the browser tab until submitted. Submitted answers and documents are stored for the school. A separate public prospectus can list study paths. An applicant explicitly shares their name and verified email with the receiving school. Contact your school for help with records, corrections or access.'),
('Creator applications', 'We verify your contact email before your application goes to private review. We use your introduction and any work link you submit to review your request. If approved, we send a time-limited, one-use invitation to that address. The application details stay outside public profiles and discovery.'),
('Report and proof retention', 'We use your report to investigate and respond. Ordinary support and bug reports are removed when closed unless you ask us to keep them. Some safety, legal or validation records may need to be kept as text. Certificate files are processed as text for review and the submitted text is removed after the decision. Uploaded review evidence is removed after the decision or when the request expires. Limited review metadata may be retained for accountability. Leave addresses and other personal data out of evidence. Website feedback sent privately stays private. An approved public review displays the rating and text you chose to share. If you have verified adult status and a public profile, you can choose to display your public name, your public role and badges, or both. These labels give readers context about your account. Search engines may index published reviews. You can withdraw a review from Nexovia Hub. Existing backups expire according to their backup retention schedule.'),
('Complaints and disputes', 'Contact the operator of this installation about a service or privacy concern so they can investigate. These terms preserve your rights to a regulator, court, or other remedy available under applicable law.'),
('Service response times', 'We prioritize user trust and support. We may pause or limit features while we investigate a problem or improve protections. Manual reviews can take longer during busy periods. This does not change your statutory rights or the period in which you can send a request.'),
('Provider security holds', 'A confirmed incident from a trusted source can cause Nexovia Hub to suspend that integration and label it Hacked. Check the provider for account recovery or revoked access. Nexovia Hub restores the service after review.'),
('Public browsing accounts', f'Public browsing account registration is paused during the invite-only preview. When the separate browsing test is available, it admits up to {PUBLIC_ACCOUNT_LIMIT} email-verified browsing accounts. We use your email to activate your account and keep your Discover interests with it. Browsing accounts can save a text profile and opt into public search. Search shows the chosen name, headline, bio and professions. Display names can change twice per rolling 14 days. The owner can restrict or revoke access, rotate credentials or delete an account. Browsing accounts include one text-only portfolio and have no upload storage. Only versions approved by moderation can appear on Discover. Optional authenticator protection is available. Sign-in protection uses limited-lived browser identifiers and network-based rate limits.'),
('Optional GitHub sign-in', 'Invited creators may choose GitHub to sign in after linking their account. We check the GitHub account ID, your sign-in access key and whether your Nexovia access is still active. We do not request your GitHub email or access to private repositories for sign-in. You can turn it off under Account & security and continue using your Nexovia password. Deleting your account removes this sign-in setting.'),
('Accounts and security','Keep credentials, activation keys and recovery codes private. Do not impersonate others, access accounts without permission, evade restrictions or interfere with the service. We use safeguards to reduce risk. They cannot guarantee account or content safety, prevent all scams or keep the service continuously available. An account may still be compromised, including through phishing or reused passwords. Use a unique password and enable two-factor authentication where available. Report suspicious activity promptly through Contact us or report. Never include your password, activation key or recovery codes. We investigate suspected personal data breaches and notify the competent authority and affected people when the law requires it.'),
('Content and intellectual property','You retain ownership of your work. Only upload or share material you have permission to use. You allow the service to store and display your content according to your selected visibility settings. Public content may be viewed and copied by others; do not publish confidential or personal information without permission.'),
('Automated collection and AI training','Do not use automated tools to harvest personal data, bulk-copy portfolios, or collect or use Nexovia Hub content for AI training. Nexovia Hub reserves text and data mining rights for works it controls, and signals the reservation for hosted content on behalf of rights holders who publish it here. Mandatory legal exceptions remain available. Public visibility alone does not grant permission to reuse a work. Nexovia Hub does not train its own AI models on user submissions. File safety checks and text extraction for moderation are separate from model training.'),
('Illegal content and copyright notices','Use the Report illegal content form at /report-illegal-content. Give the exact location and explain why the content is illegal. For copyright, identify the original work and your authority to act. We review notices and may restrict or remove content. Corroborated urgent reports can temporarily block public access and freeze a personal creator account while we review. You can appeal an account restriction through the sign-in page. If staff restore a portfolio after abusive reports, protection against automatic report-based holds applies to that version. Editing ends the protection and returns the portfolio to review. When required, we give the affected user the reason for the decision and information on how to challenge it. If you provide a contact email, we can contact you about the outcome.'),
('Content regulation','The Content Rules in the policy overview at /policies#content form part of these terms. They apply to portfolio content, links and interactions. They explain prohibited material, how to report concerns, and how to ask for a decision to be reviewed.'),
('Supervised group sharing','An instance may offer adult-supervised sharing for one group portfolio. The accepted adult moderator can review recent group messages and approve a minimal title-and-summary view. Read-only links can be forwarded. Public sharing may be copied or indexed. A group is not isolated from the rest of the instance, and this feature cannot guarantee safety. Instance operators are responsible for permissions, privacy, moderation, retention and recovery.'),
('Community conduct','Harassment, threats, discrimination, sexual exploitation, scams, spam, malicious files and unlawful content are prohibited. Do not share another person’s private information without permission. Report concerning content using the available reporting tools.'),
('Chat pace and repetition','Chat may block a message when a word or phrase is repeated too often in the same conversation. Repeated attempts to send during a cooldown can temporarily pause your ability to send messages.'),
('Adult and minor contact','A minor must explicitly accept a friend request from a self-declared, labeled or verified adult. Mixed-age private chats are disabled. Students and teachers use the separate school workspace for supervised class conversations. Remove a friend or block them to end the connection. Send a reason when reporting an account.'),
('User Safety','Respect blocks and other people’s boundaries. Share contact codes only with people you know, and use your friend request preferences to control who can reach you. Keep addresses, passwords and recovery codes out of profiles, chats and requests. Use the reporting tools for harassment, scams or unsafe contact. Safeguards reduce risk and cannot prevent every incident. Authorized moderators may review reports and related material.'),
('Moderation and recovery','The administrator may restrict accounts or remove content to protect users and the service. Suspected compromised accounts may be quarantined. An unresolved verified-email recovery is due for human review after 30 days. Deletion is a separate moderation decision. If we schedule a confirmed corrupted account for closure, contact the administrator promptly to request review. Keep independent backups of your work.'),
('Privacy notice','Account setup asks for your private birthday. You can update or remove it in Age & guardian settings. An under-18 date sets minor status. Removing it preserves existing safeguards. Birthdays are stored encrypted. Signed-in social accounts can search creator display names and account IDs and see an age label in friend-request screens. Birthday-based labels update when you turn 18. Verified adult status requires independent confirmation. Your birthday, review details and guardian ID remain private. If you invite a parent or guardian, we use their separate email address to send the invitation and short-lived sign-in codes. Their access is limited to parental controls, including pausing new contact or publishing and making your shared portfolios private. They do not get your sign-in, private messages or drafts. The service stores account identifiers, password hashes, encrypted authenticator secrets, profile and portfolio content, messages, permissions, security events and usage records as needed to operate and protect the platform. Visitor interactions may use a session identifier. Uploaded media may be stored separately from the database. Public visibility settings determine what is shown to visitors. Private data is not intended for public display.'),
('Professional verification data','Professional labels are optional. If you choose Other, enter a job title and leave out names, contact details and other personal data. We show your profession and review status when you choose to share them. You can hide them at any time. Staff use proof excerpts only to assess your request. We clear the excerpt when the review is decided and retain a limited review history for accountability and abuse prevention. Use the privacy request form for questions about that review history.'),
('Retention and rights','Eligible signed-in creators can schedule deletion at /account-deletion by confirming a code sent to their verified email. They can cancel for 24 hours. Eligible inactive creator accounts are closed after three years without signing in and after two email reminders. Shared team work may remain with the team. Files queued for removal and older backups are handled separately. We keep a minimal erasure record to prevent restoration of closed accounts. Some records are kept for legal obligations or open disputes. See the Data retention guide for durations and exceptions. Use the privacy request form to ask for access, correction or deletion, including when you cannot sign in.'),
('Integration disclosures', 'Connected identities appear in your private profile view. You can copy selected identities into a private portfolio module and change that module’s visibility. Disconnecting removes the connection record; previously imported text stays in the module until you remove it. Available integrations depend on the instance configuration. Connected services have separate terms and privacy notices in Integration policies. Optional Google sign-in has its own disclosure in the Privacy Policy. Review which integrations are enabled before connecting an account.'),
('Content preferences', 'Content preferences are private settings used to narrow discovery and check publishing eligibility. You can change them at any time. Public portfolios show a content identity inferred from the template or chosen by the author. A mismatch can pause publishing until the author corrects the identity or draft.'),
('Availability and changes','Features, access, support, retention and availability depend on the configuration and operator of each installation. This open-source software is not a centrally operated hosted service. Interruptions or data loss are possible; keep independent backups of your work. Material changes to these terms require renewed acceptance. These terms do not limit rights that cannot lawfully be waived.'),
('Eligibility and minors', 'Use an account only if eligible under applicable law. Where parental authorization is required, obtain it before registering or sharing work. Do not solicit private information from minors or arrange unsafe contact. Accounts may declare they are under 18 and ask for guardian controls. An 18+ review may be requested for personal, school or work use. Adult access requires independent confirmation outside Nexovia Hub, including when a school is involved. Keep identity documents out of Nexovia Hub. Confirmed age misrepresentation may result in an account ban. Contact support to appeal.'),
('Account responsibility', 'Use accurate account information, maintain secure credentials and notify the operator of unauthorized access. Do not sell accounts, share access keys or bypass account limits.'),
('Acceptable use', 'Do not automate spam, manipulate likes or reports, scrape personal information, distribute malware, circumvent access controls or intentionally disrupt availability. Authorized testing requires prior permission.'),
('Content standards', 'Sensitive means permitted but potentially distressing material such as injury reporting. Only verified adult members may view it. Sexual content is banned. Team badges never grant adult access. Mentor invitations are for the named verified adult mentor only. Sharing one with a minor or using it to bypass editing permissions violates these rules and may lead to suspension or removal. Do not publish unlawful, exploitative, threatening, discriminatory, fraudulent or privacy-invasive material. Pornography and sexually suggestive material are prohibited throughout Nexovia Hub. Permitted distressing content must carry a warning and be submitted through the sensitive posts area. Only independently confirmed adults can submit or view those posts, and a moderator reviews them before they appear. Do not impersonate a creator or misrepresent authorship, qualifications or affiliation.'),
('International copyright and US DMCA', 'Anyone can report copyright infringement at /report-illegal-content. For a local-law report, tell us which country and law are relevant. The US DMCA procedure applies to US copyright claims. On a compliant notice we act promptly to disable access or remove the identified material and notify the uploader. The uploader can submit a signed counter-notice through the same page. We forward a valid counter-notice to the claimant and restore access 10 to 14 business days after receipt unless our designated agent receives notice that the claimant has filed a court action seeking to restrain the alleged infringement. Knowingly making a material misrepresentation can result in liability. We terminate accounts of repeat copyright infringers in appropriate circumstances.'),
('Copyright and licenses', 'Obtain permission for books, manga, storyboards, film clips, design assets, music, code and other works you upload or share. Credits identify contributors but do not grant publication rights. The service receives only the permissions needed to host, process and display your content as configured. Report suspected infringement with sufficient information for review.'),
('Portfolio visibility', 'Public and link-only material may be copied by recipients. A link is not a confidentiality agreement. Do not upload trade secrets or sensitive personal data without authorization.'),
('Teams and permissions', 'Team owners manage membership and assigned access. A Creator Admin can give an existing member Team Admin permissions while retaining ownership. Respect project permissions and confidentiality. Ownership transfers do not automatically transfer copyright or contractual obligations.'),
('Account deletion notices','When we close an account, we send the reason to its verified email address when one is available. If moderation found a policy violation, the notice explains that decision and how to ask support for a review. Routine closures and expired security recovery periods have their own reasons. We may keep the destination address in a delivery queue for up to seven days to retry failed messages.'),
('Public repository downloads', 'Nexovia Hub links to public GitHub source archives. GitHub serves the files. Nexovia Hub does not scan or certify them. You decide what to download or run. To the extent allowed by law, Nexovia Hub is not responsible for harm caused by third-party files you choose to download or run. Report a harmful link through Contact us or report. Your statutory rights still apply.'),
('Twitch, LinkedIn and Discord connections', 'With separate consent, Nexovia Hub reads your provider account ID and account name and stores them with the agreement date. Nexovia Hub discards the provider token after the identity lookup. Disconnect in Manage External Apps to remove the saved identity. These connections are optional and do not give Nexovia Hub permission to post as you.'),
('GitHub account connections', 'With your separate agreement, GitHub confirms your public ID and login. Nexovia Hub stores these with the agreement date and discards the access token after verification. Manage External Apps lets you disconnect and delete this association. You can revoke the provider authorization in GitHub settings. Code samples are published as text and can be copied by viewers. Remove credentials and personal information before publishing.'),
('Third-party services', 'The operator of this instance is responsible for its configuration and operation. External providers control their own accounts, content, availability and support. Contact the provider about an issue within its service. Your statutory rights continue to apply.'),
('Professional profiles','Choose whether a profession and its review status appear publicly. Older labels stay hidden until you agree to share them. You can hide a label at any time. To request a check, send a work reference or a short TXT or DOCX document. Leave out identity papers and private client details. We keep only the extracted text for the review and clear it from the live review record when staff decide. A backup made during review can still contain that text. Staff keep the account, profession, submission and decision dates, reviewer and outcome to handle repeated requests and complaints. Submitted requests cannot be withdrawn or erased from the review form. You can submit once every 24 hours across all professions. Contact support for privacy requests.'),
('Books, media and design work', 'Book modules let you share a full work publicly, restrict full pages to signed-in accounts, or keep the full work in your workspace and publish selected sample pages. A private module is omitted from publication. Choose your preview pages before publishing. Viewers may keep copies of pages and media they can access. Film previews, credits, timestamp markers, design studies and creator website links have the visibility of their published module. External websites are responsible for their own services.'),
('Chat edits', 'You can edit your own message once while you still have access to the conversation. Other participants can see that it was edited. Reports submitted before an edit retain the text captured when they were filed.'),
('External links and integrations', 'Portfolio and project links may take you to another service. The Multiplatform policies page describes available integrations and their separate permissions. When YouTube features are enabled, they use YouTube API Services and are subject to YouTube’s Terms of Service. Loading a video connects your browser to YouTube. Connecting YouTube Analytics requires separate consent for read-only access. Nexovia Hub stores an encrypted refresh token for that connection. Reports are requested only while you are signed in and stay private. Disconnect in Manage External Apps to remove the connection and withdraw the YouTube agreement. Google sign-in for creator accounts gives no access to YouTube data.'),
('Contact information', 'Do not publish another person’s contact details without permission. Use external links responsibly and check the privacy practices of the destination.'),
('Messaging and safety', 'Respect boundaries and blocks. Do not send unsolicited advertising, coercive requests or requests for sensitive credentials. Report abuse. Authorized moderators may review reported material as necessary.'),
('Moderation fairness', 'Restrictions should be proportionate to the issue. Reports are not proof of wrongdoing. Users may contact the operator for review; do not retaliate against reporters or abuse reporting systems. Public content may be declined or removed for spam, abuse, unrelated material or private information.'),
('Credential protection', 'Sharing account keys or private credentials can expose other people. Some suspected exposures may be blocked or held for review. Repeated violations can restrict access. An appeal is available. Moderators receive the location and credential category with the value redacted.'),
('Storage and deletion', 'Storage limits may apply and are configured by the instance operator. File-size ceilings, available storage, safety checks, account overrides and hosting constraints also apply. School workspaces have their own upload rules. Keep independent copies. Deletion may be delayed by recovery periods, shared content, security investigations or backup retention. Do not assume deleting a public page removes copies held by others.'),
('Service changes', 'Features may change during beta. Material terms changes require renewed acceptance. If you decline, you may stop interacting and request assistance with your data.'),
('Optional Google sign-in', 'After activating an invited creator account, you can link Google by confirming your Nexovia password. Google sends an account identifier and email information. We store a hashed identifier to recognize the link and check Google’s response before signing you in. Nexovia Hub still checks your account access and any required two-factor verification. If Google can confirm control of the email address, we use it only to fill an empty private contact email. Your existing email stays in place. We discard Google sign-in tokens and request no access to Gmail, contacts, Drive or YouTube. Disconnecting in Account & security removes the sign-in link. A private contact email already saved stays on the account until you change it or delete the account. You can continue to use your Nexovia password.'),
('Privacy purposes and legal bases', 'Account and content processing supports service delivery; security and abuse prevention may rely on legitimate interests where applicable. Legal obligations may require retention. Optional processing requiring consent must be separately offered and withdrawal must be possible.'),
('Recipients and hosting', 'The instance operator selects and configures hosting, database, media storage and email providers. Those providers may process information under their own terms. Operators should identify the providers actually used, the information they receive and applicable transfer safeguards. Authorized instance staff and intended recipients may receive information as needed for the purposes described by the operator. Connected services are described in Integration policies.'),
('Cookies and sessions', 'Session cookies support login and security. Signed-in acceptance is recorded against your account. A signed preference cookie can remember the current terms on this browser for up to 180 days. Theme preferences support interface settings. Optional tracking requires its own consent where applicable.'),
('Privacy rights and complaints', 'Where GDPR applies, you can ask for access, correction, erasure, restriction or portability, or object where the law provides that right. You can withdraw consent for processing based on consent. Use the privacy request form at /privacy-request to exercise these rights, even if you no longer have an account. We may need to verify your identity. You can also lodge a complaint with the Dutch Autoriteit Persoonsgegevens or another competent supervisory authority.'),
('Liability and mandatory rights', 'These terms are governed by Dutch law. Consumers retain the mandatory protections of the law that would apply in the absence of that choice, including applicable protections in their country of habitual residence. You may bring a claim before any court competent under applicable law. Nothing here limits liability or other rights where the law prohibits such limits.'),
('Operator information', 'Each installation is independently operated. Contact its operator for account, moderation, availability and privacy questions. Project maintainers do not automatically operate, monitor or receive data from other people’s instances. Operators must review and adapt these notices to describe their deployment and legal obligations.'),
('Contact','Contact the website administrator through the contact channel provided by the operator. Do not send passwords, authenticator secrets or recovery codes in messages.')]
def policy_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS platform_policy_acceptance(kid TEXT NOT NULL,version TEXT NOT NULL,accepted REAL NOT NULL,PRIMARY KEY(kid,version))')
def policy_record(c,kid):
    policy_tables(c);c.execute('INSERT OR IGNORE INTO platform_policy_acceptance VALUES (?,?,?)',(kid,POLICY_VERSION,time.time()))
def policy_accepted(c,kid):
    if not kid:
        if session.get('platform_policy')==POLICY_VERSION:return True
        cookie=request.cookies.get(VISITOR_POLICY_COOKIE)
        if not cookie:return False
        try:
            return policy_cookie_signer().loads(cookie,max_age=VISITOR_POLICY_AGE)==POLICY_VERSION
        except BadData:
            return False
    policy_tables(c);return bool(c.execute('SELECT 1 FROM platform_policy_acceptance WHERE kid=? AND version=?',(kid,POLICY_VERSION)).fetchone())

def policy_cookie_signer():
    return URLSafeTimedSerializer(current_app.secret_key,salt='portfolio-hub-visitor-policies')

def remember_visitor_policy(response):
    session['platform_policy']=POLICY_VERSION
    response.set_cookie(VISITOR_POLICY_COOKIE,policy_cookie_signer().dumps(POLICY_VERSION),
                        max_age=VISITOR_POLICY_AGE,httponly=True,samesite='Lax',
                        secure=current_app.config['SESSION_COOKIE_SECURE'])
    return response

INTEGRATION_POLICIES=(
    {'key':'twitch','offers':'Share your public channel link in a portfolio or project. Your private streamer dashboard shows live viewers and recent replay views.','name':'Twitch','description':'Link your Twitch channel and open Stream performance to see live viewers and replay views for your ten latest public broadcast archives. Nexovia Hub saves your channel ID, login name and agreement date. Your personal access token is discarded after linking. Opening the dashboard fetches public metrics with an app token and reuses results for up to one minute. Disconnect to remove the link and close access to the dashboard.', 'terms':'https://www.twitch.tv/p/en/legal/terms-of-service/','privacy':'https://www.twitch.tv/p/en/legal/privacy-notice/'},
    {'key':'linkedin','offers':'Import your member name and available profile photo into a Professional profile draft. Choose which fields to copy before saving.','name':'LinkedIn','description':'Nexovia Hub saves your member ID, name, optional LinkedIn-hosted photo URL and agreement date. The token is discarded after linking. In a Professional profile draft you can copy your name or photo and decide when to publish. A displayed photo loads from LinkedIn. Disconnecting clears the saved connection and photo reference. Previously copied fields stay in your portfolio until you edit them.', 'terms':'https://www.linkedin.com/legal/user-agreement','privacy':'https://www.linkedin.com/legal/privacy-policy'},
    {'key':'discord','offers':'Preview your Discord display name and avatar, then choose which to use on your Nexovia Hub profile.','name':'Discord','description':'Link your Discord account identity. Nexovia Hub saves your Discord account ID, username, display name, custom avatar reference and agreement date. The access token is used once. You can apply the Discord display name or avatar to your profile separately. When shown, the avatar is loaded from Discord. Disconnecting clears the saved Discord connection and preview. An applied name or avatar stays on your Nexovia Hub profile until you edit it.', 'terms':'https://discord.com/terms','privacy':'https://discord.com/privacy'},
    {'key':'spotify','offers':'Share a Spotify profile link in your portfolio. Account linking is unavailable.','name':'Spotify','description':'Profile links are available. Account connection is unavailable.', 'terms':'https://www.spotify.com/legal/end-user-agreement/','privacy':'https://www.spotify.com/legal/privacy-policy/'},
    {'key':'github','offers':'Show a chosen public repository in a project or portfolio. Visitors can review the repository and confirm a download.','name':'GitHub','description':'Connect your public GitHub identity. Nexovia Hub saves your GitHub ID, login and agreement date. No repository permissions are requested.', 'terms':'https://docs.github.com/en/site-policy/github-terms/github-terms-of-service','privacy':'https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement'},
    {'key':'youtube','offers':'YouTube playback, streaming tools and private analytics are currently paused.','name':'YouTube','description':'Currently paused. When enabled, this integration supports video playback, stream status and private read-only channel analytics.',
     'terms':'https://www.youtube.com/t/terms','privacy':'https://policies.google.com/privacy'},
)


CONTENT_RULE_HEADINGS={
    'Content and intellectual property','Automated collection and AI training','Illegal content and copyright notices',
    'Community conduct','Adult and minor contact','User Safety','Moderation and recovery','Eligibility and minors','Acceptable use','Content standards',
    'International copyright and US DMCA','Copyright and licenses','Portfolio visibility','Teams and permissions',
    'Public repository downloads',
    'Professional profiles','Chat edits',
    'External links and integrations','Books, media and design work','Messaging and safety','Moderation fairness','Credential protection',
}
CONTENT_RULE_SECTIONS=[entry for entry in POLICY_SECTIONS if entry[0] in CONTENT_RULE_HEADINGS]


PRIVACY_POLICY_HEADINGS={
    'Personal data copies','File privacy',
    'Privacy notice','Professional verification data','Retention and rights','Privacy purposes and legal bases',
    'Recipients and hosting','Books, media and design work','Cookies and sessions','Privacy rights and complaints','Operator information','Contact',
    'Optional Google sign-in',
}
PRIVACY_POLICY_SECTIONS=[entry for entry in POLICY_SECTIONS if entry[0] in PRIVACY_POLICY_HEADINGS]
PLATFORM_TERMS_SECTIONS=[
    entry for entry in POLICY_SECTIONS if entry[0] not in CONTENT_RULE_HEADINGS | PRIVACY_POLICY_HEADINGS
]


def create_policy_blueprint(db, profile_actor, csrf, owner_recent):
    bp=Blueprint('platform_policies',__name__)
    def render_overview(title, first_section=None, description=None):
        return render_template('policies/overview.html',title=title,first_section=first_section,
                               policy_canonical=public_origin()+request.path if first_section else None,
                               policy_description=description,sections=PLATFORM_TERMS_SECTIONS,privacy_sections=PRIVACY_POLICY_SECTIONS,
                               content_rules=CONTENT_RULE_SECTIONS,items=INTEGRATION_POLICIES,version=POLICY_VERSION)

    @bp.get('/policies')
    def overview():
        return render_overview('Policy overview')

    @bp.get('/terms-of-service')
    def terms_of_service():
        return render_overview('Terms of service', 'terms',
                               'Read the Nexovia Hub terms for accounts, content, copyright, moderation, and using the service.')

    @bp.get('/privacy-policy')
    def privacy_policy():
        return render_overview('Privacy policy', 'privacy',
                               'Learn how Nexovia Hub uses and protects personal data, and how to exercise your privacy rights.')

    @bp.route('/schools/cookie-preferences',methods=['GET','POST'])
    def cookie_preferences():
        if request.method=='GET':
            return render_template('policies/cookies.html',title='Cookie preferences',
                                   token=csrf(),choice=browser_choice())
        if not hmac.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
        choice=request.form.get('choice')
        if choice not in ('allow','decline'):abort(400)
        target=session.pop('cookie_return','')
        response=redirect(target or '/policies#cookies',303)
        if request.form.get('inline')=='1':
            response=jsonify(ok=True)
        from . import owner_guard, readers
        from portfolio_hub.schools.auth import SCHOOL_ACCOUNT_COOKIE, forget_school_browser, save_school_hint
        from portfolio_hub.schools.store import connection as school_connection
        if choice=='decline':
            if SCHOOL_ACCOUNT_COOKIE in request.cookies:
                with school_connection(db,True) as c:
                    forget_school_browser(c,response)
            with closing(db()) as c,c:
                owner_guard.forget_device(c,response)
                for kind in ('creator','reader'):
                    clear_hint(c,response,kind)
        elif getattr(g,'school_user',None):
            with school_connection(db,True) as c:
                save_school_hint(c,response,g.school_user['id'],True)
        else:
            with closing(db()) as c,c:
                actor,identity=profile_actor(c)
                if actor=='owner' and request.form.get('remember_owner')=='1':
                    if not owner_recent():abort(403,'Verify owner 2FA and return to cookie preferences to recognize this device.')
                    owner_guard.forget_device(c,response)
                    owner_guard.enroll_device(c,response,current_app.config['SESSION_COOKIE_SECURE'])
                elif identity:
                    save_hint(c,response,'creator',actor,remember=True)
                    session.permanent=True
                elif session.get('reader_session'):
                    kid=readers.signed_in(c)
                    if kid:save_hint(c,response,'reader',kid,remember=True)
        set_browser_choice(response,choice=='allow')
        return response

    @bp.get('/api/integration-policies')
    def integration_policy_info():
        return jsonify(items=INTEGRATION_POLICIES)


    @bp.get('/integration-policies')
    def integration_policy_page():
        return render_template('policies/integrations.html',items=INTEGRATION_POLICIES)


    @bp.route('/platform-policy',methods=['GET','POST'])
    def platform_policy_page():
        with closing(db()) as c,c:
            kid,_=profile_actor(c)
            if not kid and session.get('reader_session'):
                from . import readers
                kid=readers.signed_in(c)
            accepted=policy_accepted(c,kid)
            if request.method=='POST':
                if not hmac.compare_digest(request.form.get('csrf','').encode(),csrf().encode()) or request.form.get('version')!=POLICY_VERSION:abort(403)
                if kid:policy_record(c,kid)
                query=session.pop('policy_start_query',{})
                feature_path=session.pop('policy_return_path','')
                if feature_path not in ('/public-account','/browsing-portfolio','/professions','/account-settings','/showcase','/staff-contact','/creator-application','/school-application','/age-safety','/sensitive-posts') and not re.fullmatch(r'/classroom/[A-Za-z0-9_-]+',feature_path):
                    feature_path=''
                target=feature_path or '/?'+urlencode({**query,'welcome':'1'})
                if not browser_choice():
                    session['cookie_return']=target
                    target='/schools/cookie-preferences'
                response=redirect(target,code=303)
                return response if kid else remember_visitor_policy(response)
        return render_template('policies/platform.html',version=POLICY_VERSION,sections=POLICY_SECTIONS,
                               accepted=accepted,token=csrf())
    @bp.get('/api/platform-policy')
    def platform_policy_info():
        with closing(db()) as c,c:
            kid,_=profile_actor(c);return jsonify(version=POLICY_VERSION,sections=POLICY_SECTIONS,accepted=policy_accepted(c,kid))
    @bp.post('/api/platform-policy')
    def platform_policy_accept():
        q=request.get_json(silent=True) or {}
        if q.get('version')!=POLICY_VERSION or q.get('accepted') is not True:abort(400)
        with closing(db()) as c,c:
            kid,_=profile_actor(c)
            if kid:policy_record(c,kid)
        response=jsonify(ok=True,offer_cookies=not browser_choice())
        return response if kid else remember_visitor_policy(response)
    return bp
