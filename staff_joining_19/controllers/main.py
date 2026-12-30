from odoo import http
from odoo.exceptions import ValidationError
from odoo.http import request
import base64
import logging
import re
import time

_logger = logging.getLogger(__name__)

# Master document field list  (form_key, model_field, filename_field, label, required)
DOC_FIELDS = [
    ('photo',                  'photo',                  'photo_filename',                   'Photo',                              True),
    ('aadhaar_doc',            'aadhaar_doc',            'aadhaar_doc_filename',             'Aadhaar Document',                   False),
    ('signed_nda',             'signed_nda',             'signed_nda_filename',              'Signed NDA',                         True),
    ('signed_offer_letter',    'signed_offer_letter',    'signed_offer_letter_filename',     'Signed Offer Letter',                True),
    ('pan_card',               'pan_card',               'pan_card_filename',                'PAN Card',                           True),
    ('sslc_certificate',       'sslc_certificate',       'sslc_certificate_filename',        'SSLC Certificate',                   False),
    ('plus_two_certificate',   'plus_two_certificate',   'plus_two_certificate_filename',    'Plus Two Certificate',               False),
    ('degree_certificate',     'degree_certificate',     'degree_certificate_filename',      'Degree Certificate',                 False),
    ('other_edu_certificates', 'other_edu_certificates', 'other_edu_certificates_filename',  'Other Edu Certificates (PG/Diploma)', False),
    ('exp_relieving_letter',   'exp_relieving_letter',   'exp_relieving_letter_filename',    'Experience / Relieving Letter',      False),
    ('bank_statements',        'bank_statements',        'bank_statements_filename',         'Bank Statements (Last 6 Months)',    False),
    ('payslips',               'payslips',               'payslips_filename',                'Payslips (Last 3 Months)',           False),
    ('resume',                 'resume',                 'resume_filename',                  'Resume (with 2 Reference Contacts)', False),
]


MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_REQUEST_BYTES = 70 * 1024 * 1024
SESSION_SECONDS = 15 * 60

PDF = (b'%PDF-',)
JPG = (b'\xff\xd8\xff',)
PNG = (b'\x89PNG\r\n\x1a\n',)
ALLOWED = {'pdf': PDF, 'jpg': JPG, 'jpeg': JPG, 'png': PNG}
RESUME = {'pdf': PDF, 'doc': (b'\xd0\xcf\x11\xe0',), 'docx': (b'PK\x03\x04',)}
PHOTO = {'jpg': JPG, 'jpeg': JPG, 'png': PNG}


def _save_uploads(vals):
    """Add valid files to vals. Return an error message or None."""
    for fk, vk, fnk, label, _r in DOC_FIELDS:
        f = request.httprequest.files.get(fk)
        if not f or not f.filename:
            continue
        allowed = {'photo': PHOTO, 'resume': RESUME}.get(fk, ALLOWED)
        ext = f.filename.rsplit('.', 1)[-1].lower()
        data = f.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            return f'{label}: file must be 5 MB or smaller.'
        if ext not in allowed or not data.startswith(allowed[ext]):
            return f'{label}: allowed types are {", ".join(sorted(allowed))}.'
        vals[vk] = base64.b64encode(data)
        vals[fnk] = f.filename[-100:]
    return None


def _allow(action, limit, minutes, who=None):
    who = who or request.httprequest.remote_addr
    return request.env['staff.joining.throttle']._allow(f'{action}:{who}', limit, minutes)


def _session_app():
    """Application the visitor has verified by email code, still editable."""
    app_id = request.session.get('sj_app_id')
    if not app_id or request.session.get('sj_until', 0) < time.time():
        return None
    app = request.env['staff.joining.application'].sudo().browse(app_id).exists()
    return app if app and app.state == 'draft' else None


def _update_page(app, success=False, error=None):
    acc = app.bank_account_number or ''
    return request.render('staff_joining_19.portal_update_form', {
        'app': app, 'doc_status': _doc_status(app), 'success': success, 'error': error,
        'account_hint': ('XXXX' + acc[-4:]) if len(acc) > 4 else '',
    })


def _lookup_page(error=None, step='identify'):
    return request.render('staff_joining_19.portal_update_lookup', {'error': error, 'step': step})


def _doc_status(app):
    return [{
        'field':    vk,
        'label':    label,
        'required': req,
        'uploaded': bool(getattr(app, vk, False)),
        'filename': getattr(app, fnk, '') or '',
    } for _fk, vk, fnk, label, req in DOC_FIELDS]


class StaffJoiningPortalController(http.Controller):

    # ── /join  New application ─────────────────────────────────────────────
    @http.route('/join', type='http', auth='public', website=True, methods=['GET'])
    def joining_form(self, **kw):
        return request.render('staff_joining_19.portal_joining_form', {
            'success': False, 'error': None, 'form_data': {},
            'job_positions': request.env['hr.job'].sudo().search([], order='name asc'),
        })

    @http.route('/join/submit', type='http', auth='public', website=True, methods=['POST'], csrf=True,
                max_content_length=MAX_REQUEST_BYTES)
    def joining_submit(self, **post):
        fd = {k: v for k, v in post.items() if not k.startswith('csrf')}
        jobs = request.env['hr.job'].sudo().search([], order='name asc')

        def err(msg):
            return request.render('staff_joining_19.portal_joining_form', {
                'success': False, 'error': msg, 'form_data': fd, 'job_positions': jobs,
            })

        if post.get('website_url'):          # honeypot: humans never see this field
            return request.redirect('/join')
        if not _allow('submit', 5, 60):
            return err('Too many attempts. Please try again later.')

        for f, l in [('full_name','Full Name'),('email','Email ID'),
                     ('phone','Phone Number'),('address','Address'),('aadhaar_number','Aadhaar Number')]:
            if not post.get(f,'').strip():
                return err(f'{l} is required.')

        aadhaar = post.get('aadhaar_number','').replace(' ','')
        if not re.match(r'^\d{12}$', aadhaar):
            return err('Aadhaar number must be exactly 12 digits.')

        phone = post.get('phone','').strip()
        if not re.match(r'^[6-9]\d{9}$', phone):
            return err('Phone must be a valid 10-digit Indian mobile number.')

        vals = {
            'full_name': post.get('full_name','').strip(),
            'email': post.get('email','').strip(),
            'phone': phone,
            'address': post.get('address','').strip(),
            'location': post.get('location','').strip(),
            'aadhaar_number': aadhaar,
            'bank_account_name': post.get('bank_account_name','').strip(),
            'bank_account_number': post.get('bank_account_number','').strip(),
            'bank_name': post.get('bank_name','').strip(),
            'bank_ifsc': post.get('bank_ifsc','').strip(),
            'bank_branch': post.get('bank_branch','').strip(),
        }
        jp = post.get('job_position_id', '').strip()
        if jp.isdecimal() and int(jp) in jobs.ids:
            vals['job_position_id'] = int(jp)

        Application = request.env['staff.joining.application'].sudo()
        if Application.search_count([('state', 'in', ['draft', 'under_review']),
                                     '|', ('phone', '=', phone), ('aadhaar_number', '=', aadhaar)]):
            return err('An application already exists for these details. '
                       'Use "Upload Missing Documents" or contact HR.')

        error = _save_uploads(vals)
        if error:
            return err(error)

        try:
            with request.env.cr.savepoint():
                app = Application.create(vals)
        except ValidationError as e:
            return err(e.args[0])
        except Exception:
            _logger.exception('Error creating joining application')
            return err('An error occurred. Please try again.')
        return request.render('staff_joining_19.portal_joining_form', {
            'success': True, 'application_ref': app.name,
            'form_data': {}, 'error': None, 'job_positions': jobs,
        })

    # ── /join/update  Email code verification ──────────────────────────────
    @http.route('/join/update', type='http', auth='public', website=True, methods=['GET'])
    def update_lookup(self, **kw):
        return _lookup_page()

    @http.route('/join/update/find', type='http', auth='public', website=True, methods=['POST'], csrf=True)
    def update_find(self, **post):
        phone = post.get('phone', '').strip()
        email = post.get('email', '').strip().lower()
        if not phone or not email:
            return _lookup_page('Please enter your phone number and email.')
        if not _allow('find', 10, 15):
            return _lookup_page('Too many attempts. Please try again later.')

        request.session.pop('sj_app_id', None)
        request.session.pop('sj_otp_id', None)
        app = request.env['staff.joining.application'].sudo().search(
            [('phone', '=', phone), ('state', '=', 'draft')], limit=1, order='create_date desc')
        if app and app.email.strip().lower() == email and _allow('otp', 3, 15, who=app.id):
            request.session['sj_otp_id'] = request.env['staff.joining.otp']._issue(app).id
        # same answer whether or not a match exists
        return _lookup_page(step='code')

    @http.route('/join/update/verify', type='http', auth='public', website=True, methods=['POST'], csrf=True)
    def update_verify(self, **post):
        if not _allow('verify', 15, 15):
            return _lookup_page('Too many attempts. Please try again later.')
        otp = request.env['staff.joining.otp'].sudo().browse(request.session.get('sj_otp_id') or 0).exists()
        if not otp or not otp._verify(post.get('code', '').strip()):
            return _lookup_page('Invalid or expired code.', step='code')
        request.session.pop('sj_otp_id', None)
        request.session['sj_app_id'] = otp.application_id.id
        request.session['sj_until'] = time.time() + SESSION_SECONDS
        app = _session_app()
        return _update_page(app) if app else _lookup_page('This application can no longer be updated.')

    @http.route('/join/update/submit', type='http', auth='public', website=True, methods=['POST'], csrf=True,
                max_content_length=MAX_REQUEST_BYTES)
    def update_submit(self, **post):
        app = _session_app()
        if not app:
            return _lookup_page('Session expired or application locked. Please verify again.')

        vals = {}
        for field in ['full_name', 'location', 'address', 'bank_account_name',
                      'bank_account_number', 'bank_name', 'bank_ifsc', 'bank_branch']:
            v = post.get(field, '').strip()
            if v and v != (app[field] or ''):
                vals[field] = v
        error = _save_uploads(vals)
        if error:
            return _update_page(app, error=error)
        if not vals:
            return _update_page(app, error='Nothing to update.')

        try:
            with request.env.cr.savepoint():
                app.write(vals)
                app.message_post(body='Updated by applicant: %s' % ', '.join(
                    app._fields[k].string for k in vals if not k.endswith('_filename')))
        except ValidationError as e:
            return _update_page(app, error=e.args[0])
        except Exception:
            _logger.exception('Error updating application')
            return _update_page(app, error='An error occurred. Please try again.')
        return _update_page(app, success=True)
