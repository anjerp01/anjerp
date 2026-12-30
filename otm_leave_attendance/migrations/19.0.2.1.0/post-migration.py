def migrate(cr, version):
    """Fill the new request_user_id on existing approval lines."""
    for model in ('otm.leave.request', 'otm.regularization.request', 'otm.comp.off'):
        table = model.replace('.', '_')
        cr.execute(
            "UPDATE otm_approval_line l SET request_user_id = e.user_id"
            "  FROM " + table + " r JOIN hr_employee e ON e.id = r.employee_id"
            " WHERE l.res_model = %s AND l.res_id = r.id", [model])
