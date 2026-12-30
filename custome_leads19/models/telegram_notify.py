"""Telegram bot connection: token, chat IDs and test message."""
import logging
from html import escape

import requests

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

P_TOKEN = 'custom_leads_19.telegram_bot_token'
API = 'https://api.telegram.org/bot%s/%s'


def tg_call(token, method, payload=None, timeout=10):
    """Plain HTTP call (no ORM) - safe to use from a post-commit hook."""
    try:
        resp = requests.post(API % (token, method), json=payload or {}, timeout=timeout)
        data = resp.json()
        if not data.get('ok'):
            _logger.warning('Telegram %s failed: %s', method, data.get('description'))
        return data
    except Exception as exc:  # network, JSON, ...
        _logger.warning('Telegram %s error: %s', method, exc)
        return {'ok': False, 'description': str(exc)}


class ResUsers(models.Model):
    _inherit = 'res.users'

    telegram_chat_id = fields.Char(string='Telegram Chat ID', copy=False)
    telegram_username = fields.Char(string='Telegram Username', copy=False,
                                    help='Without @. Used only by "Find my Chat ID".')
    telegram_notify = fields.Boolean(string='Telegram Follow-Up Alerts', default=True)

    def action_send_test_telegram(self):
        self.ensure_one()
        token = self.env['ir.config_parameter'].sudo().get_param(P_TOKEN)
        if not token:
            raise UserError(_('Set the Telegram Bot Token in Settings > Leads first.'))
        if not self.telegram_chat_id:
            raise UserError(_('Enter the Telegram Chat ID (or use "Find my Chat ID") first.'))
        res = tg_call(token, 'sendMessage', {
            'chat_id': self.telegram_chat_id, 'parse_mode': 'HTML',
            'text': '✅ <b>%s</b>, Telegram alerts are connected for Leads follow-ups.' % escape(self.name)})
        if not res.get('ok'):
            raise UserError(_('Telegram said: %s') % res.get('description'))
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': _('Telegram'), 'message': _('Test message sent.'),
                           'type': 'success'}}

    def action_find_telegram_chat_id(self):
        """Officer must first send any message to the bot; we read it via getUpdates."""
        self.ensure_one()
        token = self.env['ir.config_parameter'].sudo().get_param(P_TOKEN)
        if not token:
            raise UserError(_('Set the Telegram Bot Token in Settings > Leads first.'))
        uname = (self.telegram_username or '').strip().lstrip('@').lower()
        if not uname:
            raise UserError(_('Enter the Telegram Username first.'))
        data = tg_call(token, 'getUpdates', {'limit': 100})
        if not data.get('ok'):
            raise UserError(_('Telegram said: %s (if a webhook is set on this bot, use the '
                              'bot only for Leads or type the Chat ID manually)') % data.get('description'))
        for upd in reversed(data.get('result', [])):
            chat = (upd.get('message') or {}).get('chat') or {}
            if (chat.get('username') or '').lower() == uname and chat.get('id'):
                self.telegram_chat_id = str(chat['id'])
                return self.action_send_test_telegram()
        raise UserError(_('No message from @%s found. Ask the officer to open the bot in Telegram, '
                          'press Start and send "hi", then try again.') % uname)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    telegram_bot_token = fields.Char(string='Telegram Bot Token', config_parameter=P_TOKEN)

    def action_telegram_test_me(self):
        self.execute()
        return self.env.user.action_send_test_telegram()
