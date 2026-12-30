# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class OtmCompOff(models.Model):
    """One earned Comp Off credit (audit trail of how a Comp Off balance
    was built up). Approval reuses the Phase 1 engine exactly like Leave
    Request and Regularization; approval doesn't create a NEW balance
    model - it tops up the allocation of whichever otm.leave.type has
    is_comp_off_type=True (Phase 3's existing allocation/balance/
    Leave Request machinery is reused unchanged for actually SPENDING the
    credit).
    """
    _name = 'otm.comp.off'
    _description = 'Comp Off Credit'
    _inherit = ['otm.approval.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'earned_date desc, id desc'

    employee_id = fields.Many2one(
        'hr.employee', required=True, tracking=True,
        default=lambda self: self.env.user.employee_id,
    )
    earned_date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    earned_reason = fields.Selection([
        ('holiday_worked', 'Holiday Working'),
        ('week_off_worked', 'Week Off Working'),
        ('overtime_worked', 'Overtime Working'),
        ('manual', 'Manual'),
    ], required=True, default='manual', tracking=True)
    days = fields.Float(required=True, default=1.0, tracking=True)
    expiry_date = fields.Date(help='This credit is no longer usable after this date once approved.')
    source_attendance_id = fields.Many2one(
        'hr.attendance', string='Source Attendance Record', readonly=True, copy=False,
    )
    company_id = fields.Many2one('res.company', related='employee_id.company_id', store=True)
    is_expired = fields.Boolean(compute='_compute_is_expired', store=True)
    can_approve = fields.Boolean(compute='_compute_can_approve')

    _source_attendance_uniq = models.Constraint(
        'unique(source_attendance_id)',
        'A Comp Off credit has already been generated for this attendance record.',
    )

    def _protected_fields(self):
        return super()._protected_fields() | {'source_attendance_id', 'is_expired'}

    def write(self, vals):
        # credits generated from attendance keep their computed values
        if not self.env.su and not self._is_hr() and {'days', 'earned_date', 'earned_reason', 'expiry_date'} & set(vals) \
                and any(c.sudo().source_attendance_id for c in self):
            raise AccessError(_('Only HR can change a Comp Off generated from attendance.'))
        return super().write(vals)

    @api.constrains('days')
    def _check_days_range(self):
        for comp_off in self:
            if not 0 < comp_off.days <= 31:
                raise ValidationError(_('Comp Off days must be more than 0 and at most 31.'))

    @api.depends('expiry_date')
    def _compute_is_expired(self):
        today = fields.Date.context_today(self)
        for comp_off in self:
            comp_off.is_expired = bool(comp_off.expiry_date and comp_off.expiry_date < today)

    def _compute_can_approve(self):
        for comp_off in self:
            line = comp_off._get_current_pending_line()
            comp_off.can_approve = bool(line and line.approver_id == self.env.user)

    def _get_comp_off_leave_type(self):
        self.ensure_one()
        return self.env['otm.leave.type'].search([
            ('is_comp_off_type', '=', True),
            ('company_id', '=', self.employee_id.company_id.id),
        ], limit=1)

    # --- Mixin hooks -----------------------------------------------------------
    def _get_approval_levels(self):
        self.ensure_one()
        return self.employee_id.company_id.otm_comp_off_approval_level_ids.sorted('sequence')

    def _on_approval_complete(self):
        super()._on_approval_complete()
        for comp_off in self:
            leave_type = comp_off._get_comp_off_leave_type()
            if not leave_type:
                comp_off.message_post(body=_(
                    'Approved, but no Leave Type is marked "Used for Comp Off" - '
                    'no balance was credited. Configure one in Leave Types.'
                ))
                continue
            allocation = self.env['otm.leave.allocation'].search([
                ('employee_id', '=', comp_off.employee_id.id),
                ('leave_type_id', '=', leave_type.id),
                ('state', '=', 'confirmed'),
                ('date_to', '>=', fields.Date.context_today(self)),
            ], order='date_to', limit=1)
            # sudo(): only HR Executives+ have create/write access to
            # otm.leave.allocation, but a Comp Off credit can legitimately
            # be approved by someone below that level (or even auto-approve
            # at submission if no approval chain is configured for it) -
            # the approval workflow itself is the real authorization gate,
            # already enforced before this hook ever runs.
            if allocation:
                allocation.sudo().write({'allocated_days': allocation.allocated_days + comp_off.days})
            else:
                self.env['otm.leave.allocation'].sudo().create({
                    'employee_id': comp_off.employee_id.id,
                    'leave_type_id': leave_type.id,
                    'allocated_days': comp_off.days,
                    'date_from': comp_off.earned_date,
                    'date_to': comp_off.expiry_date,
                    'state': 'confirmed',
                })
            comp_off.message_post(body=_('Comp Off approved: %.2f day(s) credited.') % comp_off.days)
        return True

    def _on_approval_rejected(self, line):
        super()._on_approval_rejected(line)
        self.message_post(body=_(
            'Comp Off request rejected by %s.%s'
        ) % (line.approver_id.name, (' ' + line.comment) if line.comment else ''))
        return True

    def action_submit_for_approval(self):
        for comp_off in self:
            if comp_off.is_expired:
                raise UserError(_('This Comp Off credit has already expired.'))
        result = super().action_submit_for_approval()
        for comp_off in self:
            comp_off.message_post(body=_('Comp Off request submitted for approval.'))
        return result

    def _compute_display_name(self):
        for comp_off in self:
            employee_name = comp_off.employee_id.name or _('Unknown Employee')
            date_label = fields.Date.to_string(comp_off.earned_date) if comp_off.earned_date else ''
            comp_off.display_name = f"{employee_name} - {date_label}".strip(' -')

    def _locked_fields(self):
        return {'earned_date', 'earned_reason', 'days', 'expiry_date'}

    def _auto_approve_without_levels(self):
        return False

    def _cancel_message(self):
        return _('Comp Off request cancelled.')
