# -*- coding: utf-8 -*-
"""WordPress contact/enquiry form → lead bridge.

Point your WordPress form plugin's webhook/POST-to-URL at:
    https://<your-odoo-domain>/api/wp/callback

Expected JSON body: {"name": "...", "phone": "...", "email": "...",
"course": "..."}. Falls back to leads.sources 'Digital Leads' when no
explicit source is given (matches how the Voxbay/Meta bridges name
their fallback sources).
"""
import json
import logging

from odoo import http
from odoo.http import request

from .security import forbidden, token_ok

_logger = logging.getLogger(__name__)

class WordpressCallbackController(http.Controller):

    @http.route('/api/wp/callback', type='http', auth='public', csrf=False, methods=['POST'])
    def wp_callback(self, **kw):
        if not token_ok():
            return forbidden()
        raw = request.httprequest.get_data()
        if len(raw) > 20000:
            return self._json_response({'status': 'error', 'message': 'Request too large'})
        try:
            data = json.loads(raw.decode())
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            _logger.warning("WP callback: could not parse JSON body.")
            return self._json_response({'status': 'error', 'message': 'Invalid JSON body'})

        def text(*keys):
            for key in keys:
                if data.get(key):
                    return str(data[key]).strip()[:200]
            return ''

        name, phone = text('name'), text('phone', 'phone_number')[:20]
        email, course = text('email', 'email_address'), text('course', 'preferred_course')
        if not name or not phone:
            _logger.warning("WP callback: missing name or phone.")
            return self._json_response({'status': 'error', 'message': 'Both "name" and "phone" are required.'})

        try:
            # only existing sources can be chosen; anything else goes to Digital Leads
            Source = request.env['leads.sources'].sudo()
            source = (Source.search([('name', '=', text('source'))], limit=1) if text('source') else Source) \
                or Source.search([('name', '=', 'Digital Leads')], limit=1) or Source.create({'name': 'Digital Leads'})
            lead = request.env['leads.logic'].sudo().create({
                'name': name,
                'phone_number': phone,
                'email_address': email or False,
                'preferred_course': course or False,
                'leads_source': source.id,
            })
            _logger.info("WP callback: created lead id=%s.", lead.id)
            return self._json_response({'status': 'success', 'lead_id': lead.id})
        except Exception:
            _logger.exception("WP callback: failed to create lead.")
            return self._json_response({'status': 'error', 'message': 'Could not save the enquiry.'})

    @staticmethod
    def _json_response(payload):
        return request.make_response(json.dumps(payload), headers=[('Content-Type', 'application/json')])
