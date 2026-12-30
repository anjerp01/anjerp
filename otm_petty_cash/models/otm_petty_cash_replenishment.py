# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class OtmPettyCashReplenishment(models.Model):
    """A branch's request to top up a cash account. On approval + payment,
    the target account is credited with the approved amount (which may
    differ from the requested amount)."""
    _name = 'otm.petty.cash.replenishment'
    _description = 'Petty Cash Replenishment Request'
    _inherit = ['otm.petty.cash.guard', 'mail.thread', 'mail.activity.mixin']
    _guard_workflow = ('state', 'request_no', 'requested_by', 'approved_by', 'approved_amount', 'reject_reason')
    _order = 'create_date desc, id desc'

    request_no = fields.Char(readonly=True, copy=False, default='New', tracking=True)

    branch_id = fields.Many2one('otm.petty.cash.branch', required=True, tracking=True, index=True)
    company_id = fields.Many2one(related='branch_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one(related='branch_id.currency_id', store=True, readonly=True)
    account_id = fields.Many2one(
        'otm.petty.cash.account', required=True, tracking=True, string='Cash Account',
        domain="[('branch_id', '=', branch_id), ('state', '=', 'active')]", index=True)

    requested_amount = fields.Monetary(required=True, tracking=True)
    approved_amount = fields.Monetary(tracking=True, copy=False)
    reason = fields.Text(required=True)

    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('paid', 'Paid'),
    ], default='draft', required=True, copy=False, tracking=True, index=True)

    requested_by = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True)
    approved_by = fields.Many2one('res.users', readonly=True, copy=False)
    reject_reason = fields.Text(readonly=True, copy=False)

    _requested_amount_positive = models.Constraint(
        'CHECK(requested_amount > 0)', 'Requested amount must be positive.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not self.env.su:
                vals['request_no'] = 'New'
            if vals.get('branch_id') and not vals.get('account_id'):
                branch = self.env['otm.petty.cash.branch'].browse(vals['branch_id'])
                account = branch.get_default_cash_account()
                if account:
                    vals['account_id'] = account.id
            if vals.get('request_no', 'New') == 'New' and vals.get('branch_id'):
                branch = self.env['otm.petty.cash.branch'].browse(vals['branch_id'])
                vals['request_no'] = branch._get_next_voucher_no('replenishment')
        return super().create(vals_list)

    @api.onchange('branch_id')
    def _onchange_branch_id(self):
        self.account_id = self.branch_id.get_default_cash_account() if self.branch_id else False

    def _is_branch_manager_or_above(self):
        return self._has_role('branch_manager')

    def _is_finance_or_above(self):
        return self._has_role('finance_manager')

    def action_submit(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError("Only draft requests can be submitted.")
            rec._workflow_write({'state': 'submitted'})

    def action_approve(self, approved_amount=None):
        """Branch Manager (or above) approves the request itself — this
        does not move any cash yet."""
        for rec in self:
            if rec.state != 'submitted':
                raise UserError("Only submitted requests can be approved.")
            if not rec._is_branch_manager_or_above():
                raise AccessError("Only a Branch Manager (or above) can approve a replenishment request.")
            rec._check_not_requester()
            amount = approved_amount if approved_amount is not None else rec.requested_amount
            if amount <= 0:
                raise ValidationError("Approved amount must be positive.")
            rec._workflow_write({
                'state': 'approved',
                'approved_amount': amount,
                'approved_by': self.env.user.id,
            })

    def action_reject(self, reason=None):
        for rec in self:
            if rec.state not in ('submitted',):
                raise UserError("Only submitted requests can be rejected.")
            if not rec._is_branch_manager_or_above():
                raise AccessError("Only a Branch Manager (or above) can reject a replenishment request.")
            rec._workflow_write({'state': 'rejected', 'reject_reason': reason or rec.reject_reason})

    def action_pay(self):
        """Only the central Accounts/Finance team (Finance Manager group or
        above) actually sends the funds — a Branch Manager approving the
        request is not enough to also disburse it."""
        for rec in self:
            if rec.state != 'approved':
                raise UserError("Only approved requests can be paid.")
            if not rec._is_finance_or_above():
                raise AccessError("Only Accounts/Finance can send payment for a replenishment request.")
            rec._check_not_requester()
            rec.check_access('write')
            rec.account_id._add_balance(rec.approved_amount)
            rec._workflow_write({'state': 'paid'})

    @api.constrains('branch_id', 'account_id')
    def _check_account_branch(self):
        for rec in self:
            if rec.account_id.branch_id != rec.branch_id:
                raise ValidationError('The cash account must belong to the selected branch.')
