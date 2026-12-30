# -*- coding: utf-8 -*-
"""Post-install hook.

Every operational menu and model in this module is gated behind the
module's own security groups (Petty Cash User / Branch Accountant / ...
/ Administrator) — there is deliberately no baseline grant to Settings
Administrators, since petty cash data is financially sensitive and
access should be explicit per person, not automatic for anyone with
technical/Settings rights.

The one gap that leaves: right after installing the module, whoever
installed it (and any other Settings Administrator) has *zero* petty
cash groups, so the "Petty Cash" app doesn't even appear in their app
switcher — Odoo hides top-level app menus with no visible children.
Without this hook, the installer has no way to discover or configure
the module they just installed short of an admin manually editing
another user's groups from a module that isn't visible to them either.

This hook breaks that chicken-and-egg problem by adding every current
Settings Administrator (base.group_system) to this module's own
Administrator group once, at install time — which, via implied_ids,
also grants them Head Office / Finance Manager / Branch Manager /
Branch Accountant / User underneath it, so they can see and configure
everything immediately. It never runs again after install (not on
upgrade), and it never touches non-Settings users — ordinary employees
still need to be explicitly assigned a Petty Cash role by whoever
manages Users, exactly as before.
"""


def post_init_grant_admin_access(env):
    settings_admins = env['res.users'].search([('group_ids', 'in', env.ref('base.group_system').id)])
    if not settings_admins:
        return
    admin_group = env.ref('otm_petty_cash.group_petty_cash_administrator')
    settings_admins.write({'group_ids': [(4, admin_group.id)]})
