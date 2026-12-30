from odoo import fields, models


class LeadsLogicMetaCapi(models.Model):
    _inherit = 'leads.logic'

    meta_leadgen_id = fields.Char(string='Meta Lead ID', index=True, copy=False,
                                  help='The leadgen_id Meta gave this lead.')
