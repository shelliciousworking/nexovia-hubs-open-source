"""Validation and public visibility for portfolio course listings."""
import re


VIDEO_URL = re.compile(r'/media/video/[a-f0-9]{40}\.(?:mp4|webm)')
MAX_COURSES = 30


def valid_courses(portfolio):
    settings = portfolio.get('modules', {})
    if 'courses' in settings and type(settings['courses']) is not bool:
        return False
    courses = portfolio.get('courses', [])
    if type(portfolio.get('coursesPrivate', True)) is not bool or not isinstance(courses, list) or len(courses) > MAX_COURSES:
        return False
    ids = set()
    for entry in courses:
        if not isinstance(entry, dict) or set(entry) != {'id', 'title', 'description', 'video'}:
            return False
        key, title, description, video = (entry[k] for k in ('id', 'title', 'description', 'video'))
        if not all(isinstance(value, str) for value in (key, title, description, video)):
            return False
        if key in ids or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', key) or not 1 <= len(title.strip()) <= 120:
            return False
        if len(description) > 4000 or not VIDEO_URL.fullmatch(video):
            return False
        ids.add(key)
    return True


def sanitize_courses(portfolio):
    if (not portfolio.get('modules', {}).get('courses') or portfolio.get('coursesPrivate', True)
            or 'courses' in portfolio.get('hiddenSections', [])):
        portfolio.pop('courses', None)
    else:
        for course in portfolio.get('courses', []):
            course.pop('checkout', None)
