"""Rename the old logic.* models, fields and XML ids to otm.* keeping all data."""
import json
import re

from psycopg2 import sql

MODULES = ('otm_leave_attendance', 'otm_payroll_bridge')
RULES = [(r'\blogic\.(?=[a-z])', 'otm.'), (r'logic_', 'otm_'), (r'_logic\b', '_otm'),
         (r'\blogic-(?=[a-z])', 'otm-'), (r'Logic(?=[A-Z])', 'Otm')]
KEEP = re.compile(r'(?<![A-Za-z0-9_])otm_leave_attendance(?![a-z0-9_])')


def new(value):
    value = KEEP.sub('\x00', value)
    for pattern, repl in RULES:
        value = re.sub(pattern, repl, value)
    return value.replace('\x00', 'otm_leave_attendance')


def q(text, *names):
    return sql.SQL(text).format(*map(sql.Identifier, names))


def rewrite(cr, table, column, where='TRUE'):
    """Apply new() to every value of a column that mentions logic."""
    cr.execute("SELECT data_type FROM information_schema.columns WHERE table_schema = current_schema() "
               "AND table_name = %s AND column_name = %s", (table, column))
    row = cr.fetchone()
    if not row:
        return
    is_json = row[0] == 'jsonb'
    cr.execute(q('SELECT id, {1}::text FROM {0} WHERE {1}::text ~* %s AND ' + where, table, column),
               ('logic',))
    for rec_id, old in cr.fetchall():
        value = new(old)
        if value != old:
            if is_json:
                json.loads(value)
            cr.execute(q('UPDATE {0} SET {1} = %s WHERE id = %s', table, column), (value, rec_id))


def migrate(cr, version):
    cr.execute("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
    tables = [r[0] for r in cr.fetchall()]
    clash = sorted(new(t) for t in tables if new(t) != t and new(t) in tables)
    if clash:
        raise RuntimeError('Cannot rename, these tables already exist: %s' % ', '.join(clash))

    # columns, then tables, then constraints / indexes / sequences
    cr.execute("""SELECT c.table_name, c.column_name FROM information_schema.columns c
                    JOIN information_schema.tables t USING (table_schema, table_name)
                   WHERE c.table_schema = current_schema() AND t.table_type = 'BASE TABLE'
                     AND c.column_name LIKE '%%logic%%'""")
    for table, column in cr.fetchall():
        if new(column) != column:
            cr.execute(q('ALTER TABLE {} RENAME COLUMN {} TO {}', table, column, new(column)))
    for table in tables:
        if new(table) != table:
            cr.execute(q('ALTER TABLE {} RENAME TO {}', table, new(table)))
    cr.execute("""SELECT conrelid::regclass::text, conname FROM pg_constraint
                   WHERE connamespace = current_schema()::regnamespace AND conname LIKE '%%logic%%'""")
    for table, name in cr.fetchall():
        if new(name) != name:
            cr.execute(sql.SQL('ALTER TABLE {} RENAME CONSTRAINT {} TO {}').format(
                sql.SQL(table), sql.Identifier(name), sql.Identifier(new(name)[:63])))
    cr.execute("""SELECT relname, relkind FROM pg_class WHERE relnamespace = current_schema()::regnamespace
                     AND relkind IN ('i', 'S') AND relname LIKE '%%logic%%'""")
    for name, kind in cr.fetchall():
        if new(name) != name:
            stmt = 'ALTER INDEX {} RENAME TO {}' if kind == 'i' else 'ALTER SEQUENCE {} RENAME TO {}'
            cr.execute(q(stmt, name, new(name)[:63]))
    # column defaults still point at renamed sequences by OID, nothing to change there

    # metadata
    rewrite(cr, 'ir_model_data', 'name', "module IN %r" % (MODULES,))
    rewrite(cr, 'ir_model_data', 'name', "model IN ('ir.model', 'ir.model.fields', "
            "'ir.model.fields.selection', 'ir.model.constraint', 'ir.model.relation') AND module NOT IN %r" % (MODULES,))
    for table, columns in {
        'ir_model_data': ['model'],
        'ir_model': ['model', 'order'],
        'ir_model_fields': ['model', 'relation', 'name', 'relation_field', 'relation_table',
                            'column1', 'column2', 'related', 'depends', 'domain', 'compute'],
        'ir_model_constraint': ['name'],
        'ir_model_relation': ['name'],
        'ir_attachment': ['res_model', 'res_field'],
        'mail_message': ['model'],
        'mail_followers': ['res_model'],
        'mail_activity': ['res_model'],
        'mail_activity_type': ['res_model'],
        'mail_message_subtype': ['res_model'],
        'mail_template': ['model'],
        'ir_ui_view': ['model', 'name', 'arch_db', 'key'],
        'ir_act_window': ['res_model', 'domain', 'context'],
        'ir_act_client': ['res_model', 'tag', 'context'],
        'ir_act_server': ['model_name', 'code'],
        'ir_filters': ['model_id', 'domain', 'context', 'sort'],
        'ir_exports': ['resource'],
        'ir_exports_line': ['name'],
        'ir_rule': ['domain_force'],
    }.items():
        for column in columns:
            rewrite(cr, table, column)
    # any other model-name column, e.g. the approval lines' res_model
    cr.execute("""SELECT c.table_name, c.column_name FROM information_schema.columns c
                    JOIN information_schema.tables t USING (table_schema, table_name)
                   WHERE c.table_schema = current_schema() AND t.table_type = 'BASE TABLE'
                     AND c.table_name LIKE 'otm\\_%%' AND c.data_type IN ('character varying', 'text')
                     AND c.column_name IN ('res_model', 'model', 'model_name')""")
    for table, column in cr.fetchall():
        rewrite(cr, table, column)
    # model inheritance metadata owned by other modules (mail, portal, sms...)
    cr.execute("""UPDATE ir_model_data d SET name = replace(d.name, '__logic_', '__otm_')
                 FROM ir_model_inherit i JOIN ir_model m ON m.id = i.model_id
                WHERE d.model = 'ir.model.inherit' AND d.res_id = i.id AND m.model LIKE 'otm.%%'
                  AND strpos(d.name, '__logic_') > 0""", [])
