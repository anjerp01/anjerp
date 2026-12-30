# -*- coding: utf-8 -*-
"""Shared checks for the public (provider) endpoints."""
import hmac
import logging
import re

from odoo.http import request

_logger = logging.getLogger(__name__)
TOKEN_KEYS = ('custom_leads_19.webhook_token', 'custom_leads_19.bonvoice_webhook_token')
ALLOW_KEY = 'custom_leads_19.webhook_allow_unsigned'


def unsigned_allowed():
    """Temporary switch for the hours while provider panels are being updated."""
    allowed = request.env['ir.config_parameter'].sudo().get_param(ALLOW_KEY) == '1'
    if allowed:
        _logger.warning('UNAUTHENTICATED webhook accepted (%s=1) on %s - turn this off', ALLOW_KEY, request.httprequest.path)
    return allowed


def token_ok():
    given = request.httprequest.args.get('token') or request.httprequest.headers.get('X-Webhook-Token') or ''
    icp = request.env['ir.config_parameter'].sudo()
    for key in TOKEN_KEYS:
        expected = icp.get_param(key)
        if expected and given and hmac.compare_digest(given.encode(), expected.encode()):
            return True
    return unsigned_allowed()


def forbidden():
    _logger.warning('Webhook rejected (bad or missing token) %s from %s', request.httprequest.path, request.httprequest.remote_addr)
    return request.make_response('forbidden', status=403)


def redact(data):
    """Log-safe copy of a payload: phone numbers and tokens are masked."""
    out = {}
    for k, v in (data or {}).items():
        v = str(v)[:200]
        if 'token' in str(k).lower():
            v = '***'
        elif not any(x in str(k).lower() for x in ('uuid', 'uuld', 'callid', 'call_id', 'url', 'date', 'time')):
            v = re.sub(r'\d{6,}(\d{4})', r'XXXX\1', v)
        out[k] = v
    return out


def web_url(url):
    """Only http(s) links may be stored as a recording URL."""
    url = (url or '').strip()
    return url if url.lower().startswith(('http://', 'https://')) else ''
