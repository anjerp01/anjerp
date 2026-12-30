# -*- coding: utf-8 -*-
from odoo import fields, models


class OtmPettyCashCategory(models.Model):
    """Expense category, e.g. Travel, Fuel, Office Supplies."""
    _name = 'otm.petty.cash.category'
    _description = 'Petty Cash Expense Category'
    _order = 'name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, copy=False)
    expense_account_id = fields.Many2one(
        'account.account', string='Expense Account',
        help="GL account this category's expenses should post against, "
             "used by Accounting when vouchers are exported/journaled.")
    budget_limit = fields.Monetary(
        currency_field='currency_id',
        help="Optional monthly budget ceiling for this category, company-wide. "
             "Leave at 0 for no limit.")
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)
    active = fields.Boolean(default=True)

    _code_uniq = models.Constraint('unique(code)', 'Category code must be unique.')
