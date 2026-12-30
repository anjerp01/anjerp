# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class OtmPettyCashTransfer(models.Model):
    """Cash transfer request between two branches' cash accounts.

    Workflow: a branch raises a request (draft -> submitted), the SOURCE
    branch's own head signs off (submitted -> branch_approved), then the
    central Accounts/Finance team sends the payment (branch_approved ->
    done), which is the point the actual balance movement happens. Each
    stage is enforced server-side, not just hidden in the UI, since
    "branch head" specifically means the person set as that branch's
    manager_id — not just anyone holding the Branch Manager group.
    """
    _name = 'otm.petty.cash.transfer'
    _description = 'Petty Cash Inter-Branch Transfer Request'
    _inherit = ['otm.petty.cash.guard', 'mail.thread', 'mail.activity.mixin']
    _guard_workflow = ('state', 'name', 'requested_by', 'branch_approved_by', 'paid_by', 'reject_reason')
    _order = 'create_date desc, id desc'

    name = fields.Char(readonly=True, copy=False, default='New', tracking=True)

    source_branch_id = fields.Many2one('otm.petty.cash.branch', required=True, tracking=True,
                                        string='Source Branch')
    source_account_id = fields.Many2one(
        'otm.petty.cash.account', required=True, tracking=True, string='Source Account',
        domain="[('branch_id', '=', source_branch_id), ('state', '=', 'active')]", index=True)
    destination_branch_id = fields.Many2one('otm.petty.cash.branch', required=True, tracking=True,
                                             string='Destination Branch')
    destination_account_id = fields.Many2one(
        'otm.petty.cash.account', required=True, tracking=True, string='Destination Account',
        domain="[('branch_id', '=', destination_branch_id), ('state', '=', 'active')]", index=True)

    amount = fields.Monetary(required=True, tracking=True)
    company_id = fields.Many2one(related='source_branch_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one(related='source_branch_id.currency_id', readonly=True)
    reference = fields.Char()
    reason = fields.Text(help="Why the source branch needs this transfer.")

    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('branch_approved', 'Branch Approved'),
        ('done', 'Payment Sent'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, copy=False, tracking=True, index=True)

    requested_by = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True, copy=False)
    branch_approved_by = fields.Many2one('res.users', readonly=True, copy=False, string='Approved By (Branch Head)')
    paid_by = fields.Many2one('res.users', readonly=True, copy=False, string='Payment Sent By (Accounts)')
    reject_reason = fields.Text(readonly=True, copy=False)

    _amount_positive = models.Constraint('CHECK(amount > 0)', 'Transfer amount must be positive.')

    @api.constrains('source_branch_id', 'destination_branch_id')
    def _check_different_branches(self):
        for transfer in self:
            if transfer.source_branch_id == transfer.destination_branch_id:
                raise ValidationError("Source and destination branch must be different.")

    @api.constrains('source_account_id', 'destination_account_id')
    def _check_different_accounts(self):
        for transfer in self:
            if transfer.source_account_id == transfer.destination_account_id:
                raise ValidationError("Source and destination account must be different.")

    @api.constrains('source_branch_id', 'source_account_id', 'destination_branch_id', 'destination_account_id')
    def _check_accounts_branch_company(self):
        for t in self.sudo():
            if (t.source_account_id.branch_id != t.source_branch_id
                    or t.destination_account_id.branch_id != t.destination_branch_id):
                raise ValidationError('Each cash account must belong to its selected branch.')
            if t.source_branch_id.company_id != t.destination_branch_id.company_id:
                raise ValidationError('Transfers between different companies are not allowed.')

    @api.onchange('source_branch_id')
    def _onchange_source_branch_id(self):
        self.source_account_id = self.source_branch_id.get_default_cash_account() if self.source_branch_id else False

    @api.onchange('destination_branch_id')
    def _onchange_destination_branch_id(self):
        self.destination_account_id = (
            self.destination_branch_id.get_default_cash_account() if self.destination_branch_id else False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not self.env.su:
                vals['name'] = 'New'
            if vals.get('source_branch_id') and not vals.get('source_account_id'):
                branch = self.env['otm.petty.cash.branch'].browse(vals['source_branch_id'])
                account = branch.get_default_cash_account()
                if account:
                    vals['source_account_id'] = account.id
            if vals.get('destination_branch_id') and not vals.get('destination_account_id'):
                branch = self.env['otm.petty.cash.branch'].browse(vals['destination_branch_id'])
                account = branch.get_default_cash_account()
                if account:
                    vals['destination_account_id'] = account.id
            if vals.get('name', 'New') == 'New' and vals.get('source_branch_id'):
                branch = self.env['otm.petty.cash.branch'].browse(vals['source_branch_id'])
                vals['name'] = branch._get_next_voucher_no('transfer')
        return super().create(vals_list)

    def _is_head_office_or_admin(self):
        return self._has_role('head_office')

    def _is_finance_or_above(self):
        return self._has_role('finance_manager')

    def action_submit(self):
        for transfer in self:
            if transfer.state != 'draft':
                raise UserError("Only draft requests can be submitted.")
            transfer._workflow_write({'state': 'submitted'})

    def action_branch_approve(self):
        """Only the source branch's own head (its manager_id), or Head
        Office/Administrator as an override, may approve. Being a member
        of the generic Branch Manager group elsewhere is not enough."""
        for transfer in self:
            if transfer.state != 'submitted':
                raise UserError("Only submitted requests can be approved.")
            is_branch_head = self.env.user == transfer.source_branch_id.manager_id
            if not (is_branch_head or transfer._is_head_office_or_admin()):
                raise AccessError(
                    "Only %s's branch head (or Head Office) can approve this request." %
                    transfer.source_branch_id.name)
            transfer._check_not_requester()
            transfer._workflow_write({'state': 'branch_approved', 'branch_approved_by': self.env.user.id})

    def action_send_payment(self):
        """Only the central Accounts/Finance team (Finance Manager group
        or above) may execute the actual cash movement."""
        for transfer in self:
            if transfer.state != 'branch_approved':
                raise UserError("Only branch-approved requests can be paid.")
            if not transfer._is_finance_or_above():
                raise AccessError("Only Accounts/Finance can send the payment for a transfer.")
            transfer._check_not_requester()
            transfer.check_access('write')
            # Debit source first: if this raises (insufficient balance), the
            # destination is never touched.
            transfer.source_account_id._add_balance(-transfer.amount)
            transfer.destination_account_id._add_balance(transfer.amount)
            transfer._workflow_write({'state': 'done', 'paid_by': self.env.user.id})

    def _is_source_head_or_accounts(self):
        self.ensure_one()
        return (self.env.user == self.source_branch_id.manager_id
                or self._is_head_office_or_admin() or self._is_finance_or_above())

    def action_reject(self, reason=None):
        for transfer in self:
            if transfer.state not in ('submitted', 'branch_approved'):
                raise UserError("Only submitted or branch-approved requests can be rejected.")
            if not transfer._is_source_head_or_accounts():
                raise AccessError("Only the source branch head or Accounts can reject.")
            transfer._workflow_write({'state': 'rejected', 'reject_reason': reason or transfer.reject_reason})

    def action_cancel(self):
        for transfer in self:
            if transfer.state in ('done', 'cancelled'):
                raise UserError("A completed or cancelled transfer cannot be cancelled.")
            if not (transfer.requested_by == self.env.user or transfer._is_source_head_or_accounts()):
                raise AccessError("Only the requester, source branch head or Accounts can cancel.")
            transfer._workflow_write({'state': 'cancelled'})

    def action_reset_to_draft(self):
        for transfer in self:
            if transfer.state in ('done', 'draft'):
                raise UserError("This transfer cannot be reset to draft.")
            if not (transfer.requested_by == self.env.user or transfer._is_source_head_or_accounts()):
                raise AccessError("Only the requester, source branch head or Accounts can reset.")
            transfer._workflow_write({'state': 'draft', 'branch_approved_by': False})
