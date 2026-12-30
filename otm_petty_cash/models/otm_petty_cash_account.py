# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class OtmPettyCashAccount(models.Model):
    """A cash account within a branch, e.g. 'Main Cash', 'Marketing Cash'.

    ``current_balance`` is a plain stored field, deliberately not a
    from-scratch computed field, so it stays cheap at scale (target: 100
    branches / 1M expense records). It is only ever mutated through
    :meth:`_add_balance`, which takes a row lock before writing so that
    concurrent postings (e.g. two expenses approved at the same moment)
    cannot race and drop an update.
    """
    _name = 'otm.petty.cash.account'
    _description = 'Petty Cash Account'
    _inherit = ['mail.thread']
    _order = 'branch_id, name'

    name = fields.Char(required=True, tracking=True)
    branch_id = fields.Many2one('otm.petty.cash.branch', required=True, ondelete='restrict',
                                 tracking=True, index=True)
    company_id = fields.Many2one(related='branch_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one(related='branch_id.currency_id', store=True, readonly=True)
    responsible_id = fields.Many2one('res.users', tracking=True, string='Responsible')

    opening_balance = fields.Monetary(default=0.0, tracking=True)
    current_balance = fields.Monetary(default=0.0, tracking=True, readonly=True, copy=False)

    state = fields.Selection([
        ('active', 'Active'),
        ('inactive', 'Inactive'),
    ], default='active', required=True, tracking=True)
    active = fields.Boolean(default=True)

    _name_branch_uniq = models.Constraint(
        'unique(name, branch_id)',
        'A cash account with this name already exists for this branch.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        accounts = super().create(vals_list)
        for account in accounts:
            if not self.env.su:
                if account.current_balance:
                    raise AccessError('The current balance cannot be set manually.')
                if account.opening_balance and not self.env.user.has_group(
                        'otm_petty_cash.group_petty_cash_finance_manager'):
                    raise AccessError('Only a Finance Manager can create an account with an opening balance.')
            if account.opening_balance and not account.current_balance:
                account.sudo().current_balance = account.opening_balance
        return accounts

    def write(self, vals):
        if not self.env.su and {'current_balance', 'opening_balance', 'branch_id'} & set(vals):
            raise AccessError('Balances and branch of a cash account cannot be edited.')
        return super().write(vals)

    def _add_balance(self, delta):
        """Atomically add ``delta`` (positive or negative) to current_balance.

        Flushes this recordset first so any pending ORM write (e.g. the
        opening-balance assignment in create()) is on the actual table
        before the raw SELECT reads it — the raw SQL below bypasses the
        ORM cache entirely, so an unflushed pending write would otherwise
        be silently missed. Then takes a row-level lock on the account
        record so concurrent postings against the same cash account
        serialize instead of racing on a stale in-memory value.
        """
        self.ensure_one()
        if not delta:
            return
        self.flush_recordset(['current_balance'])
        self.env.cr.execute(
            'SELECT current_balance FROM otm_petty_cash_account WHERE id = %s FOR UPDATE',
            (self.id,),
        )
        locked_balance = self.env.cr.fetchone()[0]
        new_balance = locked_balance + delta
        if new_balance < 0:
            raise ValidationError(
                "This transaction would take '%s' into a negative balance "
                "(current: %.2f, change: %.2f). Petty cash accounts cannot "
                "go negative." % (self.display_name, locked_balance, delta))
        self.sudo().write({'current_balance': new_balance})

    def name_get(self):
        return [(a.id, "%s / %s" % (a.branch_id.name, a.name)) for a in self]
