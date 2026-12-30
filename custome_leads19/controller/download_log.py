# -*- coding: utf-8 -*-
"""Record every use of Odoo's own Export button on leads and call logs."""
import json

from odoo.addons.web.controllers.export import CSVExport, ExcelExport
from odoo.http import request


def _log_export(data, file_type):
    params = json.loads(data)
    model = params.get('model')
    if model not in ('leads.logic', 'lead.call.log'):
        return
    records = request.env[model].with_context(**params.get('context', {}))
    records = records.browse(params['ids']) if params.get('ids') else records.search(params.get('domain') or [])
    leads = records if model == 'leads.logic' else records.mapped('lead_id')
    request.env['lead.export.history']._log(
        'list', len(records), leads,
        columns=', '.join(f.get('label') or f['name'] for f in params.get('fields', [])),
        filters='%s selected records' % len(params['ids']) if params.get('ids') else 'All matching: %s' % params.get('domain'),
        file_name='%s (%s)' % (request.env['ir.model']._get(model).name, file_type))


class LeadCSVExport(CSVExport):
    def base(self, data):
        response = super().base(data)
        _log_export(data, 'CSV')
        return response


class LeadExcelExport(ExcelExport):
    def base(self, data):
        response = super().base(data)
        _log_export(data, 'Excel')
        return response
