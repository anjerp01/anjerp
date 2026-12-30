# -*- coding: utf-8 -*-
from odoo import api, models
from odoo.exceptions import AccessError, UserError

_CHATTER = {'message_main_attachment_id', 'message_follower_ids', 'message_ids', 'activity_ids'}


class OtmPettyCashGuard(models.AbstractModel):
    """Server-side protection for documents that move cash.

    Users (RPC or UI) can only create drafts and edit drafts. Status and
    approval fields change only through the workflow methods, which check
    the role and then write with sudo().
    """
    _name = 'otm.petty.cash.guard'
    _description = 'Petty Cash Workflow Guard'

    _guard_workflow = ()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if not self.env.su:
            for rec in records:
                # checked after create so that default_* context keys cannot bypass it
                if rec.state != 'draft' or any(rec[f] for f in self._guard_workflow
                                               if f not in ('state', 'requested_by', 'voucher_no',
                                                            'receipt_no', 'request_no', 'name')):
                    raise AccessError('New documents must start as a clean draft.')
                if 'requested_by' in rec._fields and rec.requested_by != self.env.user:
                    raise AccessError('You cannot create a request in another user\'s name.')
        return records

    def write(self, vals):
        if not self.env.su:
            if set(vals) & set(self._guard_workflow):
                raise AccessError('Status and approval fields can only be changed with the workflow buttons.')
            if set(vals) - _CHATTER and any(rec.state != 'draft' for rec in self):
                raise UserError('Only draft documents can be edited.')
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if not self.env.su and any(rec.state != 'draft' for rec in self):
            raise UserError('Only draft documents can be deleted.')

    def _has_role(self, role):
        return self.env.su or self.env.user.has_group('otm_petty_cash.group_petty_cash_%s' % role)

    def _require_role(self, role, message):
        if not self._has_role(role):
            raise AccessError(message)

    def _requesters(self):
        self.ensure_one()
        users = self.create_uid
        if 'requested_by' in self._fields:
            users |= self.requested_by
        if 'submitted_by' in self._fields:
            users |= self.submitted_by
        if 'employee_id' in self._fields:
            users |= self.sudo().employee_id.user_id
        return users

    def _check_not_requester(self):
        # env.su is only true for server code, never for a UI or RPC call
        if not self.env.su and self.env.user in self._requesters():
            raise AccessError('You cannot approve or pay your own request.')

    def _workflow_write(self, vals):
        self.check_access('write')   # record rules of the real user
        self.sudo().write(vals)
