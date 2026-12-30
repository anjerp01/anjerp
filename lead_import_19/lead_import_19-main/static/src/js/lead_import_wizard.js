/** @odoo-module **/
import { registry } from "@web/core/registry";
import { Component } from "@odoo/owl";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

class LeadImportPreviewWidget extends Component {
    static template = "lead_import_19.PreviewWidget";
    static props = { ...standardFieldProps };
    get data() {
        try {
            const rows = JSON.parse(this.props.record.data[this.props.name] || '[]');
            if (!rows.length) return { headers: [], rows: [] };
            const headers = Object.keys(rows[0]).filter(h => !h.startsWith('_'));
            return { headers, rows: rows.map(r => headers.map(h => r[h] || '')) };
        } catch { return { headers: [], rows: [] }; }
    }
}

class LeadImportResultWidget extends Component {
    static template = "lead_import_19.ResultWidget";
    static props = { ...standardFieldProps };
    get result() {
        try { return JSON.parse(this.props.record.data[this.props.name] || 'null'); }
        catch { return null; }
    }
}

registry.category("fields").add("lead_import_preview", {
    component: LeadImportPreviewWidget,
    displayName: "Lead Import Preview",
    supportedTypes: ["text"],
});
registry.category("fields").add("lead_import_result", {
    component: LeadImportResultWidget,
    displayName: "Lead Import Result",
    supportedTypes: ["text"],
});
