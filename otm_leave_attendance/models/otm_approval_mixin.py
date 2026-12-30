# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class OtmApprovalMixin(models.AbstractModel):
    """Generic, unlimited-level approval workflow engine.

    Any concrete model (hr.leave request in Phase 3, attendance
    regularization in Phase 5, ...) inherits this mixin and only needs to
    implement two small hooks:

      * _get_approval_levels(): return the ordered otm.approval.level
        recordset that applies to this specific record (e.g. read from
        its Leave Type's configured chain).
      * _on_approval_complete() / _on_approval_rejected(): what happens
        once the whole chain is done (e.g. mark the leave as confirmed,
        deduct the balance) - overridden by the concrete model.

    Everything else (submitting, walking the chain one approver at a
    time, rejecting, sending back, the full audit trail) is handled here
    once, so every future approval-driven feature reuses the exact same,
    already-tested engine instead of re-implementing its own state
    machine.
    """
    _name = 'otm.approval.mixin'
    _description = 'Multi-Level Approval Workflow Mixin'

    approval_state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('in_approval', 'In Approval'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('sent_back', 'Sent Back'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, copy=False)

    approval_line_ids = fields.One2many(
        'otm.approval.line', 'res_id',
        domain=lambda self: [('res_model', '=', self._name)],
        string='Approval Trail',
    )

    # --- Hooks concrete models override -----------------------------------
    def _get_approval_levels(self):
        """Return the ordered otm.approval.level recordset that applies
        to this record. Base implementation has no levels (auto-approve);
        concrete models override this to read their own configuration.
        """
        self.ensure_one()
        return self.env['otm.approval.level']

    def _on_approval_complete(self):
        """Hook called once every level has approved. Override in the
        concrete model (e.g. to confirm the leave and deduct balance)."""
        return True

    def _on_approval_rejected(self, line):
        """Hook called when any approver rejects. Override in the
        concrete model (e.g. to release a held leave balance)."""
        return True

    def _resolve_approver(self, level):
        """Resolve a otm.approval.level configuration row to an actual
        res.users for THIS record. Concrete models with an employee_id
        field automatically get manager/department-head resolution;
        override to customize further.
        """
        self.ensure_one()
        if level.approver_type == 'specific_user':
            return level.approver_user_id
        employee = self['employee_id'] if 'employee_id' in self._fields else self.env['hr.employee']
        if level.approver_type == 'manager':
            return employee.parent_id.user_id if employee and employee.parent_id else self.env['res.users']
        if level.approver_type == 'department_head':
            dept_manager = employee.department_id.manager_id if employee and employee.department_id else False
            return dept_manager.user_id if dept_manager else self.env['res.users']
        if level.approver_type == 'group' and level.approver_group_id:
            # all_user_ids (not user_ids): includes people who belong to
            # this group via IMPLICATION too - e.g. an HR Manager should
            # count as an eligible "HR Executive" approver, not just users
            # explicitly, directly assigned to that exact group.
            # never the requester, and only someone with access to the company
            requester = employee.user_id
            company = employee.company_id or self.env.company
            return level.approver_group_id.all_user_ids.filtered(
                lambda u: u != requester and u.active and company in u.company_ids
            ).sorted('id')[:1]
        return self.env['res.users']

    def _notify_current_approver(self):
        """Hook for actual notification (activity/email/Telegram, added in
        later phases). No-op placeholder is intentionally NOT silent: it
        logs an activity via mail.activity.mixin if the concrete model
        supports it, so Phase 1 is already functional end-to-end.
        """
        self.ensure_one()
        line = self._get_current_pending_line()
        if not line or 'activity_schedule' not in dir(self):
            return True
        self.activity_schedule(
            'mail.mail_activity_data_todo',
            summary=_('Approval required: %s') % (line.level_name or self._description),
            user_id=line.approver_id.id,
        )
        return True

    def _get_current_pending_line(self):
        self.ensure_one()
        return self.sudo().approval_line_ids.filtered(lambda l: l.state == 'pending').sorted('sequence')[:1]

    # --- Write protection ----------------------------------------------------
    # Workflow fields change only through the actions below, which check the
    # caller and then use sudo(). env.su cannot be set over RPC; a context
    # flag could, so none is used here.
    def _protected_fields(self):
        return {'approval_state', 'approval_line_ids'}

    def _locked_fields(self):
        """Request content that is frozen once submitted."""
        return set()

    def _is_hr(self):
        return self.env.su or self.env.user.has_group('otm_leave_attendance.group_hr_executive')

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            protected = self._protected_fields()
            self = self.with_context({
                k: v for k, v in self.env.context.items()
                if not (k.startswith('default_') and k[8:] in protected)
            })
            for vals in vals_list:
                for name in protected & set(vals):
                    if vals[name] and not (name == 'approval_state' and vals[name] == 'draft'):
                        raise AccessError(_('"%s" is set by the approval workflow only.') % name)
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if self._protected_fields() & set(vals):
                raise AccessError(_('These fields are set by the approval workflow only.'))
            if 'employee_id' in vals and not self._is_hr() \
                    and any(r.employee_id.id != vals['employee_id'] for r in self):
                raise AccessError(_('Only HR can change the employee of a request.'))
            if self._locked_fields() & set(vals) \
                    and any(r.approval_state not in ('draft', 'sent_back') for r in self):
                raise UserError(_('A submitted request can no longer be edited.'))
        return super().write(vals)

    # --- Permission helpers ----------------------------------------------------
    def _check_owner_or_hr(self):
        self.ensure_one()
        if not self._is_hr() and self.sudo().employee_id.user_id != self.env.user:
            raise AccessError(_('You can only do this on your own request.'))

    def _check_current_approver(self):
        self.ensure_one()
        record = self.sudo()
        line = record._get_current_pending_line()
        if record.approval_state != 'in_approval' or not line:
            raise UserError(_('There is no pending approval step on this record.'))
        if not self.env.su:
            if record.employee_id.user_id == self.env.user:
                raise UserError(_('You cannot act on your own request.'))
            if self.env.user != line.approver_id \
                    and not self.env.user.has_group('otm_leave_attendance.group_administrator'):
                raise UserError(_('You are not the current approver for this record.'))
        return line

    def _auto_approve_without_levels(self):
        return True

    def _fallback_approver(self):
        """An HR Manager (or system admin) other than the requester."""
        self.ensure_one()
        employee = self.sudo().employee_id
        company = employee.company_id or self.env.company
        for xmlid in ('otm_leave_attendance.group_hr_manager', 'base.group_system'):
            users = self.env.ref(xmlid).sudo().all_user_ids.filtered(
                lambda u: u != employee.user_id and u.active and company in u.company_ids)
            if users:
                return users.sorted('id')[:1]
        raise UserError(_('No approver is available. Ask your administrator to assign an HR Manager.'))

    # --- Public workflow actions --------------------------------------------
    def action_submit_for_approval(self):
        for record in self:
            record._check_owner_or_hr()
            rec = record.sudo()
            if rec.approval_state != 'draft':
                raise UserError(_('Only draft records can be submitted for approval.'))
            levels = rec._get_approval_levels()
            if not levels and rec._auto_approve_without_levels():
                rec.approval_state = 'approved'
                rec._on_approval_complete()
                continue
            requester = rec.employee_id.user_id
            steps = []
            for level in levels:
                approver = rec._resolve_approver(level)
                if not approver or approver == requester:
                    approver = rec._fallback_approver()
                steps.append((level.sequence, level.name, approver))
            if not steps:
                steps.append((10, _('HR Approval'), rec._fallback_approver()))
            rec.write({
                'approval_line_ids': [(0, 0, {
                    'res_model': rec._name,
                    'sequence': sequence,
                    'level_name': name,
                    'approver_id': approver.id,
                    'request_user_id': requester.id,
                    'state': 'pending',
                }) for sequence, name, approver in steps],
                'approval_state': 'in_approval',
            })
            rec._notify_current_approver()

    def action_approve(self, comment=None):
        for record in self:
            line = record._check_current_approver()
            rec = record.sudo()
            line.write({'state': 'approved', 'comment': comment, 'action_date': fields.Datetime.now()})
            if rec._get_current_pending_line():
                rec._notify_current_approver()
            else:
                rec.approval_state = 'approved'
                rec._on_approval_complete()

    def action_reject(self, comment=None):
        for record in self:
            line = record._check_current_approver()
            rec = record.sudo()
            line.write({'state': 'rejected', 'comment': comment, 'action_date': fields.Datetime.now()})
            rec.approval_line_ids.filtered(lambda l: l.state == 'pending').write({'state': 'skipped'})
            rec.approval_state = 'rejected'
            rec._on_approval_rejected(line)

    def action_send_back(self, comment=None):
        for record in self:
            line = record._check_current_approver()
            rec = record.sudo()
            line.write({'state': 'sent_back', 'comment': comment, 'action_date': fields.Datetime.now()})
            rec.approval_line_ids.filtered(lambda l: l.state == 'pending').write({'state': 'skipped'})
            rec.approval_state = 'sent_back'

    def action_reset_to_draft(self):
        for record in self:
            record._check_owner_or_hr()
            rec = record.sudo()
            if rec.approval_state not in ('rejected', 'sent_back', 'cancelled'):
                raise UserError(_('Only rejected, sent back or cancelled requests can be reset.'))
            rec.approval_line_ids.unlink()
            rec.approval_state = 'draft'

    def _check_cancel_approved(self):
        raise UserError(_('An approved request cannot be cancelled, its effect is already applied.'))

    def _release_on_cancel(self):
        return True

    def _cancel_message(self):
        return _('Request cancelled.')

    def action_cancel(self):
        for record in self:
            record._check_owner_or_hr()
            rec = record.sudo()
            if rec.approval_state == 'cancelled':
                raise UserError(_('This request is already cancelled.'))
            if rec.approval_state == 'approved':
                record._check_cancel_approved()
                rec._release_on_cancel()
            rec.approval_line_ids.filtered(lambda l: l.state == 'pending').write({'state': 'skipped'})
            rec.approval_state = 'cancelled'
            if 'message_post' in dir(rec):
                rec.message_post(body=rec._cancel_message())
        return True

    def action_cancel_approval(self):
        return self.action_cancel()
