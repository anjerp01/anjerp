# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class OtmPettyCashBranch(models.Model):
    """Branch master for petty cash management.

    Each branch owns one or more cash accounts. Access to a branch is
    granted either by direct assignment (``user_ids``), by role
    (``manager_id`` / ``accountant_id``), or globally via membership in
    the Head Office security group (see ``otm_petty_cash_security.xml``).
    """
    _name = 'otm.petty.cash.branch'
    _description = 'Petty Cash Branch'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name'

    name = fields.Char(required=True, tracking=True)
    code = fields.Char(required=True, tracking=True, copy=False,
                        help="Short code used in voucher numbering, e.g. KOC, CAL.")
    company_id = fields.Many2one('res.company', required=True, tracking=True,
                                  default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True, readonly=True)

    manager_id = fields.Many2one('res.users', tracking=True, string='Branch Manager')
    accountant_id = fields.Many2one('res.users', tracking=True, string='Branch Accountant')
    user_ids = fields.Many2many(
        'res.users', 'otm_petty_cash_branch_user_rel', 'branch_id', 'user_id',
        string='Branch Users',
        help="Users who can access this branch's petty cash data, in addition "
             "to the Manager and Accountant, and to any Head Office user.")

    is_head_office = fields.Boolean(
        string='Is Head Office', tracking=True,
        help="Head Office branches can fund replenishments and initiate transfers "
             "to any other branch.")

    opening_balance = fields.Monetary(default=0.0, tracking=True)
    current_balance = fields.Monetary(
        compute='_compute_current_balance', store=True,
        help="Sum of current balances across all active cash accounts of this branch.")

    account_ids = fields.One2many('otm.petty.cash.account', 'branch_id', string='Cash Accounts')
    account_count = fields.Integer(compute='_compute_account_count')

    # Configurable approval limits (per-branch override of defaults)
    auto_approval_limit = fields.Monetary(
        default=5000.0, tracking=True,
        help="Expenses at or below this amount are auto-approved at Branch Accountant level.")
    manager_approval_limit = fields.Monetary(
        default=25000.0, tracking=True,
        help="Expenses at or below this amount require Branch Manager approval. "
             "Above this amount requires Finance Manager approval.")

    active = fields.Boolean(default=True, tracking=True)

    _code_company_uniq = models.Constraint(
        'unique(code, company_id)',
        'Branch code must be unique per company.',
    )

    @api.depends('account_ids.current_balance', 'account_ids.active')
    def _compute_current_balance(self):
        for branch in self:
            branch.current_balance = sum(branch.account_ids.filtered('active').mapped('current_balance'))

    def _compute_account_count(self):
        for branch in self:
            branch.account_count = len(branch.account_ids)

    @api.constrains('manager_approval_limit', 'auto_approval_limit')
    def _check_approval_limits(self):
        for branch in self:
            if branch.manager_approval_limit < branch.auto_approval_limit:
                raise ValidationError(
                    "Manager approval limit must be greater than or equal to "
                    "the auto-approval limit.")

    _VOUCHER_PREFIXES = {
        'expense': 'PC',
        'receipt': 'RC',
        'replenishment': 'RP',
        'transfer': 'TR',
    }

    def _get_next_voucher_no(self, doc_type):
        """Return the next branch-wise voucher number for ``doc_type``.

        Lazily creates a dedicated ``ir.sequence`` per (branch, doc_type)
        the first time it's needed, e.g. ``KOC-PC-2026-000001`` for an
        expense voucher in the Kochi branch. Sequences are branch-scoped
        so numbering restarts cleanly whenever a new branch is added,
        with no dependency on install-time data.
        """
        self.ensure_one()
        doc_prefix = self._VOUCHER_PREFIXES[doc_type]
        seq_code = 'otm.petty.cash.%s.branch.%s' % (doc_type, self.id)
        sequence = self.env['ir.sequence'].sudo().search([('code', '=', seq_code)], limit=1)
        if not sequence:
            sequence = self.env['ir.sequence'].sudo().create({
                'name': '%s - %s Voucher (%s)' % (self.name, doc_type.title(), self.code),
                'code': seq_code,
                'prefix': '%s-%s-%%(year)s-' % (self.code, doc_prefix),
                'padding': 6,
                'company_id': self.company_id.id,
                'implementation': 'no_gap',
            })
        return sequence.next_by_id()

    def get_default_cash_account(self):
        """Pick a sensible default cash account for this branch: prefer
        one literally named 'Main Cash', otherwise fall back to the first
        active account (alphabetically). Shared by every document type
        (expense, transfer, ...) that defaults its account once a branch
        is picked, so the rule lives in exactly one place.
        """
        self.ensure_one()
        Account = self.env['otm.petty.cash.account']
        account = Account.search([
            ('branch_id', '=', self.id), ('state', '=', 'active'), ('name', '=', 'Main Cash'),
        ], limit=1)
        if not account:
            account = Account.search([
                ('branch_id', '=', self.id), ('state', '=', 'active'),
            ], limit=1, order='name')
        return account

    def action_view_accounts(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Cash Accounts',
            'res_model': 'otm.petty.cash.account',
            'view_mode': 'list,form',
            'domain': [('branch_id', '=', self.id)],
            'context': {'default_branch_id': self.id},
        }
