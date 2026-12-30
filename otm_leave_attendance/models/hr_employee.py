# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    otm_branch_id = fields.Many2one(
        'otm.branch', string='Branch',
        domain="[('company_id', '=', company_id)]",
        help='Branch this employee is attached to, for branch-wise leave, '
             'holiday and reporting purposes.',
    )
    otm_employment_type_id = fields.Many2one(
        'otm.employment.type', string='Employment Type',
        help='Used to restrict which Leave Types this employee is eligible for.',
    )
    otm_probation_days = fields.Integer(
        string='Probation Period (Days)',
        help='Enter the probation length in days - Probation End Date below is '
             'filled in automatically from Joining Date + this many days. You can '
             'still adjust Probation End Date by hand afterward if needed.',
    )
    otm_probation_end_date = fields.Date(
        string='Probation End Date',
        help='If set and in the future, this employee is considered "on '
             'probation" for Leave Types that restrict application during probation.',
    )
    otm_leave_allocation_ids = fields.One2many(
        'otm.leave.allocation', 'employee_id', string='Leave Allocations',
    )
    otm_leave_allocation_count = fields.Integer(compute='_compute_otm_leave_allocation_count')

    @api.onchange('otm_probation_days', 'otm_joining_date')
    def _onchange_otm_probation_days(self):
        if self.otm_joining_date and self.otm_probation_days:
            self.otm_probation_end_date = self.otm_joining_date + timedelta(days=self.otm_probation_days)

    @api.depends('otm_leave_allocation_ids')
    def _compute_otm_leave_allocation_count(self):
        for employee in self:
            employee.otm_leave_allocation_count = len(employee.otm_leave_allocation_ids)

    def action_view_otm_leave_allocations(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Leave Allocations',
            'res_model': 'otm.leave.allocation',
            'view_mode': 'list,form',
            'domain': [('employee_id', '=', self.id)],
            'context': {'default_employee_id': self.id},
        }
