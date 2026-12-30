# -*- coding: utf-8 -*-
from odoo import fields, models


class HrEmployeePublic(models.Model):
    """See attendance_live_counter's matching hr_employee_public.py for the
    full explanation: hr.employee.public is a dynamically-generated SQL
    VIEW, and a field only appears in it if it's re-declared on this model
    too, not just on hr.employee itself.
    """
    _inherit = 'hr.employee.public'

    otm_branch_id = fields.Many2one('otm.branch', readonly=True)
    otm_employment_type_id = fields.Many2one('otm.employment.type', readonly=True)
    otm_probation_days = fields.Integer(readonly=True)
    otm_probation_end_date = fields.Date(readonly=True)
    otm_shift_id = fields.Many2one('otm.shift', readonly=True)
    otm_joining_date = fields.Date(readonly=True)
