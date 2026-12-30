# -*- coding: utf-8 -*-
from odoo import api, fields, models


class OtmPettyCashBookWizard(models.TransientModel):
    """Generates a chronological cash-book / ledger for one account (or
    every account in a branch) over a date range, combining expenses,
    receipts, replenishments and transfers into a single running-balance
    statement. This single flexible report covers what the spec calls the
    Daily Cash Book, Branch Cash Book, and Cash Ledger — they're the same
    underlying statement at different date-range granularities.
    """
    _name = 'otm.petty.cash.book.wizard'
    _description = 'Petty Cash Book / Ledger Wizard'

    branch_id = fields.Many2one('otm.petty.cash.branch', required=True,
                                 default=lambda self: self.env['otm.petty.cash.branch'].search([], limit=1))
    account_id = fields.Many2one(
        'otm.petty.cash.account', string='Cash Account (leave empty for all in branch)',
        domain="[('branch_id', '=', branch_id)]")
    date_from = fields.Date(required=True, default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_to = fields.Date(required=True, default=fields.Date.context_today)

    def action_print_pdf(self):
        self.ensure_one()
        return self.env.ref('otm_petty_cash.action_report_otm_petty_cash_book').report_action(self)

    def action_export_xlsx(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': '/otm_petty_cash/cash_book/xlsx?wizard_id=%s' % self.id,
            'target': 'self',
        }

    def _get_accounts(self):
        self.ensure_one()
        return self.account_id or self.env['otm.petty.cash.account'].search([('branch_id', '=', self.branch_id.id)])

    def get_ledger_lines(self):
        """Return {account: {'opening': float, 'lines': [...], 'closing': float}}
        for every account in scope, chronologically ordered.
        """
        self.ensure_one()
        result = {}
        for account in self._get_accounts():
            movements = self._get_account_movements(account, self.date_from, self.date_to)
            net_in_range = sum(m['signed_amount'] for m in movements)
            opening = account.current_balance - self._net_movement_after(account, self.date_to)
            opening -= net_in_range  # roll back the in-range movements too, to get true opening
            balance = opening
            lines = []
            for m in movements:
                balance += m['signed_amount']
                lines.append({**m, 'balance': balance})
            result[account] = {'opening': opening, 'lines': lines, 'closing': balance}
        return result

    def _net_movement_after(self, account, date_to):
        """Net signed movement on ``account`` strictly after ``date_to``, so it
        can be subtracted from the live current_balance to reconstruct the
        balance as it stood at the end of the requested range."""
        total = 0.0
        for m in self._get_account_movements(account, fields.Date.add(date_to, days=1), fields.Date.context_today(self)):
            total += m['signed_amount']
        # Movements dated after "today" cannot exist; this also covers same-day edge cases.
        return total

    def _get_account_movements(self, account, date_from, date_to):
        movements = []
        Expense = self.env['otm.petty.cash.expense']
        for e in Expense.search([
            ('cash_account_id', '=', account.id), ('state', '=', 'paid'),
            ('date', '>=', date_from), ('date', '<=', date_to),
        ]):
            movements.append({
                'date': e.date, 'type': 'Expense', 'reference': e.voucher_no,
                'particulars': e.category_id.name or e.description or '',
                'debit': 0.0, 'credit': e.total_amount, 'signed_amount': -e.total_amount,
            })
        Receipt = self.env['otm.petty.cash.receipt']
        for r in Receipt.search([
            ('account_id', '=', account.id), ('state', '=', 'posted'),
            ('date', '>=', date_from), ('date', '<=', date_to),
        ]):
            movements.append({
                'date': r.date, 'type': 'Receipt', 'reference': r.receipt_no,
                'particulars': r.received_from, 'debit': r.amount, 'credit': 0.0,
                'signed_amount': r.amount,
            })
        Replenishment = self.env['otm.petty.cash.replenishment']
        for rep in Replenishment.search([
            ('account_id', '=', account.id), ('state', '=', 'paid'),
            ('create_date', '>=', date_from), ('create_date', '<=', date_to),
        ]):
            movements.append({
                'date': rep.create_date.date(), 'type': 'Replenishment', 'reference': rep.request_no,
                'particulars': rep.reason or '', 'debit': rep.approved_amount, 'credit': 0.0,
                'signed_amount': rep.approved_amount,
            })
        Transfer = self.env['otm.petty.cash.transfer']
        for t in Transfer.search([
            ('source_account_id', '=', account.id), ('state', '=', 'done'),
            ('create_date', '>=', date_from), ('create_date', '<=', date_to),
        ]):
            movements.append({
                'date': t.create_date.date(), 'type': 'Transfer Out', 'reference': t.name,
                'particulars': 'To %s' % t.destination_account_id.display_name,
                'debit': 0.0, 'credit': t.amount, 'signed_amount': -t.amount,
            })
        for t in Transfer.search([
            ('destination_account_id', '=', account.id), ('state', '=', 'done'),
            ('create_date', '>=', date_from), ('create_date', '<=', date_to),
        ]):
            movements.append({
                'date': t.create_date.date(), 'type': 'Transfer In', 'reference': t.name,
                'particulars': 'From %s' % t.source_account_id.display_name,
                'debit': t.amount, 'credit': 0.0, 'signed_amount': t.amount,
            })
        movements.sort(key=lambda m: m['date'])
        return movements
