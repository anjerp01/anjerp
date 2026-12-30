# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class OtmPettyCashExpense(models.Model):
    """A single petty cash expense voucher, moving through a configurable
    approval chain: Draft -> Submitted -> Verified -> Approved -> Paid.

    Approval routing is driven by ``otm.petty.cash.branch.auto_approval_limit``
    / ``manager_approval_limit``: amounts at or below the auto limit skip
    straight to Approved on verification by a Branch Accountant; amounts
    above the manager limit require Finance Manager approval instead of
    Branch Manager.
    """
    _name = 'otm.petty.cash.expense'
    _description = 'Petty Cash Expense'
    _inherit = ['otm.petty.cash.guard', 'mail.thread', 'mail.activity.mixin']
    _guard_workflow = ('state', 'voucher_no', 'submitted_by', 'verified_by', 'approved_by', 'approved_date', 'reject_reason')
    _order = 'date desc, id desc'

    voucher_no = fields.Char(readonly=True, copy=False, default='New', tracking=True)
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True, index=True)

    branch_id = fields.Many2one('otm.petty.cash.branch', required=True, tracking=True, index=True)
    company_id = fields.Many2one(related='branch_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one(related='branch_id.currency_id', store=True, readonly=True)
    cash_account_id = fields.Many2one(
        'otm.petty.cash.account', required=True, tracking=True, string='Cash Account',
        domain="[('branch_id', '=', branch_id), ('state', '=', 'active')]", index=True)
    category_id = fields.Many2one('otm.petty.cash.category', required=True, tracking=True, index=True)

    employee_id = fields.Many2one('hr.employee', string='Employee', tracking=True,
                                   help="Employee who incurred or is claiming the expense.")
    partner_id = fields.Many2one('res.partner', string='Vendor', tracking=True)
    description = fields.Text()

    amount = fields.Monetary(
        required=True, tracking=True,
        help="Meaning depends on GST Type: the plain amount (No GST), the "
             "pre-GST base (Exclude GST), or the GST-inclusive bill total "
             "(Include GST) — in the last case this gets split into base + "
             "GST automatically once you enter a GST %.")
    gst_type = fields.Selection([
        ('none', 'No GST'),
        ('exclusive', 'Exclude GST (add on top)'),
        ('inclusive', 'Include GST (already included)'),
    ], default='none', required=True, tracking=True)
    gst_percentage = fields.Float(string='GST %', default=0.0, tracking=True)
    tax_amount = fields.Monetary(
        default=0.0, tracking=True, readonly=True,
        help="Computed automatically from GST Type / GST % — not entered directly.")
    total_amount = fields.Monetary(compute='_compute_total_amount', store=True, tracking=True)

    payment_mode = fields.Selection([
        ('cash', 'Cash'),
        ('upi', 'UPI'),
        ('card', 'Card'),
        ('bank_transfer', 'Bank Transfer'),
    ], default='cash', required=True, tracking=True)

    department = fields.Char()
    project = fields.Char()
    analytic_account_id = fields.Many2one('account.analytic.account', string='Analytic Account')

    bill_attachment_ids = fields.Many2many(
        'ir.attachment', 'otm_petty_cash_expense_attachment_rel', 'expense_id', 'attachment_id',
        string='Bills', help="Attach one or more bills/receipts for this expense.")
    bill_attachment_count = fields.Integer(
        string='Bill Attachments', compute='_compute_attachment_count')

    remarks = fields.Text()

    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('verified', 'Verified'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('paid', 'Paid'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, copy=False, tracking=True, index=True)

    submitted_by = fields.Many2one('res.users', readonly=True, copy=False)
    verified_by = fields.Many2one('res.users', readonly=True, copy=False)
    approved_by = fields.Many2one('res.users', readonly=True, copy=False)
    approved_date = fields.Datetime(readonly=True, copy=False)
    reject_reason = fields.Text(readonly=True, copy=False)

    _amount_positive = models.Constraint('CHECK(amount > 0)', 'Expense amount must be positive.')
    _tax_amount_non_negative = models.Constraint(
        'CHECK(tax_amount >= 0)', 'Tax amount cannot be negative.')
    _gst_percentage_non_negative = models.Constraint(
        'CHECK(gst_percentage >= 0)', 'GST % cannot be negative.')

    @api.depends('amount', 'tax_amount')
    def _compute_total_amount(self):
        for expense in self:
            expense.total_amount = expense.amount + expense.tax_amount

    def _compute_attachment_count(self):
        for expense in self:
            expense.bill_attachment_count = len(expense.bill_attachment_ids)

    @api.onchange('amount', 'gst_type', 'gst_percentage')
    def _onchange_gst(self):
        """Recompute tax_amount (and, for 'inclusive', split the entered
        bill total back into base + GST) whenever the amount, GST type, or
        GST % changes. tax_amount is never typed directly."""
        for expense in self:
            expense._apply_gst_calculation()

    def _apply_gst_calculation(self):
        self.ensure_one()
        if self.gst_type == 'none' or not self.gst_percentage:
            self.tax_amount = 0.0
            return
        rate = self.gst_percentage / 100.0
        if self.gst_type == 'exclusive':
            self.tax_amount = round(self.amount * rate, 2)
        elif self.gst_type == 'inclusive':
            total_entered = self.amount
            base = total_entered / (1 + rate)
            self.amount = round(base, 2)
            self.tax_amount = round(total_entered - base, 2)


    @api.onchange('branch_id')
    def _onchange_branch_id(self):
        self.cash_account_id = self.branch_id.get_default_cash_account() if self.branch_id else False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not self.env.su:
                vals['voucher_no'] = 'New'
            if vals.get('branch_id') and not vals.get('cash_account_id'):
                branch = self.env['otm.petty.cash.branch'].browse(vals['branch_id'])
                account = branch.get_default_cash_account()
                if account:
                    vals['cash_account_id'] = account.id
            if vals.get('gst_type', 'none') != 'none' and 'tax_amount' not in vals:
                # Caller supplied gst_type/gst_percentage/amount but not a
                # pre-computed tax_amount (e.g. XML data, a simple API call) —
                # compute it server-side via the same onchange-style logic.
                # Callers that already computed amount+tax_amount themselves
                # (the dashboard's quick-add wizard) skip this entirely, since
                # re-applying it to an already-split 'inclusive' amount would
                # incorrectly split it a second time.
                temp = self.new(vals)
                temp._apply_gst_calculation()
                vals['tax_amount'] = temp.tax_amount
                vals['amount'] = temp.amount
            if vals.get('voucher_no', 'New') == 'New' and vals.get('branch_id'):
                branch = self.env['otm.petty.cash.branch'].browse(vals['branch_id'])
                vals['voucher_no'] = branch._get_next_voucher_no('expense')
        records = super().create(vals_list)
        records._enforce_gst()
        records._bind_bills()
        return records

    def write(self, vals):
        res = super().write(vals)
        if {'amount', 'tax_amount', 'gst_type', 'gst_percentage'} & set(vals):
            self._enforce_gst()
        if 'bill_attachment_ids' in vals:
            self._bind_bills()
        return res

    def _enforce_gst(self):
        """tax_amount is never trusted from the client (amount is the base)."""
        for e in self:
            expected = 0.0 if e.gst_type == 'none' else round(e.amount * e.gst_percentage / 100.0, 2)
            if abs(e.tax_amount - expected) > 0.011:
                e.tax_amount = expected

    def _bind_bills(self):
        """Link the uploader's own loose files to the expense so approvers can open them."""
        for e in self:
            loose = e.sudo().bill_attachment_ids.filtered(
                lambda a: not a.res_id and a.res_model in (False, self._name)
                and a.create_uid.id == self.env.uid)
            if loose:
                loose.write({'res_model': self._name, 'res_id': e.id})

    @api.constrains('branch_id', 'cash_account_id')
    def _check_account_branch(self):
        for e in self:
            if e.cash_account_id.branch_id != e.branch_id:
                raise ValidationError('The cash account must belong to the selected branch.')

    def action_submit(self):
        for expense in self:
            if expense.state != 'draft':
                raise UserError("Only draft expenses can be submitted.")
            if expense.category_id.budget_limit:
                expense._check_category_budget()
            expense._workflow_write({'state': 'submitted', 'submitted_by': self.env.user.id})

    def _check_category_budget(self):
        """Warn/raise if this expense would exceed the category's monthly budget."""
        self.ensure_one()
        date_from = self.date.replace(day=1)
        domain = [
            ('company_id', '=', self.company_id.id),
            ('category_id', '=', self.category_id.id),
            ('date', '>=', date_from),
            ('state', 'in', ('submitted', 'verified', 'approved', 'paid')),
            ('id', '!=', self.id),
        ]
        rows = self.sudo()._read_group(domain, aggregates=['total_amount:sum'])
        spent = rows[0][0] or 0.0
        if spent + self.total_amount > self.category_id.budget_limit:
            raise ValidationError(
                "This expense would exceed the monthly budget for category '%s' "
                "(limit: %.2f, already committed: %.2f, this voucher: %.2f)." % (
                    self.category_id.name, self.category_id.budget_limit,
                    spent, self.total_amount))

    def action_verify(self):
        """Branch Accountant verification step. Auto-approves when within
        the branch's auto-approval limit."""
        for expense in self:
            if expense.state != 'submitted':
                raise UserError("Only submitted expenses can be verified.")
            expense._require_role('branch_accountant', "Only a Branch Accountant or above can verify.")
            expense._check_not_requester()
            expense._workflow_write({'state': 'verified', 'verified_by': self.env.user.id})
            if expense.total_amount <= expense.branch_id.auto_approval_limit:
                expense._do_approve()

    def action_approve(self):
        for expense in self:
            if expense.state != 'verified':
                raise UserError("Only verified expenses can be approved.")
            if expense.total_amount > expense.branch_id.manager_approval_limit:
                expense._require_role('finance_manager', "This amount needs Finance Manager approval.")
            else:
                expense._require_role('branch_manager', "Only a Branch Manager or above can approve.")
            expense._check_not_requester()
            expense._do_approve()

    def _do_approve(self):
        self.ensure_one()
        if self.category_id.budget_limit:
            self._check_category_budget()
        self._workflow_write({
            'state': 'approved',
            'approved_by': self.env.user.id,
            'approved_date': fields.Datetime.now(),
        })

    def action_reject(self, reason=None):
        for expense in self:
            if expense.state not in ('submitted', 'verified', 'approved'):
                raise UserError("Only submitted, verified or approved expenses can be rejected.")
            expense._require_role('branch_accountant', "Only a Branch Accountant or above can reject.")
            expense._workflow_write({'state': 'rejected', 'reject_reason': reason or expense.reject_reason})

    def action_pay(self):
        for expense in self:
            if expense.state != 'approved':
                raise UserError("Only approved expenses can be paid.")
            expense._require_role('branch_accountant', "Only a Branch Accountant or above can pay.")
            expense._check_not_requester()
            expense.check_access('write')
            expense.cash_account_id._add_balance(-expense.total_amount)
            expense._workflow_write({'state': 'paid'})

    def action_cancel(self):
        for expense in self:
            if expense.state in ('paid', 'cancelled'):
                raise UserError("A paid or cancelled expense cannot be cancelled.")
            if not (expense.state == 'draft' and expense.create_uid == self.env.user):
                expense._require_role('branch_accountant', "Only a Branch Accountant or above can cancel this.")
            expense._workflow_write({'state': 'cancelled'})

    def action_reset_to_draft(self):
        for expense in self:
            if expense.state in ('paid', 'draft'):
                raise UserError("This expense cannot be reset to draft.")
            if not (expense.state in ('rejected', 'cancelled') and expense.create_uid == self.env.user):
                expense._require_role('branch_accountant', "Only a Branch Accountant or above can reset this.")
            expense._workflow_write({
                'state': 'draft', 'verified_by': False, 'approved_by': False, 'approved_date': False})

    def action_view_attachments(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Bills',
            'res_model': 'ir.attachment',
            'view_mode': 'kanban,list,form',
            'domain': [('id', 'in', self.bill_attachment_ids.ids)],
        }

    @api.model
    def get_dashboard_data(self):
        """Aggregate the numbers behind the OWL dashboard using grouped SQL
        aggregates throughout (never `search().mapped()` on the expense
        model) — with the 1M-expense-record scale target from the spec,
        pulling full recordsets into Python just to sum them in-process
        would not hold up, whereas `_read_group` sums push the aggregation
        down to Postgres. Everything still goes through the normal ORM, so
        branch-level record rules apply exactly as they do everywhere
        else: a non-Head-Office user only ever sees their own branches'
        figures.
        """
        today = fields.Date.context_today(self)
        month_start = today.replace(day=1)
        Expense = self.env['otm.petty.cash.expense']
        Branch = self.env['otm.petty.cash.branch']
        Category = self.env['otm.petty.cash.category']

        def sum_total(domain):
            rows = Expense._read_group(domain, aggregates=['total_amount:sum'])
            return rows[0][0] or 0.0

        # Branch count stays small by design (spec target: ~100 branches),
        # so summing branch balances in Python is fine at that scale.
        branches = Branch.search([])
        current_cash = sum(branches.mapped('current_balance'))

        posted_states = ('approved', 'paid')
        month_expenses_domain = [('date', '>=', month_start), ('state', 'in', posted_states)]

        today_total = sum_total([('date', '=', today), ('state', 'in', posted_states)])
        month_total = sum_total(month_expenses_domain)

        pending_count = Expense.search_count([('state', 'in', ('submitted', 'verified'))])
        approved_count = Expense.search_count(
            [('state', '=', 'approved'), ('date', '>=', month_start)])
        rejected_count = Expense.search_count(
            [('state', '=', 'rejected'), ('write_date', '>=', month_start)])

        budget_categories = Category.search([('budget_limit', '>', 0)])
        budget_total = sum(budget_categories.mapped('budget_limit'))
        budget_spent = sum_total([
            ('category_id', 'in', budget_categories.ids),
            ('date', '>=', month_start),
            ('state', 'in', ('submitted', 'verified', 'approved', 'paid')),
        ])

        category_rows = Expense._read_group(
            month_expenses_domain, groupby=['category_id'], aggregates=['total_amount:sum'],
            order='total_amount:sum desc')
        category_data = [
            {'label': cat.name if cat else 'Uncategorized', 'value': total}
            for cat, total in category_rows if total
        ]

        branch_rows = Expense._read_group(
            month_expenses_domain, groupby=['branch_id'], aggregates=['total_amount:sum'],
            order='total_amount:sum desc')
        branch_expense_by_id = {branch.id: total for branch, total in branch_rows if branch}
        branch_data = [
            {'label': branch.name if branch else 'Unknown', 'value': total}
            for branch, total in branch_rows if total
        ]

        # Per-branch overview: balance + this month's usage side by side,
        # sorted by usage so the highest-spending branch sorts first.
        branch_overview = sorted([
            {
                'id': branch.id,
                'name': branch.name,
                'code': branch.code,
                'balance': branch.current_balance,
                'month_expense': branch_expense_by_id.get(branch.id, 0.0),
            }
            for branch in branches
        ], key=lambda r: r['month_expense'], reverse=True)
        highest_usage_branch = branch_overview[0] if branch_overview and branch_overview[0]['month_expense'] else None
        # If this user only ever sees one branch (a normal branch-scoped
        # user, not Head Office/Finance), the dashboard's "Request
        # Transfer" button can default the source branch to it.
        own_branch_id = branches[0].id if len(branches) == 1 else None

        six_months_start = (month_start - relativedelta(months=5))
        trend_rows = Expense._read_group(
            [('date', '>=', six_months_start), ('state', 'in', posted_states)],
            groupby=['date:month'], aggregates=['total_amount:sum'], order='date:month asc')
        trend_data = [
            {'label': label.strftime('%b %Y') if label else '', 'value': total}
            for label, total in trend_rows
        ]

        recent = Expense.search([], order='create_date desc', limit=8)
        recent_data = [{
            'id': e.id, 'voucher_no': e.voucher_no, 'branch': e.branch_id.name,
            'category': e.category_id.name, 'amount': e.total_amount, 'state': e.state,
        } for e in recent]

        pending = Expense.search(
            [('state', 'in', ('submitted', 'verified'))], order='date desc', limit=8)
        pending_data = [{
            'id': e.id, 'voucher_no': e.voucher_no, 'branch': e.branch_id.name,
            'amount': e.total_amount, 'state': e.state,
        } for e in pending]

        # Transfer requests: branch -> branch head -> Accounts pipeline.
        Transfer = self.env['otm.petty.cash.transfer']
        transfers_awaiting_branch = Transfer.search(
            [('state', '=', 'submitted')], order='create_date desc', limit=8)
        transfers_awaiting_payment = Transfer.search(
            [('state', '=', 'branch_approved')], order='create_date desc', limit=8)
        transfer_data = {
            'awaiting_branch_approval_count': Transfer.search_count([('state', '=', 'submitted')]),
            'awaiting_payment_count': Transfer.search_count([('state', '=', 'branch_approved')]),
            'done_this_month_count': Transfer.search_count(
                [('state', '=', 'done'), ('write_date', '>=', month_start)]),
            'awaiting_branch_approval': [{
                'id': t.id, 'name': t.name, 'source': t.source_branch_id.name,
                'destination': t.destination_branch_id.name, 'amount': t.amount,
            } for t in transfers_awaiting_branch],
            'awaiting_payment': [{
                'id': t.id, 'name': t.name, 'source': t.source_branch_id.name,
                'destination': t.destination_branch_id.name, 'amount': t.amount,
            } for t in transfers_awaiting_payment],
        }

        # Replenishment (fund refill) requests: branch -> Branch Manager
        # approval -> Accounts payment pipeline, same shape as transfers.
        Replenishment = self.env['otm.petty.cash.replenishment']
        replenishments_awaiting_approval = Replenishment.search(
            [('state', '=', 'submitted')], order='create_date desc', limit=8)
        replenishments_awaiting_payment = Replenishment.search(
            [('state', '=', 'approved')], order='create_date desc', limit=8)
        replenishment_data = {
            'awaiting_approval_count': Replenishment.search_count([('state', '=', 'submitted')]),
            'awaiting_payment_count': Replenishment.search_count([('state', '=', 'approved')]),
            'paid_this_month_count': Replenishment.search_count(
                [('state', '=', 'paid'), ('write_date', '>=', month_start)]),
            'awaiting_approval': [{
                'id': r.id, 'name': r.request_no, 'branch': r.branch_id.name,
                'amount': r.requested_amount,
            } for r in replenishments_awaiting_approval],
            'awaiting_payment': [{
                'id': r.id, 'name': r.request_no, 'branch': r.branch_id.name,
                'amount': r.approved_amount,
            } for r in replenishments_awaiting_payment],
        }

        currency = self.env.company.currency_id
        return {
            'currency_id': currency.id,
            'kpi': {
                'current_cash': current_cash,
                'today_expense': today_total,
                'month_expense': month_total,
                'pending_approval': pending_count,
                'approved_this_month': approved_count,
                'rejected_this_month': rejected_count,
                'budget_remaining': budget_total - budget_spent,
                'budget_total': budget_total,
            },
            'category_data': category_data,
            'branch_data': branch_data,
            'branch_overview': branch_overview,
            'own_branch_id': own_branch_id,
            'highest_usage_branch': highest_usage_branch,
            'trend_data': trend_data,
            'recent': recent_data,
            'pending': pending_data,
            'transfers': transfer_data,
            'replenishments': replenishment_data,
        }
