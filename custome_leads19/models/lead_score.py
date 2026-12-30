# -*- coding: utf-8 -*-
"""Lead score (0-100) and the officer's "Call next" list.

Points per lead quality are an editable table (Lead Management Settings > Assignment > Call priority points);
freshness, calls so far, source, course and follow-up due have a weight each (Settings > Call priority).
Source and course points come from the real admission rate of the last 180 days."""
from datetime import timedelta

from odoo import api, fields, models, _

# Fallback only: the real points are the editable table "Call priority points" (lead.score.quality)
QUALITY_POINTS = {
    'hot': 60, 'waiting_for_admission': 56, 'warm': 50, 'follow_up': 46, 'new': 44, 'first_attempt': 42,
    'call_later': 38, 'cold': 28, 'may_be_later': 20, 'not_responding': 15, 'not_reachable': 10,
    'bad_lead': 8, 'crash_lead': 8,
}
WEIGHT_DEFAULTS = {'fresh': 15, 'calls': 10, 'source': 8, 'course': 4, 'due': 3}
FRESH_STEPS = ((1, 1.0), (4, 0.8), (24, 0.6), (72, 0.3), (168, 0.1))   # hours -> share of the freshness weight
CALL_SHARE = (1.0, 0.67, 0.4, 0.2, 0.07)                              # 0, 1, 2, 3, 4+ calls
CLOSED = ('admission', 'logic_students', 'joined_other_institute', 'wrong_number', 'not_enquiry', 'not_interested')
HISTORY_DAYS = 180
SCORE_WINDOW_DAYS = 120


class LeadScoreQuality(models.Model):
    _name = 'lead.score.quality'
    _description = 'Call priority points per lead quality'
    _order = 'points desc, id'

    quality = fields.Selection(selection=lambda self: self.env['lead.quality.config'].get_selection(),
                               string='Lead quality', required=True)
    points = fields.Integer(string='Priority points', required=True, default=0,
                            help='0-100. The bigger the number, the sooner officers are told to call this lead.')

    _quality_uniq = models.Constraint('UNIQUE(quality)', 'Each lead quality can be listed only once.')



