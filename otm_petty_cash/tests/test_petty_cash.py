# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestOtmPettyCash(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Branch = cls.env['otm.petty.cash.branch']
        cls.Account = cls.env['otm.petty.cash.account']
        cls.Category = cls.env['otm.petty.cash.category']
        cls.Expense = cls.env['otm.petty.cash.expense']
        cls.Receipt = cls.env['otm.petty.cash.receipt']
        cls.Replenishment = cls.env['otm.petty.cash.replenishment']
        cls.Transfer = cls.env['otm.petty.cash.transfer']

        cls.branch_koc = cls.Branch.create({
            'name': 'Kochi Branch', 'code': 'TKOC',
            'auto_approval_limit': 5000.0, 'manager_approval_limit': 25000.0,
        })
        cls.branch_cal = cls.Branch.create({'name': 'Calicut Branch', 'code': 'TCAL'})

        cls.account_koc = cls.Account.create({
            'name': 'Main Cash', 'branch_id': cls.branch_koc.id, 'opening_balance': 10000.0,
        })
        cls.account_cal = cls.Account.create({
            'name': 'Main Cash', 'branch_id': cls.branch_cal.id, 'opening_balance': 5000.0,
        })
        cls.category_travel = cls.Category.create({
            'name': 'Travel', 'code': 'TTRV',
        })
        cls.category_travel_budgeted = cls.Category.create({
            'name': 'Travel (Budgeted)', 'code': 'TTRVB', 'budget_limit': 2000.0,
        })

        # Two users scoped to different branches, to exercise record rules.
        cls.group_user = cls.env.ref('otm_petty_cash.group_petty_cash_user')
        cls.group_head_office = cls.env.ref('otm_petty_cash.group_petty_cash_head_office')

        cls.user_koc = cls.env['res.users'].create({
            'name': 'Kochi User', 'login': 'koc_user', 'email': 'koc_user@example.com',
            'group_ids': [(6, 0, [cls.group_user.id])],
        })
        cls.branch_koc.user_ids = [(4, cls.user_koc.id)]

        cls.user_head_office = cls.env['res.users'].create({
            'name': 'Head Office User', 'login': 'ho_user', 'email': 'ho_user@example.com',
            'group_ids': [(6, 0, [cls.group_head_office.id])],
        })

        # Branch head for Kochi (transfer approval must come from this
        # specific person, not just anyone in the Branch Manager group),
        # and a central Accounts/Finance user who sends transfer payments.
        cls.group_branch_manager = cls.env.ref('otm_petty_cash.group_petty_cash_branch_manager')
        cls.group_finance_manager = cls.env.ref('otm_petty_cash.group_petty_cash_finance_manager')
        cls.user_koc_head = cls.env['res.users'].create({
            'name': 'Kochi Branch Head', 'login': 'koc_head', 'email': 'koc_head@example.com',
            'group_ids': [(6, 0, [cls.group_branch_manager.id])],
        })
        cls.branch_koc.manager_id = cls.user_koc_head.id
        cls.user_accounts = cls.env['res.users'].create({
            'name': 'Accounts User', 'login': 'accounts_user', 'email': 'accounts_user@example.com',
            'group_ids': [(6, 0, [cls.group_finance_manager.id])],
        })

    # ---- balance mutation & workflow ------------------------------------

    def test_opening_balance_seeds_current_balance(self):
        self.assertEqual(self.account_koc.current_balance, 10000.0)

    def test_receipt_increases_balance(self):
        receipt = self.Receipt.create({
            'branch_id': self.branch_koc.id, 'account_id': self.account_koc.id,
            'amount': 5000.0, 'received_from': 'Head Office',
        })
        receipt.action_post()
        self.assertEqual(self.account_koc.current_balance, 15000.0)
        self.assertEqual(receipt.state, 'posted')

    def test_expense_defaults_account_from_branch_on_create(self):
        # branch_koc has exactly one account ("Main Cash"), created in
        # setUpClass, so create() should default it without it being
        # passed explicitly.
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id,
            'category_id': self.category_travel.id, 'amount': 200.0,
        })
        self.assertEqual(expense.cash_account_id, self.account_koc)

    def test_expense_onchange_defaults_account_from_branch(self):
        expense = self.Expense.new({'branch_id': self.branch_koc.id})
        expense._onchange_branch_id()
        self.assertEqual(expense.cash_account_id, self.account_koc)

    # ---- GST calculation -------------------------------------------------

    def test_expense_gst_none_has_no_tax(self):
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 1000.0,
            'gst_type': 'none', 'gst_percentage': 18.0,  # ignored when gst_type is none
        })
        self.assertEqual(expense.tax_amount, 0.0)
        self.assertEqual(expense.total_amount, 1000.0)

    def test_expense_gst_exclusive_adds_tax_on_top(self):
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 1000.0,
            'gst_type': 'exclusive', 'gst_percentage': 18.0,
        })
        self.assertEqual(expense.amount, 1000.0)  # base stays as entered
        self.assertEqual(expense.tax_amount, 180.0)
        self.assertEqual(expense.total_amount, 1180.0)

    def test_expense_gst_inclusive_splits_entered_total(self):
        # Caller passes only 'amount' (the GST-inclusive bill total) and
        # gst_type/gst_percentage, no tax_amount — server should compute it.
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 1180.0,
            'gst_type': 'inclusive', 'gst_percentage': 18.0,
        })
        self.assertAlmostEqual(expense.amount, 1000.0, places=2)
        self.assertAlmostEqual(expense.tax_amount, 180.0, places=2)
        self.assertAlmostEqual(expense.total_amount, 1180.0, places=2)

    def test_expense_gst_onchange_matches_create_time_calculation(self):
        expense = self.Expense.new({
            'branch_id': self.branch_koc.id, 'amount': 1180.0,
            'gst_type': 'inclusive', 'gst_percentage': 18.0,
        })
        expense._onchange_gst()
        self.assertAlmostEqual(expense.amount, 1000.0, places=2)
        self.assertAlmostEqual(expense.tax_amount, 180.0, places=2)

    def test_expense_gst_precomputed_tax_amount_not_recalculated(self):
        # If the caller already supplies tax_amount (e.g. the dashboard's
        # quick-add wizard, which computes client-side), create() must not
        # re-run the GST split on top of an already-split base amount.
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 1000.0, 'tax_amount': 180.0,
            'gst_type': 'inclusive', 'gst_percentage': 18.0,
        })
        self.assertEqual(expense.amount, 1000.0)
        self.assertEqual(expense.tax_amount, 180.0)

    # ---- bill attachments -------------------------------------------------

    def test_expense_supports_multiple_bill_attachments(self):
        att1 = self.env['ir.attachment'].create({'name': 'bill1.pdf', 'datas': 'dGVzdA=='})
        att2 = self.env['ir.attachment'].create({'name': 'bill2.pdf', 'datas': 'dGVzdA=='})
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 500.0,
            'bill_attachment_ids': [(6, 0, [att1.id, att2.id])],
        })
        self.assertEqual(expense.bill_attachment_count, 2)
        self.assertEqual(set(expense.bill_attachment_ids.ids), {att1.id, att2.id})

    def test_expense_auto_approves_under_limit_and_pays(self):
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 1500.0,
        })
        self.assertTrue(expense.voucher_no.startswith('TKOC-PC-'))
        expense.action_submit()
        self.assertEqual(expense.state, 'submitted')
        expense.action_verify()
        # 1500 <= auto_approval_limit (5000) -> should skip straight to approved
        self.assertEqual(expense.state, 'approved')
        expense.action_pay()
        self.assertEqual(expense.state, 'paid')
        self.assertEqual(self.account_koc.current_balance, 8500.0)

    def test_expense_above_auto_limit_requires_explicit_approval(self):
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 8000.0,
        })
        expense.action_submit()
        expense.action_verify()
        # 8000 > auto_approval_limit (5000) -> stays at verified, needs action_approve
        self.assertEqual(expense.state, 'verified')
        expense.action_approve()
        self.assertEqual(expense.state, 'approved')

    def test_expense_pay_requires_approved_state(self):
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 500.0,
        })
        with self.assertRaises(UserError):
            expense.action_pay()  # still draft

    def test_expense_cannot_exceed_category_budget(self):
        # category_travel_budgeted budget_limit = 2000
        expense1 = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel_budgeted.id, 'amount': 1800.0,
        })
        expense1.action_submit()
        expense2 = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel_budgeted.id, 'amount': 500.0,
        })
        with self.assertRaises(ValidationError):
            expense2.action_submit()

    def test_expense_amount_must_be_positive(self):
        with self.assertRaises(Exception):
            self.Expense.create({
                'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
                'category_id': self.category_travel.id, 'amount': -100.0,
            }).flush_recordset()

    def test_account_balance_cannot_go_negative(self):
        with self.assertRaises(ValidationError):
            self.account_koc._add_balance(-999999.0)
        # balance must be unchanged after the aborted attempt
        self.assertEqual(self.account_koc.current_balance, 10000.0)

    # ---- replenishment ----------------------------------------------------

    def test_replenishment_workflow_credits_account(self):
        replenishment = self.Replenishment.create({
            'branch_id': self.branch_koc.id, 'account_id': self.account_koc.id,
            'requested_amount': 3000.0, 'reason': 'Running low ahead of admissions week',
        })
        replenishment.action_submit()
        replenishment.with_user(self.user_koc_head).action_approve(2500.0)  # partial approval
        self.assertEqual(replenishment.approved_amount, 2500.0)
        replenishment.with_user(self.user_accounts).action_pay()
        self.assertEqual(self.account_koc.current_balance, 12500.0)

    def test_replenishment_approve_requires_branch_manager(self):
        replenishment = self.Replenishment.create({
            'branch_id': self.branch_koc.id, 'account_id': self.account_koc.id,
            'requested_amount': 1000.0, 'reason': 'Testing role separation',
        })
        replenishment.action_submit()
        # user_koc is just a branch user, not a Branch Manager
        with self.assertRaises(AccessError):
            replenishment.with_user(self.user_koc).action_approve()
        replenishment.with_user(self.user_koc_head).action_approve()
        self.assertEqual(replenishment.state, 'approved')

    def test_replenishment_pay_requires_accounts_not_branch_manager(self):
        replenishment = self.Replenishment.create({
            'branch_id': self.branch_koc.id, 'account_id': self.account_koc.id,
            'requested_amount': 1000.0, 'reason': 'Testing role separation',
        })
        replenishment.action_submit()
        replenishment.with_user(self.user_koc_head).action_approve()
        # the same Branch Manager who approved must NOT be able to also pay
        with self.assertRaises(AccessError):
            replenishment.with_user(self.user_koc_head).action_pay()
        replenishment.with_user(self.user_accounts).action_pay()
        self.assertEqual(replenishment.state, 'paid')

    def test_replenishment_defaults_account_from_branch_on_create(self):
        replenishment = self.Replenishment.create({
            'branch_id': self.branch_koc.id,
            'requested_amount': 500.0, 'reason': 'Testing account default',
        })
        self.assertEqual(replenishment.account_id, self.account_koc)

    # ---- transfer -----------------------------------------------------

    def test_transfer_defaults_account_from_branch_on_create(self):
        # branch_koc/branch_cal each have exactly one account ("Main Cash"),
        # created in setUpClass, so create() should default both accounts
        # without them being passed explicitly.
        transfer = self.Transfer.create({
            'source_branch_id': self.branch_koc.id,
            'destination_branch_id': self.branch_cal.id,
            'amount': 150.0,
        })
        self.assertEqual(transfer.source_account_id, self.account_koc)
        self.assertEqual(transfer.destination_account_id, self.account_cal)

    def test_transfer_onchange_defaults_account_from_branch(self):
        transfer = self.Transfer.new({'source_branch_id': self.branch_koc.id})
        transfer._onchange_source_branch_id()
        self.assertEqual(transfer.source_account_id, self.account_koc)

    def test_transfer_full_workflow_moves_cash_between_branches(self):
        transfer = self.Transfer.create({
            'source_branch_id': self.branch_koc.id, 'source_account_id': self.account_koc.id,
            'destination_branch_id': self.branch_cal.id, 'destination_account_id': self.account_cal.id,
            'amount': 2000.0, 'reason': 'Calicut needs float for admissions drive',
        })
        transfer.action_submit()
        self.assertEqual(transfer.state, 'submitted')
        transfer.with_user(self.user_koc_head).action_branch_approve()
        self.assertEqual(transfer.state, 'branch_approved')
        self.assertEqual(transfer.branch_approved_by, self.user_koc_head)
        transfer.with_user(self.user_accounts).action_send_payment()
        self.assertEqual(transfer.state, 'done')
        self.assertEqual(transfer.paid_by, self.user_accounts)
        self.assertEqual(self.account_koc.current_balance, 8000.0)
        self.assertEqual(self.account_cal.current_balance, 7000.0)

    def test_transfer_branch_approve_requires_the_branch_head(self):
        transfer = self.Transfer.create({
            'source_branch_id': self.branch_koc.id, 'source_account_id': self.account_koc.id,
            'destination_branch_id': self.branch_cal.id, 'destination_account_id': self.account_cal.id,
            'amount': 500.0,
        })
        transfer.action_submit()
        # user_koc is just a branch user, not the branch's manager_id
        with self.assertRaises(AccessError):
            transfer.with_user(self.user_koc).action_branch_approve()
        # Head Office can still approve as an override
        transfer.with_user(self.user_head_office).action_branch_approve()
        self.assertEqual(transfer.state, 'branch_approved')

    def test_transfer_send_payment_requires_accounts(self):
        transfer = self.Transfer.create({
            'source_branch_id': self.branch_koc.id, 'source_account_id': self.account_koc.id,
            'destination_branch_id': self.branch_cal.id, 'destination_account_id': self.account_cal.id,
            'amount': 500.0,
        })
        transfer.action_submit()
        transfer.with_user(self.user_koc_head).action_branch_approve()
        with self.assertRaises(AccessError):
            transfer.with_user(self.user_koc_head).action_send_payment()
        transfer.with_user(self.user_accounts).action_send_payment()
        self.assertEqual(transfer.state, 'done')

    def test_transfer_same_branch_rejected(self):
        with self.assertRaises(ValidationError):
            self.Transfer.create({
                'source_branch_id': self.branch_koc.id, 'source_account_id': self.account_koc.id,
                'destination_branch_id': self.branch_koc.id, 'destination_account_id': self.account_koc.id,
                'amount': 100.0,
            })

    def test_branch_user_can_request_and_submit_transfer(self):
        # A plain branch user (not manager/accountant/finance) must be able
        # to raise and submit a transfer request for their own branch.
        transfer = self.Transfer.with_user(self.user_koc).create({
            'source_branch_id': self.branch_koc.id, 'source_account_id': self.account_koc.id,
            'destination_branch_id': self.branch_cal.id, 'destination_account_id': self.account_cal.id,
            'amount': 300.0,
        })
        transfer.with_user(self.user_koc).action_submit()
        self.assertEqual(transfer.state, 'submitted')

    # ---- record rules / branch visibility ------------------------------

    def test_branch_user_only_sees_own_branch_expenses(self):
        self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 100.0,
        })
        self.Expense.create({
            'branch_id': self.branch_cal.id, 'cash_account_id': self.account_cal.id,
            'category_id': self.category_travel.id, 'amount': 100.0,
        })
        visible = self.Expense.with_user(self.user_koc).search([])
        self.assertTrue(all(e.branch_id == self.branch_koc for e in visible))

    def test_head_office_user_sees_all_branches(self):
        self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 100.0,
        })
        self.Expense.create({
            'branch_id': self.branch_cal.id, 'cash_account_id': self.account_cal.id,
            'category_id': self.category_travel.id, 'amount': 100.0,
        })
        visible_branches = self.Expense.with_user(self.user_head_office).search([]).mapped('branch_id')
        self.assertIn(self.branch_koc, visible_branches)
        self.assertIn(self.branch_cal, visible_branches)

    # ---- dashboard ------------------------------------------------------

    def test_dashboard_data_reflects_paid_expenses(self):
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 500.0,
        })
        expense.action_submit()
        expense.action_verify()  # auto-approves (under limit)
        expense.action_pay()
        data = self.Expense.get_dashboard_data()
        self.assertGreaterEqual(data['kpi']['today_expense'], 500.0)
        self.assertGreaterEqual(data['kpi']['current_cash'], 0.0)

    def test_dashboard_branch_overview_and_highest_usage(self):
        expense = self.Expense.create({
            'branch_id': self.branch_koc.id, 'cash_account_id': self.account_koc.id,
            'category_id': self.category_travel.id, 'amount': 5000.0,
        })
        expense.action_submit()
        expense.action_verify()  # 5000 <= auto_approval_limit -> auto-approves
        expense.action_pay()
        data = self.Expense.get_dashboard_data()
        branch_ids = [b['id'] for b in data['branch_overview']]
        self.assertIn(self.branch_koc.id, branch_ids)
        self.assertIsNotNone(data['highest_usage_branch'])
        # 5000 comfortably exceeds anything demo data could have paid out
        # for a single branch this month, so this branch is unambiguously
        # the highest regardless of what else exists in the database.
        self.assertEqual(data['highest_usage_branch']['id'], self.branch_koc.id)

    def test_dashboard_tracks_pending_transfers(self):
        transfer = self.Transfer.create({
            'source_branch_id': self.branch_koc.id, 'source_account_id': self.account_koc.id,
            'destination_branch_id': self.branch_cal.id, 'destination_account_id': self.account_cal.id,
            'amount': 400.0,
        })
        transfer.action_submit()
        data = self.Expense.get_dashboard_data()
        self.assertGreaterEqual(data['transfers']['awaiting_branch_approval_count'], 1)
        transfer.with_user(self.user_koc_head).action_branch_approve()
        data = self.Expense.get_dashboard_data()
        self.assertGreaterEqual(data['transfers']['awaiting_payment_count'], 1)

    # ---- post-install hook -------------------------------------------------

    def test_post_init_hook_grants_settings_admins_full_access(self):
        from odoo.addons.otm_petty_cash.hooks import post_init_grant_admin_access

        settings_group = self.env.ref('base.group_system')
        plain_settings_admin = self.env['res.users'].create({
            'name': 'Plain Settings Admin', 'login': 'settings_admin_test',
            'email': 'settings_admin_test@example.com',
            'group_ids': [(6, 0, [settings_group.id])],
        })
        self.assertFalse(plain_settings_admin.has_group('otm_petty_cash.group_petty_cash_administrator'))

        post_init_grant_admin_access(self.env)

        self.assertTrue(plain_settings_admin.has_group('otm_petty_cash.group_petty_cash_administrator'))
        # implied_ids should cascade all the way down
        self.assertTrue(plain_settings_admin.has_group('otm_petty_cash.group_petty_cash_head_office'))
        self.assertTrue(plain_settings_admin.has_group('otm_petty_cash.group_petty_cash_user'))
        # and a non-Settings user must be completely untouched
        self.assertFalse(self.user_koc.has_group('otm_petty_cash.group_petty_cash_administrator'))

