from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestReportSecurity(TransactionCase):

    def test_reports_need_attendance_admin(self):
        user = self.env['res.users'].create({'name': 'rp', 'login': 'rp_user', 'group_ids': [
            Command.set([self.env.ref('base.group_user').id])]})
        Engine = self.env['otm.attendance.report.engine'].with_user(user)
        for call in (lambda: Engine.compute_attendance_log('2026-12-01', '2026-12-01'),
                     lambda: Engine.compute_report('absent', '2026-12-01', '2026-12-01'),
                     lambda: Engine.get_dashboard_data('2026-12-01', '2026-12-01')):
            with self.assertRaises(AccessError):
                call()
        self.env['otm.attendance.report.saved']._cron_generate_daily_reports()
