# -*- coding: utf-8 -*-
from odoo import models
from odoo.exceptions import UserError


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    def _check_petty_cash_locked(self):
        if self.env.su:
            return
        ids = [a.res_id for a in self.sudo()
               if a.res_model == 'otm.petty.cash.expense' and a.res_id]
        expenses = self.env['otm.petty.cash.expense'].sudo().browse(ids).exists()
        if any(e.state != 'draft' for e in expenses):
            raise UserError('Bills of a submitted expense cannot be changed or deleted.')

    def write(self, vals):
        self._check_petty_cash_locked()
        return super().write(vals)

    def unlink(self):
        self._check_petty_cash_locked()
        return super().unlink()
