from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class StaffJoiningApproveWizard(models.TransientModel):
    _name = 'staff.joining.approve.wizard'
    _description = 'Staff Joining Approval Wizard - Create Login'

    application_id = fields.Many2one(
        'staff.joining.application',
        string='Application',
        required=True,
        readonly=True,
    )
    applicant_name = fields.Char(
        related='application_id.full_name',
        string='Applicant',
        readonly=True,
    )
    applicant_email = fields.Char(
        related='application_id.email',
        string='Email',
        readonly=True,
    )
    login = fields.Char(
        string='Login ID',
        required=True,
        help='The username the employee will use to log in.',
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        app = self.env['staff.joining.application'].browse(res.get('application_id'))
        if app and 'login' in fields_list:
            res['login'] = app.email
        return res

    def action_confirm_approve(self):
        self.ensure_one()
        self.application_id._do_approve(self.login)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Approved!'),
                'message': _('Employee created. An invitation to set a password was sent to %s.') % self.application_id.email,
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            },
        }


class StaffJoiningRejectWizard(models.TransientModel):
    _name = 'staff.joining.reject.wizard'
    _description = 'Staff Joining Rejection Wizard'

    application_id = fields.Many2one(
        'staff.joining.application',
        string='Application',
        required=True,
        readonly=True,
    )
    rejection_reason = fields.Text(
        string='Rejection Reason',
        required=True,
    )

    def action_confirm_reject(self):
        self.ensure_one()
        self.application_id._check_approver(['draft', 'under_review'])
        self.application_id.sudo().write({
            'state': 'rejected',
            'rejection_reason': self.rejection_reason,
            'reviewed_by': self.env.user.id,
        })
        return {'type': 'ir.actions.act_window_close'}
