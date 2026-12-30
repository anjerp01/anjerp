import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import consteq, hmac

OTP_MINUTES = 10
OTP_MAX_ATTEMPTS = 5


class StaffJoiningThrottle(models.Model):
    _name = 'staff.joining.throttle'
    _description = 'Staff Joining Rate Limit'

    key = fields.Char(required=True, index=True)

    @api.model
    def _allow(self, key, limit, minutes):
        """Record a hit and return False once the limit is reached."""
        since = fields.Datetime.now() - timedelta(minutes=minutes)
        if self.sudo().search_count([('key', '=', key), ('create_date', '>=', since)]) >= limit:
            return False
        self.sudo().create({'key': key})
        return True

    @api.autovacuum
    def _gc_throttle(self):
        self.sudo().search([('create_date', '<', fields.Datetime.now() - timedelta(days=1))]).unlink()


class StaffJoiningOtp(models.Model):
    _name = 'staff.joining.otp'
    _description = 'Staff Joining One Time Code'

    application_id = fields.Many2one('staff.joining.application', required=True, ondelete='cascade')
    code_hash = fields.Char(required=True)
    expires_at = fields.Datetime(required=True)
    attempts = fields.Integer(default=0)
    used = fields.Boolean(default=False)

    @api.model
    def _hash(self, application_id, code):
        return hmac(self.env(su=True), 'staff_joining_otp', (application_id, code))

    @api.model
    def _issue(self, application):
        """Create a new code, void older ones and queue the email."""
        self.sudo().search([('application_id', '=', application.id), ('used', '=', False)]).write({'used': True})
        code = '%06d' % secrets.randbelow(1000000)
        otp = self.sudo().create({
            'application_id': application.id,
            'code_hash': self._hash(application.id, code),
            'expires_at': fields.Datetime.now() + timedelta(minutes=OTP_MINUTES),
        })
        company = self.env.company.sudo()
        self.env['mail.mail'].sudo().create({
            'subject': 'Your verification code',
            'email_to': application.email,
            'email_from': company.email_formatted or False,
            'body_html': '<p>Your verification code is <b>%s</b>. It expires in %s minutes.</p>' % (code, OTP_MINUTES),
            'auto_delete': True,
        })
        # queued, so response time does not reveal whether an application exists
        self.env.ref('mail.ir_cron_mail_scheduler_action').sudo()._trigger()
        return otp

    def _verify(self, code):
        self.ensure_one()
        if self.used or self.attempts >= OTP_MAX_ATTEMPTS or self.expires_at < fields.Datetime.now():
            return False
        self.attempts += 1
        if not consteq(self.code_hash, self._hash(self.application_id.id, code)):
            return False
        self.used = True
        return True

    @api.autovacuum
    def _gc_otp(self):
        self.sudo().search([('expires_at', '<', fields.Datetime.now() - timedelta(days=1))]).unlink()
