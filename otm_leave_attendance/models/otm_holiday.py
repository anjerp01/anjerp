# -*- coding: utf-8 -*-
from odoo import fields, models


class OtmHoliday(models.Model):
    _name = 'otm.holiday'
    _description = 'Holiday'
    _order = 'date'

    name = fields.Char(required=True)
    date = fields.Date(required=True)
    holiday_type = fields.Selection([
        ('national', 'National'),
        ('state', 'State'),
        ('regional', 'Regional'),
        ('festival', 'Festival'),
        ('branch', 'Branch'),
        ('company', 'Company'),
    ], default='national', required=True)
    recurring = fields.Boolean(
        string='Recurring Every Year',
        help='Marks this as a fixed-date annual holiday (e.g. Republic Day). '
             'Automatic year-to-year generation is handled by the scheduled '
             'job added in a later phase.',
    )
    branch_ids = fields.Many2many('otm.branch', string='Branches', help='Leave empty to apply to all branches.')
    department_ids = fields.Many2many(
        'hr.department', string='Departments', help='Leave empty to apply to all departments.',
    )
    company_id = fields.Many2one('res.company', string='Company', default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    color = fields.Integer(default=0)

    _name_date_company_uniq = models.Constraint(
        'unique(name, date, company_id)',
        'This holiday is already defined for this date.',
    )
