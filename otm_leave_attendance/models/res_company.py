# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    otm_multi_branch_enabled = fields.Boolean(
        string='Enable Multi-Branch',
        default=True,
        help='When enabled, employees and holidays can be assigned to a '
             'specific Branch within this company.',
    )

    # --- Phase 5: company-wide approval chains ------------------------------
    # Regularization and Comp Off don't have a natural "type" model the way
    # Leave does (leave's chain is configured per otm.leave.type instead),
    # so their approval chains are configured once per company here.
    otm_regularization_approval_level_ids = fields.Many2many(
        'otm.approval.level', 'otm_company_regularization_approval_rel',
        string='Regularization Approval Chain',
        help='Processed strictly in ascending order of each level\'s own Sequence.',
    )
    otm_comp_off_approval_level_ids = fields.Many2many(
        'otm.approval.level', 'otm_company_comp_off_approval_rel',
        string='Comp Off Approval Chain',
        help='Processed strictly in ascending order of each level\'s own Sequence.',
    )
    otm_comp_off_expiry_days = fields.Integer(
        string='Comp Off Expiry (Days)', default=90,
        help='Number of days after being earned that an automatically-generated '
             'Comp Off credit expires if unused.',
    )
    otm_overtime_threshold_hours = fields.Float(
        string='Overtime Comp Off Threshold (Hours)', default=2.0,
        help='Hours worked beyond an employee\'s target daily hours before a '
             'partial Comp Off credit is automatically generated for that day.',
    )
