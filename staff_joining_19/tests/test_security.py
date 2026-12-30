import re

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, new_test_user, tagged

PDF = b'%PDF-1.4 test'


@tagged('post_install', '-at_install')
class TestSecurity(HttpCase):

    def setUp(self):
        super().setUp()
        self.App = self.env['staff.joining.application']
        self.app = self.App.create({
            'full_name': 'Asha', 'email': 'asha@example.com', 'phone': '9876543210',
            'address': 'Kochi', 'aadhaar_number': '123412341234',
            'bank_account_number': '111122223333', 'bank_name': 'Test Bank'})

    def _post(self, url, data, files=None):
        data['csrf_token'] = http.Request.csrf_token(self)
        self.env.flush_all()
        r = self.url_open(url, data=data, files=files)
        self.env.invalidate_all()
        self.assertEqual(r.status_code, 200)
        return r.text

    def test_access(self):
        for groups in ('base.group_user', 'base.group_portal'):
            u = new_test_user(self.env, login=groups, groups=groups)
            with self.assertRaises(AccessError):
                self.App.with_user(u).search_read([])
        hr = new_test_user(self.env, login='hrm', groups='hr.group_hr_manager')
        with self.assertRaises(AccessError):
            self.app.with_user(hr).write({'state': 'approved'})
        with self.assertRaises(UserError):
            self.app.with_user(hr)._do_approve('asha.k')

    def test_approve_by_approver(self):
        u = new_test_user(self.env, login='appr', groups='staff_joining_19.group_staff_joining_admin_approver')
        app = self.app.with_user(u)
        app.action_set_under_review()
        wiz = self.env['staff.joining.approve.wizard'].with_user(u).with_context(
            default_application_id=app.id).create({})
        self.assertEqual(wiz.login, 'asha@example.com')
        wiz.action_confirm_approve()
        self.assertEqual(self.app.state, 'approved')
        self.assertTrue(self.app.user_id and self.app.employee_id)

    def test_update_needs_otp(self):
        self.authenticate(None, None)
        html = self._post('/join/update/find', {'phone': '9876543210', 'email': 'wrong@example.com'})
        self.assertNotIn('Asha', html)
        self.assertFalse(self.env['staff.joining.otp'].search([]))
        self._post('/join/update/submit', {'bank_account_number': '999'})
        self.assertEqual(self.app.bank_account_number, '111122223333')

        self._post('/join/update/find', {'phone': '9876543210', 'email': 'asha@example.com'})
        mail = self.env['mail.mail'].search([('email_to', '=', 'asha@example.com')], limit=1)
        code = re.search(r'<b>(\d{6})</b>', mail.body_html).group(1)
        bad = '000000' if code != '000000' else '000001'
        self.assertIn('Invalid or expired', self._post('/join/update/verify', {'code': bad}))
        html = self._post('/join/update/verify', {'code': code})
        self.assertIn('XXXX3333', html)
        self.assertNotIn('111122223333', html)
        self._post('/join/update/submit', {'location': 'Aluva', 'email': 'evil@example.com'},
                   files={'pan_card': ('p.pdf', PDF)})
        self.assertEqual((self.app.location, self.app.email), ('Aluva', 'asha@example.com'))
        self.assertTrue(self.app.pan_card)
        html = self._post('/join/update/submit', {}, files={'resume': ('x.pdf', b'<html>')})
        self.assertFalse(self.app.resume)
        self.app.action_set_under_review()
        self.env.flush_all()
        self._post('/join/update/submit', {'location': 'Hacked'})
        self.assertEqual(self.app.location, 'Aluva')

    def test_public_submit(self):
        self.authenticate(None, None)
        data = {'full_name': 'B', 'email': 'bad-email', 'phone': '9123456780',
                'address': 'x', 'aadhaar_number': '999988887777'}
        self._post('/join/submit', dict(data))
        self.assertFalse(self.App.search([('phone', '=', '9123456780')]))
        data['email'] = 'b@example.com'
        self.assertIn('Application Submitted', self._post('/join/submit', dict(data)))
        self.assertIn('already exists', self._post('/join/submit', dict(data)))
        for _i in range(2):
            self._post('/join/submit', dict(data))
        self.assertIn('Too many attempts', self._post('/join/submit', dict(data)))
