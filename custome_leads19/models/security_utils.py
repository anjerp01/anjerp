# -*- coding: utf-8 -*-
"""Role checks for public model methods (every public method is callable over RPC)."""
from odoo import _
from odoo.exceptions import AccessError

ADMIN_GROUPS = ('base.group_system', 'custom_leads_19.group_lead_manager', 'custom_leads_19.group_super_admin')
LEADER_GROUPS = ADMIN_GROUPS + ('custom_leads_19.group_lead_team_lead',)


def ensure_groups(env, groups=ADMIN_GROUPS):
    """Raise unless running as system/cron (sudo) or the user holds one of the groups."""
    if env.su or any(env.user.has_group(g) for g in groups):
        return
    raise AccessError(_('You are not allowed to run this action.'))
