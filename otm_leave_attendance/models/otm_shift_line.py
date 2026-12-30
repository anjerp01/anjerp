# -*- coding: utf-8 -*-
from odoo import fields, models


class OtmShiftLine(models.Model):
    _name = 'otm.shift.line'
    _description = 'Shift Day Line'
    _order = 'weekday'

    shift_id = fields.Many2one('otm.shift', required=True, ondelete='cascade')
    weekday = fields.Selection([
        ('0', 'Monday'),
        ('1', 'Tuesday'),
        ('2', 'Wednesday'),
        ('3', 'Thursday'),
        ('4', 'Friday'),
        ('5', 'Saturday'),
        ('6', 'Sunday'),
    ], required=True)
    is_working = fields.Boolean(string='Working Day', default=True)
    time_from = fields.Float(string='Start Time', default=9.0)
    time_to = fields.Float(string='End Time', default=18.0)

    _shift_weekday_uniq = models.Constraint(
        'unique(shift_id, weekday)',
        'This shift already has a line for that day of the week.',
    )
