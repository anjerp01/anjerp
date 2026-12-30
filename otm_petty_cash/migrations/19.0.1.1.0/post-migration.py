# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Attach old dashboard uploads to their expense so approvers can open them."""
    cr.execute("""
        UPDATE ir_attachment a
           SET res_model = 'otm.petty.cash.expense', res_id = e.id
          FROM otm_petty_cash_expense_attachment_rel r
          JOIN otm_petty_cash_expense e ON e.id = r.expense_id
         WHERE a.id = r.attachment_id AND a.res_model IS NULL
           AND COALESCE(a.res_id, 0) = 0 AND a.create_uid = e.create_uid
    """)
