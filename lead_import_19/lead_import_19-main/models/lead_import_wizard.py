import base64
import csv
import io
import json
import logging
from datetime import datetime

from odoo import models, fields, api, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

QUALITY_SELECTION = [
    ('new', '🆕  New'),
    ('first_attempt', '🎯 First Attempt'),
    ('waiting_for_admission', '⏳  Waiting for Admission'),
    ('admission', '🎓  Admission'),
    ('hot', '🔥  Hot'),
    ('warm', '🌞  Warm'),
    ('cold', '❄️  Cold'),
    ('not_responding', '🔕  Ringing Not Responding'),
    ('call_later', '📞  Call Back'),
    ('follow_up', '⏰  Follow Up'),
    ('not_reachable', '⏳ Busy'),
    ('wrong_number', '📵 Wrong number'),
    ('not_interested', '❌ Not Interested'),
    ('not_attended', '📵 Not Attended'),
]

# Map human-readable labels (from Excel cells) to stored keys
QUALITY_MAP = {
    # stored keys
    'new': 'new',
    'first_attempt': 'first_attempt',
    'hot': 'hot',
    'warm': 'warm',
    'cold': 'cold',
    'follow_up': 'follow_up',
    'call_later': 'call_later',
    'may_be_later': 'may_be_later',
    'not_responding': 'not_responding',
    'not_reachable': 'not_reachable',
    'waiting_for_admission': 'waiting_for_admission',
    'not_interested': 'not_interested',
    'not_attended': 'crash_leadnot_attended',
    'not_enquiry': 'not_enquiry',
    'already_joined': 'already_joined',
    'joined_other_institute': 'joined_other_institute',
    'wrong_number': 'wrong_number',
    'admission': 'admission',
    # human labels
    'first attempt': 'first_attempt',
    'follow up': 'follow_up',
    'call later': 'call_later',
    'may be later': 'may_be_later',
    'not responding': 'not_responding',
    'ringing not responding': 'not_responding',
    'not reachable': 'not_reachable',
    'waiting': 'waiting_for_admission',
    'waiting for admission': 'waiting_for_admission',
    'language barrier': 'bad_lead',
    'not Interested': 'not Interested',
    'not Attended': 'not Attended',
    'not enquiry': 'not_enquiry',
    'already joined': 'already_joined',
    'joined other institute': 'joined_other_institute',
    'wrong number': 'wrong_number',
}

# Map common Lead Source label variants (from Excel/CSV cells) to ONE canonical
# name, so "Facebook", "FB", "fb ads", "Meta Ads" etc. all resolve to the same
# leads.sources record instead of creating a duplicate for every spelling.
# Lookup key = value.strip().lower(). Canonical names are taken straight from
# the vocabulary already used inside custom_leads_19 (digital_lead_source /
# platform selection labels), NOT invented — so newly-created leads.sources
# records line up with what admission officers already see elsewhere in the
# app. NOTE: 'Walk In' (with a space, no hyphen) and 'Incoming Call' are
# deliberate — leads.py._onchange_leads_source() does a substring check for
# 'walk in' / 'incoming' in the source name (lowercased) to auto-tick
# incoming_source_checking, so the spelling here matters functionally.
SOURCE_MAP = {
    # Facebook
    'facebook': 'Facebook', 'fb': 'Facebook', 'facebook ads': 'Facebook',
    'fb ads': 'Facebook', 'facebook ad': 'Facebook', 'facebook page': 'Facebook',
    'meta ads': 'Facebook', 'meta': 'Facebook',
    # Instagram
    'instagram': 'Instagram', 'insta': 'Instagram', 'ig': 'Instagram',
    'instagram ads': 'Instagram', 'insta ads': 'Instagram',
    # Messenger
    'messenger': 'Messenger', 'fb messenger': 'Messenger', 'facebook messenger': 'Messenger',
    # WhatsApp (matches digital_lead_source: whatsapp_campaign / whatsapp_meta)
    'whatsapp campaign': 'Whatsapp Campaign', 'wa campaign': 'Whatsapp Campaign',
    'whatsapp meta': 'Whatsapp Meta', 'meta whatsapp': 'Whatsapp Meta',
    'whatsapp': 'WhatsApp', 'wa': 'WhatsApp', 'whats app': 'WhatsApp',
    # LinkedIn
    'linkedin': 'Linkedin', 'li': 'Linkedin',
    # Google / YouTube (matches digital_lead_source: youtube_google)
    'google': 'Google', 'google ads': 'Google', 'google adwords': 'Google',
    'adwords': 'Google', 'google search': 'Google', 'gads': 'Google',
    'google form': 'Google',
    'youtube': 'Youtube - Google', 'yt': 'Youtube - Google',
    'youtube ads': 'Youtube - Google', 'youtube - google': 'Youtube - Google',
    # Website
    'website': 'Website', 'web': 'Website', 'web form': 'Website',
    'web site': 'Website', 'landing page': 'Website', 'online form': 'Website',
    # Just Dial
    'just dial': 'Just Dial', 'justdial': 'Just Dial', 'jd': 'Just Dial',
    # Social Media (generic, used by incoming_source too)
    'social media': 'Social Media', 'sm': 'Social Media',
    # Hoardings / TV (matches incoming_source: hoardings / tv_ads)
    'hoarding': 'Hoardings', 'hoardings': 'Hoardings', 'banner': 'Hoardings',
    'billboard': 'Hoardings',
    'tv': 'TV Ads', 'tv ad': 'TV Ads', 'tv ads': 'TV Ads', 'television': 'TV Ads',
    # Referral (matches incoming_source key 'through friends')
    'through friends': 'Through Friends', 'friend': 'Through Friends',
    'friend reference': 'Through Friends', 'referral': 'Through Friends',
    'reference': 'Through Friends', 'referred': 'Through Friends',
    # Re-Admission (matches incoming_source: re_admission)
    're admission': 'Re-Admission', 're-admission': 'Re-Admission',
    'readmission': 'Re-Admission',
    # Walk-in / Incoming call — spelling matters, see note above
    'walk in': 'Walk In', 'walk-in': 'Walk In', 'walkin': 'Walk In',
    'direct': 'Walk In', 'office visit': 'Walk In',
    'incoming call': 'Incoming Call', 'incoming': 'Incoming Call',
    'phone call': 'Incoming Call', 'call': 'Incoming Call',
    'cold call': 'Incoming Call', 'inbound call': 'Incoming Call',
    'telecalling': 'Incoming Call',
    # Catch-all
    'other': 'Other', 'others': 'Other', 'n/a': 'Other', 'na': 'Other', '-': 'Other',
}

# leads.py incoming_source is a Selection field with fixed keys — dumping raw
# CSV text into it silently fails to display (Odoo won't match an arbitrary
# string to a selection key). Map common variants to the ACTUAL keys defined
# in custom_leads_19/models/leads.py:
#   [('social_media','Social Media'), ('google','Google'), ('hoardings','Hoardings'),
#    ('tv_ads','TV Ads'), ('through friends','Through Friends'), ('whatsapp','WhatsApp'),
#    ('re_admission','Re-Admission'), ('other','Other')]
INCOMING_SOURCE_MAP = {
    'social media': 'social_media', 'social_media': 'social_media', 'sm': 'social_media',
    'facebook': 'social_media', 'instagram': 'social_media',
    'google': 'google', 'google ads': 'google', 'adwords': 'google',
    'hoarding': 'hoardings', 'hoardings': 'hoardings', 'banner': 'hoardings',
    'billboard': 'hoardings',
    'tv': 'tv_ads', 'tv ad': 'tv_ads', 'tv ads': 'tv_ads', 'television': 'tv_ads',
    'through friends': 'through friends', 'friend': 'through friends',
    'referral': 'through friends', 'reference': 'through friends',
    'whatsapp': 'whatsapp', 'wa': 'whatsapp', 'whats app': 'whatsapp',
    're admission': 're_admission', 're-admission': 're_admission',
    'readmission': 're_admission',
    'other': 'other', 'others': 'other', 'n/a': 'other', 'na': 'other',
}

# leads.logic.district is a Selection with lowercase keys — match CSV text
# (any case / common spelling variants) to the real key.
DISTRICT_ALIASES = {
    'trivandrum': 'thiruvananthapuram', 'thiruvananthapuram': 'thiruvananthapuram',
    'thiruvanathapuram': 'thiruvananthapuram', 'thiruvananthapuran': 'thiruvananthapuram',
    'tvm': 'thiruvananthapuram', 'calicut': 'kozhikode', 'cochin': 'ernakulam',
    'kochi': 'ernakulam', 'alleppey': 'alappuzha', 'cannanore': 'kannur',
    'trichur': 'thrissur', 'palghat': 'palakkad', 'quilon': 'kollam',
}

LEAD_FIELD_OPTIONS = [
    ('', '-- Skip this column --'),
    ('name',                   'Lead Name (full)'),
    ('_first_name',            'First Name (combines with Last Name)'),
    ('_last_name',             'Last Name (combines with First Name)'),
    ('_attendee_status',       'Attendee Status (Yes=Warm / No=New)'),
    ('_webinar_duration',      'Webinar Duration Minutes (skip quality)'),
    ('phone_number',           'Mobile Number (Primary)'),
    ('phone_number_second',    'Phone Number (Secondary)'),
    ('parent_number',          'Parent / WhatsApp Number'),
    ('email_address',          'Email Address'),
    ('place',                  'Place / City'),
    ('district',               'District'),
    ('country',                'Country'),
    ('college_name',           'College / School'),
    ('lead_qualification',     'Qualification'),
    ('last_studied_course',    'Last Studied Course'),
    ('course_interested',      'Course Interested (text)'),
    ('course_inter',           'Course Interested (linked)'),
    ('preferred_course',       'Preferred Course'),
    ('academic_year',          'Academic Year'),
    ('batch_preference',       'Batch Preference'),
    ('mode_of_study',          'Mode of Study'),
    ('attendance_percentage',  'Attendance Percentage (%)'),
    ('leads_source',           'Lead Source'),
    ('incoming_source',        'Incoming Source'),
    ('campaign',               'Campaign'),
    ('referred_by',            'Referred By'),
    ('referred_by_name',       'Referred Person Name'),
    ('referred_by_number',     'Referred Person Number'),
    ('lead_quality',           'Lead Quality'),
    ('current_status',         'Current Status'),
    ('state',                  'Lead State'),
    ('lead_owner',             'Admission Officer'),
    ('admission_branch',       'Branch'),
    ('next_follow_up_date',    'Next Follow-Up Date'),
    ('closing_date',           'Closing Date'),
    ('remarks',                'Remarks'),
    ('updated_remarks',        'Updated Remarks'),
    ('probability',            'Probability (%)'),
    ('title',                  'Title'),
]

DATE_FORMATS = (
    '%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y',
    '%m/%d/%Y', '%d.%m.%Y', '%d/%m/%y', '%d-%m-%y',
)

AUTO_DETECT = {
    # Name
    'name': 'name', 'lead name': 'name', 'student name': 'name',
    'full name': 'name', 'applicant': 'name',
    'first name': '_first_name', 'firstname': '_first_name',
    'last name': '_last_name', 'lastname': '_last_name', 'surname': '_last_name',
    # Webinar-specific
    'attendee status': '_attendee_status', 'status': '_attendee_status',
    'registration approval status': '',  # skip
    'registered time': '',               # skip
    'joined time': '',                   # skip
    'duration (min)': '_webinar_duration',
    'duration': '_webinar_duration',     # NEVER map duration to attendance %
    # Phone
    'phone': 'phone_number', 'mobile': 'phone_number',
    'mobile number': 'phone_number', 'phone number': 'phone_number',
    'contact': 'phone_number', 'primary phone': 'phone_number',
    'phone 2': 'phone_number_second', 'alternate': 'phone_number_second',
    'whatsapp': 'parent_number', 'parent': 'parent_number',
    'parent number': 'parent_number',
    # Email
    'email': 'email_address', 'e-mail': 'email_address', 'mail': 'email_address',
    # Location
    'place': 'place', 'city': 'place', 'location': 'place',
    'district': 'district', 'country': 'country',
    # Academic
    'college': 'college_name', 'school': 'college_name',
    'institution': 'college_name', 'university': 'college_name',
    'qualification': 'lead_qualification', 'education': 'lead_qualification',
    'course': 'course_inter', 'course interested': 'course_inter',
    'program': 'course_inter',
    # Attendance % — only exact matches, NEVER 'duration'
    'attendance': 'attendance_percentage',
    'attendance %': 'attendance_percentage',
    'attendance percentage': 'attendance_percentage',
    'att %': 'attendance_percentage',
    # Source
    'source': 'leads_source', 'lead source': 'leads_source',
    'how did you hear': 'leads_source',
    'campaign': 'campaign',
    'referred by': 'referred_by',
    # Quality
    'lead quality': 'lead_quality', 'priority': 'lead_quality',
    # Assignment
    'officer': 'lead_owner', 'assigned to': 'lead_owner',
    'counsellor': 'lead_owner', 'lead owner': 'lead_owner',
    'branch': 'admission_branch',
    # Dates
    'follow up': 'next_follow_up_date', 'next follow up': 'next_follow_up_date',
    'closing date': 'closing_date',
    # Notes
    'notes': 'remarks', 'remarks': 'remarks', 'comment': 'remarks',
    'batch': 'batch_preference',
}


# ---------------------------------------------------------------------------
# Model 1 — Column mapping row
# ---------------------------------------------------------------------------

class LeadImportColumnMap(models.TransientModel):
    _name = 'lead.import.column.map'
    _description = 'Lead Import Column Map'

    wizard_id     = fields.Many2one('lead.import.wizard', ondelete='cascade')
    column_index  = fields.Integer()
    column_name   = fields.Char(string='File Column', readonly=True)
    sample_values = fields.Char(string='Sample', readonly=True)
    lead_field    = fields.Selection(LEAD_FIELD_OPTIONS, string='Maps To', default='')
    create_if_new = fields.Boolean(string='Create if Missing', default=True)
    default_value = fields.Char(string='Default (if empty)')


# ---------------------------------------------------------------------------
# Model 2 — Attendance percentage rule
# ---------------------------------------------------------------------------

class LeadImportAttendanceRule(models.TransientModel):
    _name = 'lead.import.attendance.rule'
    _description = 'Lead Import Attendance Rule'
    _order = 'min_pct desc'

    wizard_id    = fields.Many2one('lead.import.wizard', ondelete='cascade')
    min_pct      = fields.Float(string='Min %', digits=(5, 1))
    max_pct      = fields.Float(string='Max %', digits=(5, 1))
    lead_quality = fields.Selection(QUALITY_SELECTION, string='Set Quality To',
                                    required=True, default='new')


# ---------------------------------------------------------------------------
# Model 3 — Main wizard
# ---------------------------------------------------------------------------

class LeadImportWizard(models.TransientModel):
    _name = 'lead.import.wizard'
    _description = 'Lead Import Wizard'

    # step
    step = fields.Selection([
        ('upload',  'Upload'),
        ('mapping', 'Map Columns'),
        ('preview', 'Preview'),
        ('done',    'Done'),
    ], default='upload', required=True)

    # upload
    import_file      = fields.Binary(string='CSV / Excel File', attachment=False)
    file_name        = fields.Char()
    sheet_names_json = fields.Char(readonly=True)
    selected_sheet   = fields.Char(string='Sheet to Import')
    has_header       = fields.Boolean(string='First Row is Header', default=True)

    # mapping
    column_map_ids = fields.One2many('lead.import.column.map', 'wizard_id')
    raw_data_json  = fields.Text(readonly=True)
    total_rows     = fields.Integer(readonly=True)

    # options
    duplicate_check_field = fields.Selection([
        ('phone_number',  'Mobile Number'),
        ('email_address', 'Email'),
        ('none',          'No check'),
    ], string='Check Duplicate By', default='phone_number')
    duplicate_action = fields.Selection([
        ('skip',      'Skip (keep existing)'),
        ('reattempt', 'Add to Re-Attempt queue'),
        ('update',    'Update existing'),
        ('create',    'Create anyway'),
    ], string='On Duplicate', default='reattempt')
    default_quality  = fields.Selection(QUALITY_SELECTION,
                                        string='Default Quality', default='new')
    default_owner_id = fields.Many2one('hr.employee', string='Default Officer')
    default_team_ids = fields.Many2many(
        'lead.team', string='Assign to Team(s) (Round Robin)',
        help="If set, every imported lead (that doesn't already map an "
             "'Admission Officer' column) is handed out in rotation — one "
             "lead each, in turn — using the same round-robin counter as "
             "the automatic assignment engine in custom_leads_19. This "
             "takes priority over 'Default Officer' above.\n"
             "With more than one team selected, leads are also cycled "
             "across the teams themselves (team 1 gets a lead, then team "
             "2, then team 3, then back to team 1...), and within each "
             "team the usual member rotation applies.")
    include_team_leads_in_import = fields.Boolean(
        string='Include Team Leads in Rotation', default=False,
        help="If enabled, this team's Team Leads also take a turn in the "
             "round-robin alongside regular Admission Officers.")
    default_source_id = fields.Many2one('leads.sources', string='Default Lead Source')

    # attendance rules
    use_attendance_quality = fields.Boolean(
        string='Auto-set Quality from Attendance %', default=True)
    attendance_rule_ids = fields.One2many(
        'lead.import.attendance.rule', 'wizard_id', string='Rules')

    # preview / result
    preview_json = fields.Text(readonly=True)
    result_json  = fields.Text(readonly=True)

    # ------------------------------------------------------------------
    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        res['attendance_rule_ids'] = [
            (0, 0, {'min_pct': 80.0, 'max_pct': 100.0, 'lead_quality': 'hot'}),
            (0, 0, {'min_pct': 50.0, 'max_pct': 79.9,  'lead_quality': 'warm'}),
            (0, 0, {'min_pct': 5.0, 'max_pct': 49.9,  'lead_quality': 'cold'}),
            (0, 0, {'min_pct':  0.0, 'max_pct': 4.9,  'lead_quality': 'not_interested'}),
        ]
        return res

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _quality_from_attendance(self, pct):
        rules = sorted(self.attendance_rule_ids, key=lambda r: r.min_pct, reverse=True)
        for rule in rules:
            if rule.min_pct <= pct <= rule.max_pct:
                return rule.lead_quality
        # fallback matches leads.logic write() logic
        if pct > 75:   return 'hot'
        if pct > 50:   return 'warm'
        if pct > 30:   return 'cold'
        return 'new'

    def _team_at_cycle_index(self, idx):
        """Return the team at position `idx` in self.default_team_ids,
        wrapping around (team 1, team 2, ..., back to team 1, ...).
        Caller (action_import) owns the counter as a plain local variable —
        we don't stash state on the recordset itself, since Odoo recordsets
        don't reliably support that."""
        teams = self.default_team_ids
        if not teams:
            return False
        return teams[idx % len(teams)]

    def _pick_team_round_robin(self, team):
        """Return the next hr.employee for `team` using the SAME round-robin
        counter table (lead.assignment.counter, keyed by team_id) that
        custom_leads_19's lead.assignment.rule._round_robin_member() uses.

        We build an in-memory (unsaved) lead.assignment.rule via .new() just
        to reuse its _get_assignable_employees()/_round_robin_member() logic —
        nothing is written to lead_assignment_rule itself, so this doesn't
        disturb any real assignment rule. The rotation still advances
        correctly because the counter lives on lead.assignment.counter,
        not on the rule record.
        """
        if not team:
            return False
        rule = self.env['lead.assignment.rule'].new({
            'include_team_leads': self.include_team_leads_in_import,
        })
        return rule._round_robin_member(team)

    def _normalize_source(self, val):
        """Resolve a raw Lead Source cell value to one canonical name using
        SOURCE_MAP, so variants like 'FB', 'facebook ads', 'Meta Ads' all
        collapse to a single 'Facebook' record. Unmapped values are kept
        as-is (title-cased) so brand-new sources still get created cleanly."""
        key = val.strip().lower()
        return SOURCE_MAP.get(key, val.strip())

    def _read_file(self, raw, is_csv, sheet):
        if is_csv:
            text     = raw.decode('utf-8-sig', errors='replace')
            all_rows = list(csv.reader(io.StringIO(text)))
        else:
            import openpyxl
            wb  = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            ws  = wb[sheet] if sheet and sheet in wb.sheetnames else wb.active
            all_rows = [[str(c) if c is not None else '' for c in row]
                        for row in ws.iter_rows(values_only=True)]

        if not all_rows:
            raise UserError(_('The file is empty.'))

        if self.has_header:
            headers   = [str(h).strip() for h in all_rows[0]]
            data_rows = all_rows[1:]
        else:
            headers   = [f'Column {i+1}' for i in range(len(all_rows[0]))]
            data_rows = all_rows
        return headers, data_rows

    def _go_to_mapping(self, raw, is_csv, sheet):
        headers, data_rows = self._read_file(raw, is_csv, sheet)
        self.raw_data_json = json.dumps({'headers': headers, 'rows': data_rows[:5000]})
        self.total_rows    = len(data_rows)
        self.column_map_ids.unlink()
        maps = []
        for i, col in enumerate(headers):
            sample = ', '.join(
                str(r[i]) for r in data_rows[:3]
                if i < len(r) and str(r[i]).strip()
            )
            maps.append({
                'wizard_id':     self.id,
                'column_index':  i,
                'column_name':   col,
                'lead_field':    AUTO_DETECT.get(col.lower().strip(), ''),
                'sample_values': sample[:100],
                'create_if_new': True,
            })
        self.env['lead.import.column.map'].create(maps)
        self.step = 'mapping'
        return self._reload()

    def _row_to_vals(self, row, headers, dry_run=False):
        vals = {}
        att_pct = None
        # For combining first+last name
        _first = ''
        _last  = ''

        for m in self.column_map_ids:
            if not m.lead_field:
                continue
            idx = m.column_index
            val = str(row[idx]).strip() if idx < len(row) else ''
            if not val and m.default_value:
                val = m.default_value.strip()
            if not val:
                continue

            f = m.lead_field

            # ── Virtual fields ────────────────────────────────────────────
            if f == '_first_name':
                _first = val
                continue
            if f == '_last_name':
                _last = val
                continue
            if f == '_webinar_duration':
                # Store duration in remarks as context, never as attendance %
                if dry_run:
                    vals['_webinar_duration'] = val + ' min'
                continue
            if f == '_attendee_status':
                # Yes → warm (attended), No → new (registered, didn't join)
                attended = val.strip().lower() in ('yes', 'y', '1', 'true', 'attended')
                vals['lead_quality'] = 'warm' if attended else 'new'
                if dry_run:
                    vals['_attendee_status'] = val + (' → Warm' if attended else ' → New')
                continue

            if f == 'leads_source':
                canonical = self._normalize_source(val)
                if dry_run:
                    # NOTE: must use the real field key here, not '_source' —
                    # the preview widget (lead_import_wizard.js) filters out
                    # any key starting with '_', which was hiding this column
                    # from the Preview step entirely.
                    vals['leads_source'] = (
                        f'{val} → {canonical}'
                        if canonical.lower() != val.strip().lower() else val
                    )
                else:
                    src = self.env['leads.sources'].search(
                        [('name', '=ilike', canonical)], limit=1)
                    if not src and m.create_if_new:
                        src = self.env['leads.sources'].create({'name': canonical})
                    if src:
                        vals['leads_source'] = src.id

            elif f == 'lead_owner':
                if dry_run:
                    vals['lead_owner'] = val
                else:
                    emp = self.env['hr.employee'].search(
                        [('name', '=ilike', val)], limit=1)
                    if emp:
                        vals['lead_owner'] = emp.id

            elif f == 'course_inter':
                if dry_run:
                    vals['course_inter'] = val
                else:
                    ids = []
                    for cn in [c.strip() for c in val.split(',') if c.strip()]:
                        c = self.env['course.interested'].search(
                            [('name', '=ilike', cn)], limit=1)
                        if not c and m.create_if_new:
                            c = self.env['course.interested'].create({'name': cn})
                        if c:
                            ids.append(c.id)
                    if ids:
                        vals['course_inter'] = [(6, 0, ids)]

            elif f == 'attendance_percentage':
                try:
                    pct = float(val.replace('%', '').strip())
                    vals['attendance_percentage'] = pct
                    att_pct = pct
                except ValueError:
                    pass

            elif f == 'lead_quality':
                vals['lead_quality'] = QUALITY_MAP.get(val.lower().strip(), 'new')

            elif f == 'incoming_source':
                mapped = INCOMING_SOURCE_MAP.get(val.lower().strip())
                if mapped:
                    vals['incoming_source'] = mapped
                elif dry_run:
                    vals['incoming_source'] = f'{val} (unmapped — skipped)'

            elif f == 'district':
                keys = {k for k, _l in self.env['leads.logic']._fields['district'].selection}
                labels = {l.lower(): k for k, l in self.env['leads.logic']._fields['district'].selection}
                low = val.lower().strip()
                low = DISTRICT_ALIASES.get(low, low)
                if low in keys:
                    vals['district'] = low
                elif low in labels:
                    vals['district'] = labels[low]
                elif dry_run:
                    vals['district'] = f'{val} (unmapped — skipped)'

            elif f in ('next_follow_up_date', 'closing_date'):
                for fmt in DATE_FORMATS:
                    try:
                        vals[f] = datetime.strptime(val, fmt).date()
                        break
                    except ValueError:
                        continue

            elif f == 'probability':
                try:
                    vals[f] = float(val.replace('%', '').strip())
                except ValueError:
                    pass

            else:
                vals[f] = val

        # Combine first + last name if mapped separately
        if _first or _last:
            combined = ((_first + ' ' + _last) if _first and _last
                        else _first or _last).strip()
            if combined and 'name' not in vals:
                vals['name'] = combined
            if dry_run and combined:
                vals['_full_name'] = combined

        # Attendance → quality (only if attendance_percentage in this row AND
        # attendee_status hasn't already set quality)
        if self.use_attendance_quality and att_pct is not None:
            if 'lead_quality' not in vals:   # don't override attendee_status result
                quality = self._quality_from_attendance(att_pct)
                vals['lead_quality'] = quality
                if dry_run:
                    vals['_att_quality'] = f'{att_pct}% → {quality}'

        return vals

    # ------------------------------------------------------------------
    # Actions — Step 1
    # ------------------------------------------------------------------

    def action_parse_file(self):
        self.ensure_one()
        if not self.import_file:
            raise UserError(_('Please upload a file.'))
        fname = (self.file_name or '').lower()
        raw   = base64.b64decode(self.import_file)

        if fname.endswith('.csv'):
            self.sheet_names_json = json.dumps(['Sheet1'])
            self.selected_sheet   = 'Sheet1'
            return self._go_to_mapping(raw, is_csv=True, sheet=None)

        elif fname.endswith(('.xlsx', '.xls', '.xlsm')):
            try:
                import openpyxl
            except ImportError:
                raise UserError(
                    _('openpyxl is required. Run: pip install openpyxl --break-system-packages'))
            wb     = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            sheets = wb.sheetnames
            self.sheet_names_json = json.dumps(sheets)
            if len(sheets) == 1:
                self.selected_sheet = sheets[0]
                return self._go_to_mapping(raw, is_csv=False, sheet=sheets[0])
            else:
                self.step = 'upload'
                return self._reload()
        else:
            raise UserError(_('Unsupported file type. Use .csv, .xlsx, or .xls'))

    def action_load_sheet(self):
        self.ensure_one()
        if not self.selected_sheet:
            raise UserError(_('Please select a sheet.'))
        raw    = base64.b64decode(self.import_file)
        is_csv = (self.file_name or '').lower().endswith('.csv')
        return self._go_to_mapping(raw, is_csv=is_csv, sheet=self.selected_sheet)

    # ------------------------------------------------------------------
    # Actions — Step 2
    # ------------------------------------------------------------------

    def action_preview(self):
        self.ensure_one()
        mapped = {m.lead_field for m in self.column_map_ids if m.lead_field}
        if 'name' not in mapped and 'phone_number' not in mapped:
            raise UserError(_('Map at least "Lead Name" or "Mobile Number".'))
        data    = json.loads(self.raw_data_json or '{}')
        headers = data.get('headers', [])
        rows    = data.get('rows', [])[:10]
        self.preview_json = json.dumps(
            [self._row_to_vals(r, headers, dry_run=True) for r in rows])
        self.step = 'preview'
        return self._reload()

    # ------------------------------------------------------------------
    # Actions — Step 3
    # ------------------------------------------------------------------

    def action_import(self):
        self.ensure_one()
        data    = json.loads(self.raw_data_json or '{}')
        headers = data.get('headers', [])
        rows    = data.get('rows', [])
        created = updated = skipped = 0
        errors  = []
        team_cycle_idx = 0  # local counter for cycling across default_team_ids

        for i, row in enumerate(rows, 1):
            try:
                with self.env.cr.savepoint():
                    vals = self._row_to_vals(row, headers, dry_run=False)
                    if not vals.get('name') and not vals.get('phone_number'):
                        continue

                    if 'lead_quality' not in vals:
                        vals['lead_quality'] = self.default_quality or 'new'

                    # Row already mapped an explicit owner column? Keep it as-is —
                    # team round robin / default officer never override a value
                    # that came straight from the file.
                    mapped_owner = vals.get('lead_owner')
                    if not mapped_owner and not self.default_team_ids and self.default_owner_id:
                        vals['lead_owner'] = self.default_owner_id.id

                    if 'leads_source' not in vals:
                        if self.default_source_id:
                            vals['leads_source'] = self.default_source_id.id
                        else:
                            # leads_source is required=True on leads.logic — without a
                            # configured default, fall back to any existing source so
                            # the row doesn't fail outright. Set "Default Lead Source"
                            # on the Upload step to control this instead of relying
                            # on this fallback.
                            src = self.env['leads.sources'].search([], limit=1)
                            if src:
                                vals['leads_source'] = src.id

                    # ── KEY FIX ──────────────────────────────────────────────
                    # leads.logic.write()/create() overrides lead_quality whenever
                    # attendance_percentage is present in vals (hardcoded thresholds).
                    # We already computed the correct quality from our custom rules,
                    # so pop attendance_percentage from create vals to prevent override.
                    # Write it separately after creation so quality is preserved.
                    att_pct = vals.pop('attendance_percentage', None)

                    existing = self.env['leads.logic']
                    chk = self.duplicate_check_field
                    if chk != 'none' and vals.get(chk):
                        existing = self.env['leads.logic'].search(
                            [(chk, '=', vals[chk])], limit=1)

                    if existing:
                        if self.duplicate_action == 'skip':
                            skipped += 1
                            continue
                        elif self.duplicate_action == 'reattempt':
                            self._create_reattempt(existing, vals, chk)
                            skipped += 1
                            continue
                        elif self.duplicate_action == 'update':
                            # Only spend a round-robin turn here if we're actually
                            # about to write an owner — never on skip/reattempt.
                            if self.default_team_ids and 'lead_owner' not in vals:
                                target_team = self._team_at_cycle_index(team_cycle_idx)
                                team_cycle_idx += 1
                                employee = self._pick_team_round_robin(target_team)
                                if employee:
                                    vals['lead_owner'] = employee.id
                            # For update: pop att_pct too, update quality separately
                            existing.write(vals)
                            if att_pct is not None:
                                self.env.cr.execute(
                                    "UPDATE leads_logic SET attendance_percentage=%s WHERE id=%s",
                                    (att_pct, existing.id)
                                )
                            updated += 1
                            continue

                    # New lead, no owner from file/default yet: hand it to the
                    # next person in the rotation (cycling teams too, if more
                    # than one was picked). We set this BEFORE create() so
                    # leads.logic's own auto-assignment hook (which only fires
                    # when lead_owner is still empty) doesn't step in and pick a
                    # different team via whatever assignment rule happens to be
                    # active.
                    team_assigned_employee = False
                    team_assigned_team = False
                    if self.default_team_ids and 'lead_owner' not in vals:
                        team_assigned_team = self._team_at_cycle_index(team_cycle_idx)
                        team_cycle_idx += 1
                        team_assigned_employee = self._pick_team_round_robin(team_assigned_team)
                        if team_assigned_employee:
                            vals['lead_owner'] = team_assigned_employee.id

                    lead = self.env['leads.logic'].create(vals)
                    created += 1

                    if team_assigned_employee:
                        self.env['lead.assignment.history'].sudo().create({
                            'lead_id': lead.id,
                            'owner_id': team_assigned_employee.id,
                            'assigned_team_id': team_assigned_team.id,
                            'assignment_rule_id': False,
                            'assignment_type': 'manual',
                            'new_team_id': team_assigned_team.id,
                            'new_owner_id': team_assigned_employee.id,
                            'changed_by': self.env.uid,
                            'assigned_date': fields.Datetime.now(),
                            'assigned_by': self.env.uid,
                        })

                    # Write attendance_percentage directly via SQL after creation
                    # so leads.logic's quality override is never triggered
                    if att_pct is not None and lead:
                        self.env.cr.execute(
                            "UPDATE leads_logic SET attendance_percentage=%s WHERE id=%s",
                            (att_pct, lead.id)
                        )

            except Exception as e:
                errors.append({'row': i, 'error': str(e)})
                _logger.error('Import row %s: %s', i, e)

        self.result_json = json.dumps({
            'created': created, 'updated': updated,
            'skipped': skipped, 'total': len(rows),
            'errors': errors[:50],
        })
        self.step = 'done'
        return self._reload()

    # ------------------------------------------------------------------
    # Re-attempt helper
    # ------------------------------------------------------------------

    def _create_reattempt(self, existing_lead, import_vals, check_field):
        """Create an otomater.lead.reattempt record for a duplicate lead found during import."""
        # Determine duplicate type
        has_phone = check_field == 'phone_number'
        has_email = check_field == 'email_address'
        dup_type  = 'both' if (has_phone and has_email) else ('phone' if has_phone else 'email')

        # Avoid creating a second pending re-attempt for the same lead
        already = self.env['otomater.lead.reattempt'].search([
            ('lead_id', '=', existing_lead.id),
            ('review_status', '=', 'pending_review'),
        ], limit=1)
        if already:
            return

        vals_ra = {
            'lead_id':          existing_lead.id,
            'existing_owner_id': existing_lead.lead_owner.id if existing_lead.lead_owner else False,
            'old_source_id':    existing_lead.leads_source.id if existing_lead.leads_source else False,
            'duplicate_type':   dup_type,
            'mobile':           import_vals.get('phone_number', existing_lead.phone_number or ''),
            'email':            import_vals.get('email_address', existing_lead.email_address or ''),
            'remarks':          'Duplicate detected during CSV/Excel import.',
            'review_status':    'pending_review',
            'priority':         '1',
        }
        # If a new source is provided in the import row, suggest it
        new_src_id = import_vals.get('leads_source')
        if new_src_id:
            vals_ra['source_id'] = new_src_id

        ra = self.env['otomater.lead.reattempt'].create(vals_ra)

        # Mark lead as having pending re-attempt
        existing_lead.sudo().write({'has_pending_reattempt': True})

        # Post chatter note on the lead
        existing_lead.message_post(
            body=_(
                'Re-attempt request <b>%s</b> created automatically '
                '— duplicate detected during lead import.'
            ) % ra.name,
            subtype_xmlid='mail.mt_note',
        )

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def action_back_to_upload(self):
        self.step = 'upload'
        return self._reload()

    def action_back_to_mapping(self):
        self.step = 'mapping'
        return self._reload()

    def action_open_leads(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Imported Leads'),
            'res_model': 'leads.logic',
            'view_mode': 'list,form',
            'target': 'main',
        }

    def _reload(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
