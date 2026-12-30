{
    'name': 'Otomater Petty Cash Management',
    'version': '19.0.1.1.0',
    'category': 'Accounting/Accounting',
    'summary': 'Multi-branch petty cash management with approval workflow, '
               'budget control, and audit trail',
    'description': """
Otomater Petty Cash Management
===============================

Production petty cash management built for multi-branch, multi-company
organizations. Every cash account, expense, receipt, replenishment and
transfer is scoped to a branch, with configurable approval limits,
branch-wise voucher numbering, and full chatter/audit history.
""",
    'author': 'Otomater',
    'company': 'Otomater',
    'website': 'https://otomater.com',
    'license': 'OPL-1',
    'depends': [
        'base',
        'mail',
        'account',
        'hr',
    ],
    'data': [
        # security: groups before rules before access
        'security/otm_petty_cash_groups.xml',
        'security/otm_petty_cash_security.xml',
        'security/ir.model.access.csv',
        # sequences
        'data/otm_petty_cash_sequence_data.xml',
        # wizard views before the menu file that references its action
        'wizard/otm_petty_cash_book_wizard_views.xml',
        # reports (actions) before the menu file
        'report/otm_petty_cash_expense_voucher_report.xml',
        'report/otm_petty_cash_expense_register_report.xml',
        'report/otm_petty_cash_book_report.xml',
        # views/actions before the menu file that references their actions
        'views/otm_petty_cash_branch_views.xml',
        'views/otm_petty_cash_account_views.xml',
        'views/otm_petty_cash_category_views.xml',
        'views/otm_petty_cash_expense_views.xml',
        'views/otm_petty_cash_receipt_views.xml',
        'views/otm_petty_cash_replenishment_views.xml',
        'views/otm_petty_cash_transfer_views.xml',
        'views/otm_petty_cash_dashboard_action.xml',
        'views/otm_petty_cash_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'otm_petty_cash/static/src/dashboard/wizard_dialog_shared.css',
            'otm_petty_cash/static/src/dashboard/transfer_request_dialog.js',
            'otm_petty_cash/static/src/dashboard/transfer_request_dialog.xml',
            'otm_petty_cash/static/src/dashboard/expense_request_dialog.js',
            'otm_petty_cash/static/src/dashboard/expense_request_dialog.xml',
            'otm_petty_cash/static/src/dashboard/replenishment_request_dialog.js',
            'otm_petty_cash/static/src/dashboard/replenishment_request_dialog.xml',
            'otm_petty_cash/static/src/dashboard/petty_cash_dashboard.js',
            'otm_petty_cash/static/src/dashboard/petty_cash_dashboard.xml',
            'otm_petty_cash/static/src/dashboard/petty_cash_dashboard.css',
        ],
    },
    'demo': [
        'data/otm_petty_cash_demo_data.xml',
    ],
    'installable': True,
    'post_init_hook': 'post_init_grant_admin_access',
    'application': True,
    'auto_install': False,
}
