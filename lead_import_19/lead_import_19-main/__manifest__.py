{
    'name': 'Lead Import — CSV / Excel',
    'version': '19.0.1.0.0',
    'summary': 'Import leads from CSV or Excel with column mapping and smart-create conditions',
    'author': 'Otomater',
    'category': 'CRM',
    'depends': ['custom_leads_19'],
    'data': [
        'security/ir.model.access.csv',
        'views/lead_import_wizard_views.xml',
        'views/lead_import_menu.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'lead_import_19/static/src/css/lead_import.css',
            'lead_import_19/static/src/xml/lead_import_wizard.xml',
            'lead_import_19/static/src/js/lead_import_wizard.js',
        ],
    },
    'installable': True,
    'auto_install': False,
    'license': 'LGPL-3',
}
