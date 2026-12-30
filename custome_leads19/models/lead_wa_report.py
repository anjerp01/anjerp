# -*- coding: utf-8 -*-
"""Daily leads report to the director / team leads on WhatsApp (Meta WhatsApp Cloud API).

Meta only allows a business to start a chat with an APPROVED TEMPLATE. So the report goes as a template with
two variables ({{1}} = date, {{2}} = the report in one line, parts separated by ' | '). If no template name is
set the report is sent as normal text, which Meta delivers only to numbers that wrote to the business number
in the last 24 hours."""
import logging
import re
from datetime import timedelta

import pytz
import requests

from odoo import _, api, fields, models
from .security_utils import ensure_groups
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

P = 'custom_leads_19.wa_report_'
GRAPH = 'https://graph.facebook.com/v21.0/%s/messages'
BUCKETS = [(0.25, '15 min'), (0.5, '30 min'), (1.0, '1 hr'), (2.0, '2 hr')]



class LeadsLogicWaReport(models.Model):
    _inherit = 'leads.logic'

    @api.model
    def _wa_report_data(self):
        R = self.with_context(tz=self._rd_tzname())
        today = str(fields.Date.context_today(R))
        s, e = self._rd_utc(today), self._rd_utc(today, end=True)
        dom = [('create_date', '>=', s), ('create_date', '<', e)]
        created = self.search_count(dom)
        assigned = self.search_count(dom + [('first_assigned_dt', '!=', False)])
        called = {}
        for hrs, label in BUCKETS:
            called[label] = self.search_count(dom + [('first_called_dt', '!=', False),
                                                     ('call_delay_hrs', '<=', hrs)])
        called_any = self.search_count(dom + [('first_called_dt', '!=', False)])
        rnr = len(self.env['lead.quality.history'].sudo()._read_group(
            [('lead_quality', '=', 'not_responding'), ('change_date', '>=', s), ('change_date', '<', e)],
            ['lead_id'], ['__count']))
        att = self.sudo()._tgrep_attendance()
        sm = self.sudo()._summary_data()
        officers = [o for o in sm['officers'] if o['calls'] or o['adm']]
        officers.sort(key=lambda o: (-o['adm'], -o['connected'], -o['calls']))
        return {'date': today, 'created': created, 'assigned': assigned, 'called': called,
                'not_called': created - called_any, 'rnr': rnr, 'officers': officers,
                'calls': sm['calls'], 'connected': sm['connected'], 'admissions': sm['admissions'], 'att': att}
