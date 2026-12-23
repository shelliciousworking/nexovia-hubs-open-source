"""Private discovery preferences and public portfolio identities."""

import json
import re

FOCUS = {
    'art': 'Art & Creative',
    'development': 'Development Team',
    'engineering': 'Engineering & Maker',
    'music': 'Music & Audio',
    'general': 'General',
    'education': 'Education',
    'professional': 'Business & Professional',
}
TEMPLATES = {
    'art': ('art', 'writer', 'creator', 'creator-team', 'photography', 'designer', 'videographer', 'journalist', 'animator', 'mangaka'),
    'development': ('group', 'game-developer', 'software-developer'),
    'engineering': ('engineering', 'craftsman', 'ftc-team', 'ftc-archive', 'frc-team', 'fll-team'),
    'music': ('music',),
    'education': ('education', 'student', 'researcher'),
    'professional': ('professional', 'professional-team', 'job-application', 'freelancer', 'resume', 'architect',
                     'consultant', 'product-designer', 'nonprofit', 'publisher', 'sales', 'business'),
    'general': ('blank', 'hobbyist'),
}
TEMPLATE_FOCUS = {template: key for key, templates in TEMPLATES.items() for template in templates}
SUBFOCUS = {
    'art': {
        'illustration': ('Illustration & fine art', ('art',), r'illustration|painting|drawing|sculpture'),
        'manga': ('Manga & anime', ('mangaka',), r'manga|anime|comics'),
        'animation': ('Animation', ('animator',), r'animation|animator|storyboard'),
        'photography': ('Photography', ('photography',), r'photograph(?:y|er)|photoshoot'),
        'design': ('Visual design', ('designer',), r'graphic design|typography|branding'),
        'writing': ('Writing & journalism', ('writer','journalist'), r'writing|writer|journalis[mt]|poetry|novel'),
        'video': ('Video & content creation', ('videographer','creator','creator-team'), r'videography|filmmaking|content creator'),
    },
    'development': {
        'software': ('Software & web', ('software-developer',), r'software|web development|programming'),
        'games': ('Game development', ('game-developer',), r'game development|game developer'),
        'open-source': ('Open source & teams', ('group',), r'open[- ]source|development team'),
    },
    'engineering': {
        'mechanical': ('Mechanical & fabrication', ('engineering',), r'mechanical|fabrication|3d printing|cad'),
        'robotics': ('Robotics & electronics', ('ftc-team','frc-team','fll-team'), r'robotics?|electronics|arduino|embedded'),
        'ftc': ('FTC · FIRST Tech Challenge', ('ftc-team','ftc-archive'), r'ftc|first tech challenge'),
        'frc': ('FRC · FIRST Robotics Competition', ('frc-team',), r'frc|first robotics competition'),
        'fll': ('FLL · FIRST LEGO League', ('fll-team',), r'fll|first lego league'),
        'crafts': ('Crafts & making', ('craftsman',), r'woodworking|crafts|metalworking|handmade'),
    },
    'music': {
        'performance': ('Music & performance', ('music',), r'performance|concert|songwriting|band'),
        'production': ('Production & sound design', (), r'production|sound design|mixing|recording'),
        'podcasts': ('Podcasts & voice', (), r'podcasts?|voiceover|voice acting'),
    },
    'general': {
        'hobbies': ('Hobbies & personal projects', ('hobbyist',), r'hobbies|hobby|personal project'),
        'community': ('Communities', (), r'community|club|volunteering'),
    },
    'education': {
        'teaching': ('Teaching & courses', ('education',), r'teaching|classroom|courses?|lessons?'),
        'student': ('Student work', ('student',), r'student|coursework|school project'),
        'research': ('Research', ('researcher',), r'research|publications?|laboratory'),
    },
    'professional': {
        'business': ('Businesses & teams', ('business','professional','professional-team','nonprofit'), r'business|nonprofit|professional team'),
        'jobs': ('Jobs & résumés', ('resume','job-application'), r'hiring|jobs?|career|r[eé]sum[eé]'),
        'services': ('Freelance & consulting', ('freelancer','consultant'), r'freelanc(?:e|er)|consulting'),
        'products': ('Sales & product design', ('sales','product-designer'), r'sales|product design|catalogue'),
        'architecture': ('Architecture', ('architect',), r'architect(?:ure)?'),
        'publishing': ('Publishing', ('publisher',), r'publishing|publisher'),
    },
}
INTEREST_GROUPS = {parent: {f'{parent}/{key}': entry[0] for key, entry in children.items()}
                   for parent, children in SUBFOCUS.items()}
INTEREST_KEYS = tuple(key for parent in FOCUS for key in (parent, *INTEREST_GROUPS[parent]))
SUBFOCUS_MATCHERS = {
    parent: [(f'{parent}/{key}', templates, re.compile(r'\b(?:'+words+r')\b', re.I))
             for key, (_, templates, words) in children.items()]
    for parent, children in SUBFOCUS.items()
}
INTEREST_TEMPLATES = {template: [key for key, templates, _ in SUBFOCUS_MATCHERS[parent] if template in templates]
                      for template, parent in TEMPLATE_FOCUS.items()}
TOPICS = {
    'art': r'art|artist|artwork|illustration|manga(?:ka)?|anime|animation|photography|storyboards?',
    'development': r'developer|software|coding|programming|open.source|code samples?',
    'engineering': r'robotics?|engineering|workshop|mechanical|3d.printing|electronics',
    'music': r'music(?:ian)?|audio|albums?|soundtracks?|podcasts?|recording studio',
    'education': r'coursework|classroom|lesson plans?|students?|teaching|researcher',
    'professional': r'consultancy|r[eé]sum[eé]|job applications?|hiring|job openings?|business services',
}
TOPIC_RE = {key: re.compile(r'\b(?:'+words+r')\b', re.I) for key, words in TOPICS.items()}


def preference_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS content_preferences (kid TEXT PRIMARY KEY, choices TEXT NOT NULL)')


def normalize_preferences(value):
    if not isinstance(value, list) or len(value) > len(INTEREST_KEYS) or any(not isinstance(key, str) or key not in INTEREST_KEYS for key in value):
        raise ValueError('Choose valid content preferences.')
    chosen = set(value)
    return [key for key in INTEREST_KEYS if key in chosen and ('/' not in key or key.split('/')[0] not in chosen)]


def read_preferences(c, actor):
    if not actor:
        return []
    preference_tables(c)
    row = c.execute('SELECT choices FROM content_preferences WHERE kid=?', (actor,)).fetchone()
    return json.loads(row[0]) if row else []


def write_preferences(c, actor, choices):
    preference_tables(c)
    c.execute('INSERT OR REPLACE INTO content_preferences VALUES (?,?)', (actor, json.dumps(normalize_preferences(choices))))


def detected_focus(portfolio):
    banner = portfolio.get('banner') or {}
    projects = portfolio.get('projects')
    titles = [p.get('title') for p in projects[:12] if isinstance(p,dict)] if isinstance(projects,list) else []
    scores = {}
    for key,pattern in TOPIC_RE.items():
        scores[key] = sum(weight for value,weight in ((banner.get('title'),4),(banner.get('subtitle'),2),(portfolio.get('category'),1))
                          if isinstance(value,str) and pattern.search(value[:400]))
        scores[key] += min(4,sum(bool(pattern.search(title[:160])) for title in titles if isinstance(title,str)))
    ranked = sorted(scores, key=scores.get, reverse=True)
    first,second = ranked[:2]
    return first if scores[first]>=3 and scores[first]-scores[second]>=2 else None


def portfolio_focus(portfolio):
    explicit = portfolio.get('contentFocus')
    if isinstance(explicit, str) and explicit in FOCUS:
        return explicit
    template = portfolio.get('template')
    if isinstance(template,str) and template in TEMPLATE_FOCUS:
        return TEMPLATE_FOCUS[template]
    legacy_label=portfolio.get('category')
    if isinstance(legacy_label,str):
        matches=[key for key,pattern in TOPIC_RE.items() if pattern.search(legacy_label[:160])]
        if len(matches)==1:return matches[0]
    return 'development' if portfolio.get('kind')=='group' else 'general'


def portfolio_interests(portfolio, parent):
    banner = portfolio.get('banner') or {}
    fields = [banner.get('title'), banner.get('subtitle'), portfolio.get('category')]
    fields.extend(project.get('title') for project in portfolio.get('projects', [])[:12] if isinstance(project, dict))
    text = ' '.join(value[:400] for value in fields if isinstance(value, str))
    return [parent, *(key for key, templates, pattern in SUBFOCUS_MATCHERS[parent]
                      if portfolio.get('template') in templates or pattern.search(text))]


def focus_status(portfolio, preferences):
    selected = portfolio_focus(portfolio)
    inferred = detected_focus(portfolio)
    template = portfolio.get('template')
    original = TEMPLATE_FOCUS.get(template, 'general') if isinstance(template, str) else 'general'
    issues = []
    if inferred and inferred != selected and (original != 'general' or portfolio.get('contentFocus') or preferences):
        issues.append('The title, description or project names point to '+FOCUS[inferred]+'. Edit the description or correct the content identity.')
    if preferences and set(portfolio_interests(portfolio, selected)).isdisjoint(preferences):
        issues.append(FOCUS[selected]+' is outside your profile preferences. Choose the correct identity or adjust your preferences.')
    return dict(identity=selected, detected=inferred, eligible=not issues, issues=issues)
