"""Workspace shell, public assets and discovery metadata."""
import gzip
from portfolio_hub.features.youtube_integration import youtube_enabled
from portfolio_hub.features.identity_connections import DISCORD_COMMUNITY_SETTING, discord_invite
from functools import lru_cache
from io import BytesIO
import re
from .origin import public_host
import os
from portfolio_hub.features.identity_connections import PROVIDERS, config as provider_config
from .releases import public_releases
from portfolio_hub.features.reader_protection import PUBLIC_ACCOUNT_LIMIT
from portfolio_hub.features.policies import POLICY_VERSION, CONTENT_RULE_SECTIONS
from flask import jsonify, abort, render_template, request, send_file, send_from_directory, session


INDEXABLE_PUBLIC_PAGES = {
    '/terms-of-service': 'Terms of service',
    '/privacy-policy': 'Privacy policy',
    '/updates': 'Update log',
    '/security': 'Security and moderation',
    '/data-retention': 'Data retention',
    '/reviews': 'Nexovia Hub reviews',
}


AUTH_PAGE_ASSETS=frozenset(('passkeys.js','site.css','features.css','theme-control.css','ui.js',
                            'site-theme.js','traffic-pause.js','traffic-watch.js','password-visibility.js','bookmark.js','reader-2fa-notice.js','payment-warnings.js'))

ASSETS={
    'passkeys.js':'scripts/passkeys.js',
    'review-grade.js':'scripts/review-grade.js',
    'guide.js':'scripts/guide.js',
    'security-review.js':'scripts/security-review.js',
    'traffic-pause.js':'scripts/traffic-pause.js',
    'traffic-watch.js':'scripts/traffic-watch.js',
    'linkedin-profile.js':'scripts/linkedin-profile.js',
    'theme-control.css':'styles/theme-control.css',
    'site-theme.js':'scripts/site-theme.js',
    'interests.js':'scripts/interests.js',
    'bookmark.js':'scripts/owner-entry.js',
    'tour.js':'scripts/tour.js',
    'update-search.js':'scripts/update-search.js',
    'schools.css':'styles/schools.css',
    'schools.js':'scripts/schools.js',
    'password-visibility.js':'scripts/password-visibility.js',
    'creator-invitation.js':'scripts/creator-invitation.js',
    'password-strength.js':'scripts/password-strength.js',
    'staff-search.js':'scripts/staff-search.js',
    'plan-comparison.js':'scripts/plan-comparison.js',
    'insights.js':'scripts/insights.js',
    'features.css':'styles/features.css',
    'site.css':'styles/site.css',
    'landing.css':'styles/landing.css',
    'creation.css':'styles/creation.css',
    'about.js':'scripts/about.js',
    'sale-chat.js':'scripts/sale-chat.js',
    'payment-warnings.js':'scripts/payment-warnings.js',
    'sales-alert.js':'scripts/sales-alert.js',
    'section-layout.css':'styles/section_layout.css',
    'layout-geometry.js':'scripts/layout_geometry.js',
    'section-layout.js':'scripts/section_layout.js',
    'photo-gallery.js':'scripts/photo_gallery.js',
    'revisions.js':'scripts/revisions.js',
    'sales-review.js':'scripts/sales-review.js',
    'reader-2fa-notice.js':'scripts/reader-2fa-notice.js',
    'ui.js':'scripts/ui.js',
    'discovery.js':'scripts/discovery.js',
    'sponsors.js':'scripts/sponsors.js',
    'nexovia-tour.vtt':'intro/nexovia-tour.vtt',
    'courses.js':'scripts/courses.js',
    'jobs.js':'scripts/jobs.js',
    'workspace_tools.js':'scripts/workspace_tools.js',
    'integrations.js':'scripts/integrations.js',
    'helpdesk.js':'scripts/helpdesk.js',
    'creation.js':'scripts/creation.js',
    'walkthrough.js':'scripts/walkthrough.js',
    'creative-library.js':'scripts/creative-library.js',
    'app.js':'scripts/workspace.js',
    'ftc-read.js':'scripts/ftc-read.js',
}


def public_home():
    domain=public_host(default=None)
    if domain:
        return 'https://'+domain+'/'
    return request.url_root if request.host.split(':')[0] in ('localhost','127.0.0.1') else None


@lru_cache(maxsize=32)
def compressed_asset(path,mtime_ns):
    return gzip.compress(path.read_bytes(),compresslevel=6,mtime=0)


@lru_cache(maxsize=12)
def preview_script(path,mtime_ns,compressed):
    # Omit dormant checkout UI from both encodings. The server independently blocks its routes.
    prefix,begin,rest=path.read_bytes().partition(b'/* billing:start */')
    _,end,suffix=rest.partition(b'/* billing:end */')
    if not begin or not end:
        raise ValueError('Missing billing section in '+path.name)
    content=prefix+suffix
    return gzip.compress(content,compresslevel=6,mtime=0) if compressed else content


def register_public_routes(app, root, csrf, homepage_account, homepage_review_count, read_setting):
    # Read once per release so every public page shows the same deployment date.
    latest=public_releases(root)[0]['version']
    app.jinja_env.globals['site_release']=latest.split()[0]
    date=re.search(r'\d{4}-\d{2}-\d{2}$',latest)
    app.jinja_env.globals['site_release_date']=date[0] if date else None

    @app.get('/')
    def index():
        from .template_guide import GUIDE
        signed_in,new_member=homepage_account()
        walkthroughs={name:(description,examples) for _,entries in GUIDE for name,description,examples in entries} if signed_in else {}
        return render_template('workspace.html', home=public_home(), walkthroughs=walkthroughs, youtube_enabled=youtube_enabled(),
                               reader_csrf=csrf() if session.get('reader_session') else None,
                               signed_in=signed_in,new_member=new_member,review_count=homepage_review_count(),
                               first_sign_in=session.pop('creator_welcome',False))

    @app.get('/updates')
    def updates_page():
        return render_template('updates.html', title='Update log', home=public_home(), releases=public_releases(root))

    @app.get('/api/release-notes')
    def release_notes():
        return jsonify(releases=public_releases(root))

    @app.get('/about')
    def about_page():
        platforms=[(provider,details[0]) for provider,details in PROVIDERS.items() if all(provider_config(provider))]
        github=os.getenv('GITHUB_CLIENT_ID','')
        if github and not github.isdecimal() and os.getenv('GITHUB_CLIENT_SECRET'):
            platforms.insert(0,('github','GitHub'))
        return render_template('about.html',title='About Nexovia Hub',home=public_home(),discord_invite=discord_invite(read_setting(DISCORD_COMMUNITY_SETTING)),public_account_limit=PUBLIC_ACCOUNT_LIMIT,platforms=platforms)

    @app.get('/guide')
    def template_guide():
        from .template_guide import GUIDE
        return render_template('template_guide.html',title='How to use Nexovia Hub',groups=GUIDE,can_create=homepage_account()[0])

    @app.get('/security')
    def security_blog():
        return render_template('security_blog.html',title='Security and moderation',home=public_home())

    @app.get('/data-retention')
    def retention_page():
        return render_template('data_retention.html',title='Data retention',home=public_home())

    @app.get('/content-terms')
    def content_terms():return render_template('content_terms.html',title='Content rules',version=POLICY_VERSION,content_rules=CONTENT_RULE_SECTIONS)

    @app.get('/assets/<name>')
    def frontend_asset(name):
        relative=ASSETS.get(name)
        if relative is None:
            abort(404)
        directory=(root/'static').resolve()
        path=(directory/relative).resolve()
        if path.suffix not in {'.css','.js','.png','.zip','.vtt'} or not path.is_relative_to(directory) or not path.is_file():abort(404)
        if app.config['PRIVATE_PREVIEW'] and name in ('app.js','helpdesk.js','workspace_tools.js'):
            compressed=request.accept_encodings['gzip']>0
            stamp=path.stat().st_mtime_ns
            content=preview_script(path,stamp,compressed)
            response=send_file(BytesIO(content),download_name=name,conditional=True,
                               etag=f'preview-{stamp:x}-{len(content):x}-{int(compressed)}')
            if compressed:response.headers['Content-Encoding']='gzip'
        elif request.accept_encodings['gzip']>0:
            stamp=path.stat().st_mtime_ns
            content=compressed_asset(path,stamp)
            response=send_file(BytesIO(content),download_name=name,conditional=True,
                               etag=f'{stamp:x}-{len(content):x}-gzip')
            response.headers['Content-Encoding']='gzip'
        else:
            response=send_file(path,conditional=True)
        response.vary.add('Accept-Encoding')
        return response

    @app.get('/robots.txt')
    def robots_file():
        home=public_home()
        training_bots=('GPTBot','ClaudeBot','CCBot','Google-Extended')
        rules=''.join(f'User-agent: {bot}\nDisallow: /\n\n' for bot in training_bots)
        rules+='User-agent: *\nAllow: /$\n'
        if app.config['PRIVATE_PREVIEW']:
            for path in (*INDEXABLE_PUBLIC_PAGES, '/sitemap.xml', '/llms.txt'):
                rules+=f'Allow: {path}$\n'
            rules+='Disallow: /\n'
        else:
            rules+='Disallow: /api/\nDisallow: /login\nDisallow: /access-login\nDisallow: /two-factor\n'
        return app.response_class(rules+(f'Sitemap: {home}sitemap.xml\n' if home else ''),mimetype='text/plain')

    @app.get('/sitemap.xml')
    def sitemap_file():
        from xml.etree.ElementTree import Element,SubElement,tostring
        root=Element('urlset',xmlns='http://www.sitemaps.org/schemas/sitemap/0.9')
        home=public_home()
        if home:
            paths=['/', *INDEXABLE_PUBLIC_PAGES]
            if not app.config['PRIVATE_PREVIEW']:
                paths.extend(('/about', '/guide', '/intro', '/content-terms', '/policies'))
            for path in paths:
                SubElement(SubElement(root,'url'),'loc').text=home+path.lstrip('/')
        return app.response_class(tostring(root,encoding='utf-8',xml_declaration=True),mimetype='application/xml')

    @app.get('/llms.txt')
    def llms_file():
        home=public_home() or '/'
        links=f'- [Home]({home}): Browse published work.\n'
        links+=''.join(f'- [{title}]({home}{path.lstrip("/")})\n' for path,title in INDEXABLE_PUBLIC_PAGES.items())
        return app.response_class(f"# Nexovia Hub\n\n> A workspace for individual and team portfolios.\n\n## Public pages\n{links}",mimetype='text/plain')
