"""Form definitions for server-wide limits."""
from .upload_allowances import MEDIA_FILE_MAX_MB

SERVER_FIELDS = {
    'traffic': (
        ('reads', 'API reads per minute per visitor or session', 10, 100000),
        ('writes', 'API writes per minute per visitor or session', 5, 100000),
        ('signin', 'Sign-in submissions per minute per visitor (also capped by writes)', 1, 120),
    ),
    'overload': (
        ('adaptive', 'Automatically pause public activity when unusual traffic strains the server', None, None),
        ('enabled', 'Enable a fixed overload threshold', None, None),
        ('threshold', 'Incoming requests per second', 1, 100000),
        ('duration', 'Seconds above threshold before restricting traffic', 0, 60),
        ('restricted', 'Public requests per second during overload', 0, 1),
    ),
    'uploads': (
        ('all', 'Overall file limit (MB)', 0, MEDIA_FILE_MAX_MB),
        ('image', 'Image file limit (MB)', 0, MEDIA_FILE_MAX_MB),
        ('video', 'Video file limit (MB)', 0, MEDIA_FILE_MAX_MB),
        ('audio', 'Audio file limit (MB)', 0, MEDIA_FILE_MAX_MB),
        ('pdf', 'PDF file limit (MB)', 0, MEDIA_FILE_MAX_MB),
    ),
    'storage': (
        ('media_mb', 'Total media capacity (MB)', 1, 1000000),
        ('mb', 'Default shared team storage (MB)', 0, 500),
        ('created', 'Default teams created', 0, 100),
        ('memberships', 'Default team memberships', 0, 100),
        ('capacity', 'Maximum active accounts (blank for unlimited)', 0, 100000),
    ),
    'sessions': (
        ('idle_minutes', 'Idle warning in minutes (0 disables)', 0, 120),
        ('grace_minutes', 'Idle response window in minutes', 1, 30),
        ('admin_seconds', 'Admin chat cooldown in seconds', 0, 3600),
        ('member_seconds', 'Member chat cooldown in seconds', 0, 3600),
        ('upload_minutes', 'Upload exemption in minutes', 5, 60),
    ),
    'cleanup': (
        ('enabled', 'Enable automatic cleanup of unused media', None, None),
        ('hours', 'Safety period in hours', 24, 720),
    ),
}


def server_form_values(form, section):
    values = {}
    for key, _, minimum, maximum in SERVER_FIELDS[section]:
        if section=='storage' and key=='media_mb' and key not in form:
            continue
        if section=='traffic' and key=='signin' and key not in form:
            continue
        raw = form.get(key, '').strip()
        if minimum is None:
            values[key] = raw == '1'
        elif key == 'capacity' and not raw:
            values[key] = None
        elif raw.isascii() and raw.isdecimal() and len(raw) <= 7 and minimum <= int(raw) <= maximum:
            values[key] = int(raw)
        else:
            raise ValueError('Enter values within the displayed bounds.')
    return values
