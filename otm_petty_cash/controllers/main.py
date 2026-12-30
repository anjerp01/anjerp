# -*- coding: utf-8 -*-
import io
import re

from odoo import http
from odoo.http import request


class OtmPettyCashController(http.Controller):

    @http.route('/otm_petty_cash/cash_book/xlsx', type='http', auth='user')
    def cash_book_xlsx(self, wizard_id, **kwargs):
        import xlsxwriter

        wizard = request.env['otm.petty.cash.book.wizard'].browse(int(wizard_id)).exists()
        if not wizard:
            return request.not_found()

        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True, 'strings_to_formulas': False, 'strings_to_urls': False})
        header_fmt = workbook.add_format({'bold': True, 'bg_color': '#00796B', 'font_color': 'white'})
        money_fmt = workbook.add_format({'num_format': '#,##0.00'})
        bold_fmt = workbook.add_format({'bold': True})

        ledger = wizard.get_ledger_lines()
        for account, data in ledger.items():
            sheet_name = '%s %s' % (account.id, re.sub(r'[\[\]:*?/\\]', '-', account.name or 'Account'))
            sheet_name = sheet_name[:31].strip("'")
            sheet = workbook.add_worksheet(sheet_name)
            sheet.write_row(0, 0, ['Date', 'Type', 'Reference', 'Particulars', 'Debit', 'Credit', 'Balance'], header_fmt)
            sheet.set_column(0, 0, 12)
            sheet.set_column(3, 3, 30)
            sheet.set_column(4, 6, 14)

            row = 1
            sheet.write(row, 3, 'Opening Balance', bold_fmt)
            sheet.write(row, 6, data['opening'], money_fmt)
            row += 1

            for line in data['lines']:
                sheet.write(row, 0, str(line['date']))
                sheet.write(row, 1, line['type'])
                sheet.write(row, 2, line['reference'])
                sheet.write(row, 3, line['particulars'])
                sheet.write(row, 4, line['debit'] or None, money_fmt)
                sheet.write(row, 5, line['credit'] or None, money_fmt)
                sheet.write(row, 6, line['balance'], money_fmt)
                row += 1

            sheet.write(row, 3, 'Closing Balance', bold_fmt)
            sheet.write(row, 6, data['closing'], money_fmt)

        workbook.close()
        output.seek(0)
        filename = 'Cash_Book_%s.xlsx' % (wizard.branch_id.code or 'branch')
        headers = [
            ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
            ('Content-Disposition', 'attachment; filename="%s"' % filename),
        ]
        return request.make_response(output.read(), headers=headers)
