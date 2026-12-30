"""
Extends:
  - lead.assignment.history  – adds rule/type/team/audit columns
  - leads.logic              – hooks create() for auto-assignment;
                               extends write() for manual reassignment audit
"""

from odoo import models, fields, api, _
import logging

_logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Extend lead.assignment.history
# ---------------------------------------------------------------------------
class LeadAssignmentHistoryExtended(models.Model):
    _inherit = 'lead.assignment.history'

    assigned_team_id = fields.Many2one(
        'lead.team',
        string='Assigned Team',
        ondelete='set null',
        index=True,
    )
    assignment_type = fields.Selection([
        ('all_teams',      'All Teams (Round Robin)'),
        ('selected_teams', 'Selected Teams (Bucket)'),
        ('source_based',   'Source Based'),
        ('manual',         'Manual Reassignment'),
    ], string='Assignment Type')

    # Reassignment audit columns
    old_team_id  = fields.Many2one('lead.team',    string='Previous Team',  ondelete='set null')
    old_owner_id = fields.Many2one('hr.employee',  string='Previous Owner', ondelete='set null')
    new_team_id  = fields.Many2one('lead.team',    string='New Team',       ondelete='set null')
    new_owner_id = fields.Many2one('hr.employee',  string='New Owner',      ondelete='set null')
    changed_by   = fields.Many2one('res.users',    string='Changed By',
                                   default=lambda self: self.env.user)


# ---------------------------------------------------------------------------
# Extend leads.logic
# ---------------------------------------------------------------------------
class LeadsLogicAssignment(models.Model):
    _inherit = 'leads.logic'

    assignment_history_count = fields.Integer(
        string='Assignments',
        compute='_compute_assignment_history_count',
    )

    def _compute_assignment_history_count(self):
        for rec in self:
            rec.assignment_history_count = len(rec.assignment_history_ids)

    # ── Smart-button action ─────────────────────────────────────────────────
    def action_view_assignment_history(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Assignment History'),
            'res_model': 'lead.assignment.history',
            'view_mode': 'list,form',
            'domain': [('lead_id', '=', self.id)],
            'context': {'default_lead_id': self.id},
        }


    @api.model_create_multi
    def create(self, vals_list):
        # no automatic assignment: a lead created without an owner stays unassigned
        for vals in vals_list:
            vals.setdefault('lead_owner', False)
        return super().create(vals_list)

    # ── write() – manual reassignment audit ────────────────────────────────
    def write(self, vals):
        """
        When lead_owner changes manually (not via engine), create a rich
        audit history record that includes old/new team and owner.
        The base leads.py write() is already guarded with
        `skip_assignment_history` context — so when we set that context here
        we own the history record exclusively.
        """
        if 'lead_owner' in vals and not self.env.context.get('skip_assignment_history'):
            # Snapshot old values per record before writing
            snapshots = {}
            for record in self:
                if vals['lead_owner'] != record.lead_owner.id:
                    snapshots[record.id] = {
                        'old_owner': record.lead_owner,
                        'old_team':  record.team_id if hasattr(record, 'team_id') else False,
                    }

            # Delegate to super with skip flag to suppress base write() history
            result = super(LeadsLogicAssignment, self.with_context(
                skip_assignment_history=True
            )).write(vals)

            # Now create our rich history records
            for record in self:
                snap = snapshots.get(record.id)
                if not snap:
                    continue
                record.invalidate_recordset(['team_id'])
                new_team  = record.team_id if hasattr(record, 'team_id') else False
                new_owner = self.env['hr.employee'].browse(vals['lead_owner'])

                self.env['lead.assignment.history'].sudo().create({
                    'lead_id':            record.id,
                    'owner_id':           vals['lead_owner'],
                    'assigned_team_id':   new_team.id  if new_team  else False,
                    'assignment_type':    'manual',
                    'old_team_id':        snap['old_team'].id  if snap['old_team']  else False,
                    'old_owner_id':       snap['old_owner'].id if snap['old_owner'] else False,
                    'new_team_id':        new_team.id  if new_team  else False,
                    'new_owner_id':       vals['lead_owner'],
                    'changed_by':         self.env.uid,
                    'assigned_date':      fields.Datetime.now(),
                    'assigned_by':        self.env.uid,
                })
            return result

        return super().write(vals)
