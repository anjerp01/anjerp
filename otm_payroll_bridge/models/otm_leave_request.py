# -*- coding: utf-8 -*-
from odoo import _, fields, models


class OtmLeaveRequest(models.Model):
    _inherit = 'otm.leave.request'

    payroll_hr_leave_id = fields.Many2one(
        'hr.leave', string='Payroll Time Off Record', readonly=True, copy=False,
        help='The matching core Time Off record created automatically so '
             'Payroll (hr_payroll_community) reflects this approved leave. '
             'Only created if this request\'s Leave Type has a Payroll '
             'Time Off Type configured (Configuration > Leave Types).',
    )

    def _protected_fields(self):
        return super()._protected_fields() | {'payroll_hr_leave_id'}

    def _on_approval_complete(self):
        result = super()._on_approval_complete()
        for request in self:
            request._sync_to_payroll_leave()
        return result

    def action_cancel(self):
        result = super().action_cancel()
        for request in self.sudo():
            request._retract_payroll_leave()
        return result

    def _sync_to_payroll_leave(self):
        """Create a matching, pre-approved core hr.leave record so
        hr_payroll_community's existing worked-days logic (which reads
        employee.list_leaves() / employee.get_work_days_data(), both core
        methods backed by hr.leave - NOT our otm.leave.request) picks
        up this approved leave correctly, without touching
        hr_payroll_community's own code at all.
        """
        self.ensure_one()
        payroll_type = self.leave_type_id.payroll_leave_type_id
        if not payroll_type:
            return  # this Leave Type isn't mapped to payroll - by design, not an oversight
        if self.payroll_hr_leave_id and self.payroll_hr_leave_id.exists():
            return  # already synced (e.g. re-approval after a send-back)

        # KNOWN SCOPE LIMIT (v1): this syncs full-day date ranges only.
        # otm.leave.request's half-day (day_type) and hourly (is_hourly)
        # modes aren't translated to core hr.leave's own half-day/hourly
        # fields (request_unit_half, request_hour_from/to, etc.) - a
        # half-day request here still syncs as a FULL day on the payroll
        # side, which would overstate the leave taken. Fine for the
        # common case (Casual/Sick/Privilege Leave, which are rarely
        # taken as half-days), but flag this if a Leave Type that's
        # heavily used for half-day/hourly leave gets mapped to payroll -
        # that needs an extension to this method, not silent mismapping.

        # sudo(): the calling user (employee/manager) has no create access
        # to hr.leave in most Payroll setups - this bridge's own approval
        # workflow (already enforced by otm.approval.mixin before this
        # hook ever runs) is the real authorization gate, not raw ORM
        # access to a model this bridge doesn't otherwise expose.
        #
        # with_context(...): two core hr.leave constraints would otherwise
        # block this, both confirmed by reading hr_holidays source directly:
        #   - _check_date_state raises "This modification is not allowed
        #     in the current state" for any record ending up with
        #     state in (validate1, validate) - creating one PRE-APPROVED
        #     hits this the same as editing an already-approved one would.
        #   - _check_date's dashboard_warning_message check can flag an
        #     allocation shortfall - irrelevant here since Leave &
        #     Attendance's own allocations (not core hr.leave.allocation)
        #     are the real source of balance truth for this leave type
        #     (see the "Requires allocation = No" setup note in the
        #     manifest description).
        leave = self.env['hr.leave'].sudo().with_context(
            leave_skip_state_check=True,
            leave_skip_date_check=True,
        ).create({
            'employee_id': self.employee_id.id,
            'holiday_status_id': payroll_type.id,
            'request_date_from': self.date_from,
            'request_date_to': self.date_to,
            'name': _('Synced from Leave & Attendance: %s') % self.leave_type_id.name,
            'state': 'validate',
        })
        self.payroll_hr_leave_id = leave.id

    def _retract_payroll_leave(self):
        self.ensure_one()
        leave = self.payroll_hr_leave_id
        if leave and leave.exists():
            leave.sudo().with_context(
                leave_skip_state_check=True,
                leave_skip_date_check=True,
            ).write({'state': 'cancel'})
            self.payroll_hr_leave_id = False
