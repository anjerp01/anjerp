from odoo import api, models

# records a previous, fuller version of the module may have left behind (noupdate data)
LEFTOVERS = ['cron_daily_summary', 'cron_wa_report', 'cron_tg_reports', 'cron_telegram_followups', 'cron_telegram_digest', 'cron_lead_pool_assign', 'cron_meta_ads_sync', 'cron_meta_capi_send', 'cron_otm_leads_odoo17_import', 'cron_otm_leads_odoo17_sync', 'cron_daily_summary_ir_actions_server', 'cron_wa_report_ir_actions_server', 'cron_tg_reports_ir_actions_server', 'cron_telegram_followups_ir_actions_server', 'cron_telegram_digest_ir_actions_server', 'cron_lead_pool_assign_ir_actions_server', 'cron_meta_ads_sync_ir_actions_server', 'cron_meta_capi_send_ir_actions_server', 'cron_otm_leads_odoo17_import_ir_actions_server', 'cron_otm_leads_odoo17_sync_ir_actions_server', 'seq_otm_leads_odoo17_import_log', 'menu_lead_user_guide']


class LeadsRemovedCleanup(models.AbstractModel):
    _name = 'otm.leads.cleanup'
    _description = 'Removes records of features this edition does not have'

    @api.model
    def _run(self):
        for name in LEFTOVERS:
            rec = self.env.ref('custom_leads_19.' + name, raise_if_not_found=False)
            if rec:
                rec.sudo().unlink()
