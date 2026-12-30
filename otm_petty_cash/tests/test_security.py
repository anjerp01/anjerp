from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestPettyCashSecurity(TransactionCase):

    def setUp(self):
        super().setUp()
        g = 'otm_petty_cash.group_petty_cash_'
        self.user, self.user2, self.acc, self.mgr, self.fin = [
            new_test_user(self.env, login='pc_%s' % n, groups=g + r) for n, r in
            (('u', 'user'), ('u2', 'user'), ('a', 'branch_accountant'),
             ('m', 'branch_manager'), ('f', 'finance_manager'))]
        Branch = self.env['otm.petty.cash.branch']
        self.b1 = Branch.create({'name': 'S1', 'code': 'SX1', 'manager_id': self.mgr.id,
                                 'accountant_id': self.acc.id, 'user_ids': [(6, 0, self.user.ids)]})
        self.b2 = Branch.create({'name': 'S2', 'code': 'SX2', 'user_ids': [(6, 0, self.user2.ids)]})
        Account = self.env['otm.petty.cash.account']
        self.a1 = Account.create({'name': 'Main Cash', 'branch_id': self.b1.id, 'opening_balance': 100000})
        self.a2 = Account.create({'name': 'Main Cash', 'branch_id': self.b2.id, 'opening_balance': 100000})
        self.cat = self.env['otm.petty.cash.category'].create({'name': 'Sec', 'code': 'SECX'})

    def _expense(self, user, amount=1000, **kw):
        return self.env['otm.petty.cash.expense'].with_user(user).create(dict({
            'branch_id': self.b1.id, 'category_id': self.cat.id, 'amount': amount}, **kw))

    def test_workflow_and_locks(self):
        e = self._expense(self.user, 40000)
        for vals in ({'state': 'paid'}, {'approved_by': self.user.id}):
            with self.assertRaises(AccessError):
                e.write(vals)
        with self.assertRaises(AccessError):
            self._expense(self.user, state='approved')
        with self.assertRaises(AccessError):
            self.env['otm.petty.cash.expense'].with_user(self.user).with_context(
                default_state='approved').create(
                {'branch_id': self.b1.id, 'category_id': self.cat.id, 'amount': 5})
        e.action_submit()
        with self.assertRaises(UserError):
            e.write({'amount': 1})
        with self.assertRaises(AccessError):
            e.action_verify()
        e.with_user(self.acc).action_verify()
        with self.assertRaises(AccessError):
            e.with_user(self.mgr).action_approve()       # above manager limit
        e.with_user(self.fin).action_approve()
        with self.assertRaises(AccessError):
            e.action_pay()
        e.with_user(self.acc).action_pay()
        self.assertEqual(self.a1.current_balance, 60000)
        with self.assertRaises(UserError):
            e.with_user(self.acc).action_reset_to_draft()
        with self.assertRaises(UserError):
            e.with_user(self.fin).action_reject()
        self.assertEqual(e.with_user(self.acc).copy().state, 'draft')

    def test_no_self_approval(self):
        e = self._expense(self.fin)
        e.action_submit()
        with self.assertRaises(AccessError):
            e.action_verify()

    def test_balance_and_branch(self):
        with self.assertRaises(AccessError):
            self.a1.with_user(self.acc).write({'current_balance': 10 ** 9})
        with self.assertRaises(AccessError):
            self.env['otm.petty.cash.account'].with_user(self.acc).create(
                {'name': 'X', 'branch_id': self.b1.id, 'opening_balance': 5})
        with self.assertRaises(ValidationError):
            self._expense(self.user, cash_account_id=self.a2.id)
        with self.assertRaises(ValidationError):
            self.env['otm.petty.cash.transfer'].with_user(self.user).create({
                'source_branch_id': self.b1.id, 'source_account_id': self.a2.id,
                'destination_branch_id': self.b2.id, 'destination_account_id': self.a2.id, 'amount': 10})
        r = self.env['otm.petty.cash.receipt'].with_user(self.acc).create({
            'branch_id': self.b1.id, 'account_id': self.a1.id, 'amount': 500, 'received_from': 'HO'})
        r.action_post()
        with self.assertRaises(UserError):
            r.write({'amount': 1})
        with self.assertRaises(AccessError):
            r.action_cancel()
        r.with_user(self.fin).action_cancel()
        self.assertEqual(self.a1.current_balance, 100000)

    def test_bills_and_gst(self):
        att = self.env['ir.attachment'].with_user(self.user).create({'name': 'bill.txt', 'raw': b'x'})
        e = self._expense(self.user, 1000, gst_type='exclusive', gst_percentage=18,
                          tax_amount=1, bill_attachment_ids=[(6, 0, att.ids)])
        self.assertEqual((e.tax_amount, att.res_id), (180, e.id))
        e.action_submit()
        self.assertTrue(att.with_user(self.acc).raw)
        with self.assertRaises(UserError):
            att.with_user(self.user).unlink()
