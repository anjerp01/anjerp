from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestBridgeSecurity(TransactionCase):

    def test_payroll_link_and_sync(self):
        user = self.env['res.users'].create({'name': 'br_emp', 'login': 'br_emp', 'group_ids': [Command.set([
            self.env.ref('base.group_user').id, self.env.ref('otm_leave_attendance.group_employee').id])]})
        emp = self.env['hr.employee'].create({'name': 'br_emp', 'user_id': user.id})
        core = self.env['hr.leave.type'].create({'name': 'BridgePay', 'requires_allocation': False})
        lt = self.env['otm.leave.type'].create({
            'name': 'Br', 'code': 'BRX', 'payroll_leave_type_id': core.id, 'allow_negative_balance': True})
        Request = self.env['otm.leave.request'].with_user(user)
        vals = {'employee_id': emp.id, 'leave_type_id': lt.id, 'reason': 'x',
                'date_from': '2027-05-03', 'date_to': '2027-05-03'}
        with self.assertRaises(AccessError):
            Request.create(dict(vals, payroll_hr_leave_id=1))
        leave = Request.create(vals)
        leave.action_submit_for_approval()
        synced = leave.sudo().payroll_hr_leave_id
        self.assertEqual(synced.state, 'validate')
        leave.action_cancel()
        self.assertEqual(synced.state, 'cancel')
        self.assertFalse(leave.sudo().payroll_hr_leave_id)
