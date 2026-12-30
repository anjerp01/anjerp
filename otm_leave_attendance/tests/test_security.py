from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSecurity(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        def user(login, group, **emp):
            groups = [cls.env.ref('base.group_user').id]
            if group:
                groups.append(cls.env.ref('otm_leave_attendance.%s' % group).id)
            u = cls.env['res.users'].create({'name': login, 'login': login, 'group_ids': [Command.set(groups)]})
            return u, cls.env['hr.employee'].create({'name': login, 'user_id': u.id, **emp})

        cls.hr, cls.hr_emp = user('sec_hr', 'group_hr_manager')
        cls.boss, cls.boss_emp = user('sec_boss', 'group_reporting_manager')
        cls.emp_user, cls.emp = user('sec_emp', 'group_employee', parent_id=cls.boss_emp.id)
        cls.other_user, cls.other = user('sec_other', 'group_employee')
        level = cls.env['otm.approval.level'].create(
            {'name': 'Manager', 'approver_type': 'manager', 'sequence': 1})
        cls.lt = cls.env['otm.leave.type'].create(
            {'name': 'Sec', 'code': 'SEC', 'approval_level_ids': [Command.set(level.ids)]})
        cls.comp_type = cls.env['otm.leave.type'].search([('is_comp_off_type', '=', True)], limit=1) \
            or cls.env['otm.leave.type'].create({'name': 'SecComp', 'code': 'SCO', 'is_comp_off_type': True})
        cls.alloc = cls.env['otm.leave.allocation'].create({
            'employee_id': cls.emp.id, 'leave_type_id': cls.lt.id, 'allocated_days': 10, 'state': 'confirmed'})
        cls.env.company.otm_comp_off_approval_level_ids = [Command.clear()]
        cls.env.company.otm_regularization_approval_level_ids = [Command.clear()]

    def _leave(self, **kw):
        day = fields.Date.add(fields.Date.today(), days=30)
        while day.weekday() > 4:
            day = fields.Date.add(day, days=1)
        vals = {'employee_id': self.emp.id, 'leave_type_id': self.lt.id, 'reason': 'x',
                'date_from': day, 'date_to': day, **kw}
        return self.env['otm.leave.request'].with_user(self.emp_user).create(vals)

    def test_workflow_fields_cannot_be_forged(self):
        for vals in ({'approval_state': 'approved'}, {'allocation_id': self.alloc.id}, {'number_of_days': 500}):
            with self.assertRaises(AccessError):
                self._leave(**vals)
        leave = self._leave()
        for vals in ({'approval_state': 'approved'}, {'number_of_days': 500},
                     {'allocation_id': self.alloc.id}, {'employee_id': self.other.id}):
            with self.assertRaises(AccessError):
                leave.write(vals)
        sneaky = self.env['otm.leave.request'].with_user(self.emp_user).with_context(
            default_approval_state='approved').create({
                'employee_id': self.emp.id, 'leave_type_id': self.lt.id, 'reason': 'x'})
        self.assertEqual(sneaky.approval_state, 'draft')
        with self.assertRaises(AccessError):
            self.env['otm.approval.line'].with_user(self.emp_user).create(
                {'res_model': leave._name, 'res_id': leave.id, 'approver_id': self.emp_user.id})

    def test_normal_leave_flow_and_locks(self):
        leave = self._leave()
        with self.assertRaises(AccessError):
            leave.with_user(self.other_user).action_submit_for_approval()
        leave.action_submit_for_approval()
        self.assertEqual(leave.approval_state, 'in_approval')
        with self.assertRaises(UserError):
            leave.write({'date_to': fields.Date.add(leave.date_to, days=20)})
        with self.assertRaises(UserError):
            leave.action_approve()
        with self.assertRaises(UserError):
            leave.action_reset_to_draft()
        leave.with_user(self.boss).action_approve()
        self.assertEqual(leave.approval_state, 'approved')
        self.assertEqual(self.alloc.balance, 9)
        with self.assertRaises(UserError):
            leave.action_reset_to_draft()
        leave.action_cancel()
        self.assertEqual(self.alloc.balance, 10)
        with self.assertRaises(UserError):
            leave.action_cancel()
        self.assertEqual(self.alloc.balance, 10)

    def test_trail_private(self):
        leave = self._leave()
        leave.action_submit_for_approval()
        Line = self.env['otm.approval.line']
        domain = [('res_model', '=', leave._name), ('res_id', '=', leave.id)]
        self.assertTrue(Line.with_user(self.emp_user).search(domain))
        self.assertTrue(Line.with_user(self.boss).search(domain))
        self.assertFalse(Line.with_user(self.other_user).search(domain))

    def test_comp_off_needs_hr(self):
        CompOff = self.env['otm.comp.off'].with_user(self.emp_user)
        with self.assertRaises(ValidationError):
            CompOff.create({'employee_id': self.emp.id, 'days': 365})
        comp = CompOff.create({'employee_id': self.emp.id, 'days': 1})
        comp.action_submit_for_approval()
        self.assertEqual(comp.approval_state, 'in_approval')
        with self.assertRaises(UserError):
            comp.action_approve()
        comp.sudo().approval_line_ids.approver_id = self.hr
        comp.with_user(self.hr).action_approve()
        self.assertEqual(comp.approval_state, 'approved')
        with self.assertRaises(UserError):
            comp.action_cancel()

    def test_regularization(self):
        theirs = self.env['hr.attendance'].create({
            'employee_id': self.other.id, 'check_in': '2026-12-01 09:00:00', 'check_out': '2026-12-01 10:00:00'})
        Reg = self.env['otm.regularization.request'].with_user(self.emp_user)
        with self.assertRaises(ValidationError):
            Reg.create({'employee_id': self.emp.id, 'attendance_id': theirs.id, 'reason': 'x',
                        'requested_check_out': '2026-12-01 23:00:00'})
        req = Reg.create({'employee_id': self.emp.id, 'reason': 'x',
                          'requested_check_in': '2026-12-02 09:00:00', 'requested_check_out': '2026-12-02 17:00:00'})
        req.action_submit_for_approval()
        self.assertEqual(req.approval_state, 'in_approval')

    def test_no_self_checkout(self):
        mine = self.env['hr.attendance'].create(
            {'employee_id': self.emp.id, 'check_in': fields.Datetime.subtract(fields.Datetime.now(), hours=1)})
        with self.assertRaises(UserError):
            self.env['hr.attendance'].with_user(self.emp_user).action_manual_checkout(mine.id)
