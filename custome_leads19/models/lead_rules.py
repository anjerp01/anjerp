# -*- coding: utf-8 -*-
"""Abroad leads, response check and incoming-call owner."""
from datetime import timedelta
import logging


from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

UNWORKED = (False, 'new', 'first_attempt')


class LeadsLogicRules(models.Model):
    _inherit = "leads.logic"

    is_abroad = fields.Boolean(
        string='Abroad Lead', index=True, copy=False, tracking=True,
        help='Tick for a lead living abroad (they usually answer on WhatsApp, not the phone). The lead moves to '
             'the Abroad menu and is left out of the automatic rules: no automatic Ringing Not Responding '
             'after N calls, no RNR popup.')

    def action_mark_abroad(self):
        self.write({'is_abroad': True})
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': _('Abroad'), 'message': _('%s lead(s) moved to the Abroad menu.') % len(self),
                           'type': 'success'}}

    def action_unmark_abroad(self):
        self.write({'is_abroad': False})
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': _('Abroad'), 'message': _('%s lead(s) moved back to Leads.') % len(self),
                           'type': 'success'}}

    def _check_quality_response(self, vals):
        """Changing the Lead Quality (other than to Ringing Not Responding) needs a Response: either written in
        this save, or by this user within the last 30 minutes and after the lead's previous quality change."""
        rec = self
        if (vals.get('lead_quality') or False) == (rec.lead_quality or False):
            return
        for cmd in vals.get('response_ids') or []:
            if isinstance(cmd, (list, tuple)) and cmd and cmd[0] == 0 and \
                    ((cmd[2] or {}).get('comment') or '').strip():
                return
        since = fields.Datetime.now() - timedelta(minutes=30)
        last = self.env['lead.quality.history'].sudo().search(
            [('lead_id', '=', rec.id)], order='change_date desc', limit=1)
        if last and last.change_date and last.change_date > since:
            since = last.change_date
        if self.env['lead.response'].sudo().search_count([
                ('lead_id', '=', rec.id), ('user_id', '=', self.env.uid), ('create_date', '>=', since)]):
            return
        raise UserError(_("Please add a 💬 Response (what happened on the call) before changing the Lead Quality. "
                          "Only Ringing Not Responding can be set without one."))



    def write(self, vals):
        if 'lead_quality' in vals and not self.env.su:
            new_q = vals.get('lead_quality')
            if new_q and new_q != 'not_responding' and len(self) == 1 \
                    and not self.env.context.get('otm_bulk_load') and not self.env.context.get('skip_response_check'):
                self._check_quality_response(vals)
        return super().write(vals)


class LeadCallLogRules(models.Model):
    _inherit = "lead.call.log"

    @api.model_create_multi
    def create(self, vals_list):
        recs = super().create(vals_list)
        if not self.env.context.get('otm_bulk_load'):
            recs._incoming_assign_owner()
        return recs

    def write(self, vals):
        res = super().write(vals)
        if 'call_status' in vals or 'duration' in vals or 'user_id' in vals:
            if not self.env.context.get('otm_bulk_load'):
                self._incoming_assign_owner()
        return res

    def _incoming_assign_owner(self):
        """An incoming call answered by an officer (or a connected call-back to an unowned lead): that officer gets the lead when it is a new
        'Incoming Call Leads' lead or has no owner yet. Leads owned by someone else are left alone."""
        from .call_report import _parse_duration_seconds, _is_connected
        try:
            for log in self.sudo():
                lead, user = log.lead_id, log.user_id
                if not lead or lead.state == 'lost':
                    continue
                # answered incoming call, or a connected call-back (outgoing) on a lead nobody owns yet
                if log.call_type != 'incoming' and not (log.call_type == 'outgoing' and not lead.lead_owner):
                    continue
                if not _is_connected(log.call_status, _parse_duration_seconds(log.duration)):
                    continue
                if not user:
                    _logger.warning('Incoming auto-assign: call %s (lead %s) answered but no officer '
                                    'matched the agent number - check the user\'s Bonvoice/Voxbay number.',
                                    log.id, lead.id)
                    continue
                emp = user.employee_id
                if not emp:
                    _logger.warning('Incoming auto-assign: user %s has no employee - lead %s not assigned.',
                                    user.login, lead.id)
                    continue
                if lead.lead_owner == emp:
                    continue
                incoming_src = lead.leads_source and lead.leads_source.name == 'Incoming Call Leads'
                if lead.lead_owner and not incoming_src:
                    continue
                old = lead.lead_owner
                lead.with_context(urgent_lead_skip=True).write({'lead_owner': emp.id})
                lead.message_post(body=_("Incoming call answered by %(new)s: lead assigned to %(new)s%(old)s.") % {
                    'new': emp.name, 'old': (_(' (was %s)') % old.name) if old else ''})
        except Exception:  # noqa: BLE001 - never block call logging
            _logger.exception('Incoming call auto-assign failed')
