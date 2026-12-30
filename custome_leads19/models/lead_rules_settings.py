# -*- coding: utf-8 -*-
"""Fixed thresholds used by reports."""
from odoo import api, fields, models

P_FAST = 'custom_leads_19.called_fast_hrs'
P_SHORT = 'custom_leads_19.short_call_secs'
P_RNR = 'custom_leads_19.rnr_min_calls'
P_PASS = 'custom_leads_19.coaching_pass_score'
P_RNR_GAP = 'custom_leads_19.rnr_call_gap_min'
P_GAP_NOON = 'custom_leads_19.rnr_gap_noon_min'
P_GAP_EVE = 'custom_leads_19.rnr_gap_eve_min'
P_NOON_H = 'custom_leads_19.rnr_noon_hour'
P_EVE_H = 'custom_leads_19.rnr_eve_hour'
P_DAY_START = 'custom_leads_19.rnr_day_start'
P_DAY_END = 'custom_leads_19.rnr_day_end'
P_GENUINE = 'custom_leads_19.rnr_genuine_gap_min'
P_GAP_TOL = 'custom_leads_19.rnr_gap_tolerance_min'
DEFAULTS = {P_FAST: 1.0, P_SHORT: 30, P_RNR: 0, P_PASS: 70, P_RNR_GAP: 0,
            P_GAP_NOON: 90, P_GAP_EVE: 30, P_NOON_H: 12, P_EVE_H: 16, P_GAP_TOL: 15, P_DAY_START: 10.75, P_DAY_END: 19.0, P_GENUINE: 30}


class LeadsLogicRuleParams(models.AbstractModel):
    _name = 'otm.lead.rule.params'
    _description = 'Lead rule settings reader'

    @api.model
    def param(self, param):
        return DEFAULTS[param]
