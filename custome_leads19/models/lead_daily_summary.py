# -*- coding: utf-8 -*-
"""Today's figures, used by the report templates and manager Telegram updates."""
import logging
from datetime import timedelta
from html import escape

from odoo import _, api, fields, models
from .security_utils import ensure_groups
from odoo.exceptions import UserError


_logger = logging.getLogger(__name__)

MAX_OFFICERS = 40



class LeadsLogicDailySummary(models.Model):
    _inherit = 'leads.logic'

    @api.model
    def _summary_data(self):
        """Today's numbers (local day)."""
        R = self.env['otm.lead.reports'].with_context(tz=self._rd_tzname())
        today = str(fields.Date.context_today(R))
        f = {'date_from': today, 'date_to': today}
        s, e = self._rd_utc(today), self._rd_utc(today, end=True)
        now = fields.Datetime.now()
        card = R._r_officer_scorecard(f)
        adm = {}
        for emp, n in self._read_group([('admission_status', '=', True), ('admission_date', '>=', s),
                                        ('admission_date', '<', e)], ['lead_owner'], ['__count']):
            adm[emp.name if emp else '(none)'] = n
        names = {r['name'] for r in card['rows']} | set(adm)
        officers = []
        for n in names:
            r = next((x for x in card['rows'] if x['name'] == n), {})
            officers.append({'name': n, 'calls': r.get('calls', 0), 'connected': r.get('connected', 0),
                             'secs': r.get('secs', 0), 'fover': r.get('fover', 0), 'adm': adm.get(n, 0)})
        officers.sort(key=lambda x: (-x['adm'], -x['calls']))
        return {
            'date': today,
            'new': self.search_count([('create_date', '>=', s), ('create_date', '<', e)]),
            'calls': card['totals'].get('calls', 0), 'connected': card['totals'].get('connected', 0),
            'secs': card['totals'].get('secs', 0),
            'uncalled_today': self.search_count([('create_date', '>=', s), ('create_date', '<', e),
                                                 ('first_called_dt', '=', False), ('state', '!=', 'lost')]),
            'unassigned': self.search_count([('lead_owner', '=', False), ('state', '!=', 'lost'),
                                             ('create_date', '>=', now - timedelta(days=7))]),
            'missed_fu': self.env['lead.followup'].search_count([('status', '=', 'scheduled'),
                                                                 ('next_followup_date', '<', now)]),
            'admissions': sum(adm.values()), 'officers': officers,
        }
