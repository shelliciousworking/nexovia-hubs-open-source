"""Account sidebar preferences and the migration of merged actions."""

SIDEBAR_ACTIONS = (
    'personal-workspace', 'manage-external-apps', 'drawer-quick-search',
    'team-notifications', 'drawer-contact-quick', 'creator-insights', 'account-security',
    'online-publish', 'management-dashboard', 'online-requests', 'draft-recovery',
    'platform-inbox', 'moderation-portfolios', 'access-manage', 'planned-deletions',
    'online-storage', 'team-limits', 'security-policy', 'online-backup',
)

MERGED_ACTIONS = {
    'youtube-analytics': 'manage-external-apps',
    'streaming-workspace': 'manage-external-apps',
    'drawer-friend-preferences': 'drawer-contact-quick',
    'storage-requests': 'account-quotas',
    'portable-portfolios': 'account-quotas',
    'storage-plans': 'account-quotas',
}


def normalize_sidebar_order(stored):
    if 'account-quotas' in stored:
        # Keep the old storage slot for analytics and pin storage outside the saved order.
        stored = ['creator-insights' if item == 'account-quotas' else item
                  for item in stored if item != 'creator-insights']
    merged = dict.fromkeys(MERGED_ACTIONS.get(item, item) for item in stored)
    return [item for item in merged if item in SIDEBAR_ACTIONS]
