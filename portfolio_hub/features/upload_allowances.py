"""Media request ceiling and plan-specific per-file allowances."""

MEDIA_FILE_MAX_MB = 1000
BASIC_UPLOAD_MB = 150
FREE_UPLOAD_MB = 100
UPLOAD_DEFAULTS = {'image':20,'video':FREE_UPLOAD_MB,'audio':50,'pdf':30,'all':FREE_UPLOAD_MB}


def file_allowance(global_limits, plan, custom=None):
    if custom is not None:
        cap = min(custom, MEDIA_FILE_MAX_MB)
        source = 'owner'
    elif plan == 'basic':
        cap = BASIC_UPLOAD_MB
        source = 'plan'
    elif plan in ('pro','creator','business','world'):
        cap = MEDIA_FILE_MAX_MB
        source = 'plan'
    else:
        cap = None
        source = 'global'
    base = {key:min(value,global_limits['all']) for key,value in global_limits.items() if key!='all'}
    limits = {}
    for key,value in base.items():
        if not value or cap is None:
            limits[key] = value
        elif source == 'owner':
            limits[key] = cap
        else:
            limits[key] = max(value,cap)
    if limits==base:
        label=''
    elif any(limits[key]>base[key] for key in limits):
        label='Limit increased by '+source
    else:
        label='Custom limit set by '+source
    return {'limits':limits,'global':base,'source':source if label else 'global','label':label}

