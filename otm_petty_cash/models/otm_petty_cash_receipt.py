# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class OtmPettyCashReceipt(models.Model):
    """Cash received into a branch's account, typically funded from Head
    Office. Posting a receipt credits the target cash account."""
    _name = 'otm.petty.cash.receipt'
    _description = 'Petty Cash Receipt'
    _inherit = ['otm.petty.cash.guard', 'mail.thread', 'mail.activity.mixin']
    _guard_workflow = ('state', 'receipt_no', 'posted_by', 'posted_date')
    _order = 'date desc, id desc'

    receipt_no = fields.Char(readonly=True, copy=False, default='New', tracking=True)
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True, index=True)

    branch_id = fields.Many2one('otm.petty.cash.branch', required=True, tracking=True, index=True)
    company_id = fields.Many2one(related='branch_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one(related='branch_id.currency_id', store=True, readonly=True)
    account_id = fields.Many2one(
        'otm.petty.cash.account', required=True, tracking=True, string='Cash Account',
        domain="[('branch_id', '=', branch_id), ('state', '=', 'active')]", index=True)

    amount = fields.Monetary(required=True, tracking=True)
    received_from = fields.Char(required=True, tracking=True,
                                 help="e.g. 'Head Office' or a specific funding source.")
    reference = fields.Char()
    remarks = fields.Text()

    state = fields.Selection([
        ('draft', 'Draft'),
        ('posted', 'Posted'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, copy=False, tracking=True, index=True)

    posted_by = fields.Many2one('res.users', readonly=True, copy=False)
    posted_date = fields.Datetime(readonly=True, copy=False)

    _amount_positive = models.Constraint('CHECK(amount > 0)', 'Receipt amount must be positive.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not self.env.su:
                vals['receipt_no'] = 'New'
            if vals.get('receipt_no', 'New') == 'New' and vals.get('branch_id'):
                branch = self.env['otm.petty.cash.branch'].browse(vals['branch_id'])
                vals['receipt_no'] = branch._get_next_voucher_no('receipt')
        return super().create(vals_list)

    def action_post(self):
        for receipt in self:
            if receipt.state != 'draft':
                raise UserError("Only draft receipts can be posted.")
            receipt._require_role('branch_accountant', "Only a Branch Accountant or above can post.")
            receipt.check_access('write')
            receipt.account_id._add_balance(receipt.amount)
            receipt._workflow_write({
                'state': 'posted',
                'posted_by': self.env.user.id,
                'posted_date': fields.Datetime.now(),
            })

    def action_cancel(self):
        for receipt in self:
            if receipt.state == 'cancelled':
                raise UserError("This receipt is already cancelled.")
            receipt.check_access('write')
            if receipt.state == 'posted':
                receipt._require_role('finance_manager', "Only a Finance Manager can reverse a posted receipt.")
                receipt.account_id._add_balance(-receipt.amount)
            receipt._workflow_write({'state': 'cancelled'})

    @api.constrains('branch_id', 'account_id')
    def _check_account_branch(self):
        for rec in self:
            if rec.account_id.branch_id != rec.branch_id:
                raise ValidationError('The cash account must belong to the selected branch.')

