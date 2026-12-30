/** @odoo-module **/

import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillStart, useState, useRef } from "@odoo/owl";

const PAYMENT_MODES = [
    { value: "cash", label: "Cash" },
    { value: "upi", label: "UPI" },
    { value: "card", label: "Card" },
    { value: "bank_transfer", label: "Bank Transfer" },
];

const GST_TYPES = [
    { value: "none", label: "No GST" },
    { value: "exclusive", label: "Exclude GST" },
    { value: "inclusive", label: "Include GST" },
];

const GST_PRESETS = [0, 5, 12, 18, 28];

export class ExpenseRequestDialog extends Component {
    static template = "otm_petty_cash.ExpenseRequestDialog";
    static components = { Dialog };
    static props = {
        close: Function,
        defaultBranchId: { type: Number, optional: true },
        onSuccess: { type: Function, optional: true },
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.paymentModes = PAYMENT_MODES;
        this.gstTypes = GST_TYPES;
        this.gstPresets = GST_PRESETS;
        this.fileInputRef = useRef("fileInput");

        this.state = useState({
            branches: [],
            categories: [],
            branchId: this.props.defaultBranchId || null,
            accounts: [],
            accountId: null,
            categoryId: null,
            paymentMode: "cash",
            gstType: "none",
            gstPercentage: 0,
            amount: 0,
            description: "",
            files: [],
            error: "",
            saving: false,
        });

        onWillStart(async () => {
            const [branches, categories] = await Promise.all([
                this.orm.searchRead("otm.petty.cash.branch", [], ["id", "name", "code"]),
                this.orm.searchRead("otm.petty.cash.category", [], ["id", "name"], { order: "name" }),
            ]);
            this.state.branches = branches;
            this.state.categories = categories;
            if (this.state.branchId) {
                await this.loadAccounts(this.state.branchId);
            }
        });
    }

    async loadAccounts(branchId) {
        const accounts = await this.orm.searchRead(
            "otm.petty.cash.account",
            [["branch_id", "=", branchId], ["state", "=", "active"]],
            ["id", "name"],
            { order: "name" });
        this.state.accounts = accounts;
        const mainCash = accounts.find((a) => a.name === "Main Cash");
        this.state.accountId = (mainCash || accounts[0] || {}).id || null;
    }

    async selectBranch(branchId) {
        if (this.state.branchId === branchId) {
            return;
        }
        this.state.branchId = branchId;
        this.state.accountId = null;
        this.state.accounts = [];
        await this.loadAccounts(branchId);
    }

    selectAccount(accountId) {
        this.state.accountId = accountId;
    }

    selectCategory(categoryId) {
        this.state.categoryId = categoryId;
    }

    selectPaymentMode(mode) {
        this.state.paymentMode = mode;
    }

    selectGstType(type) {
        this.state.gstType = type;
        if (type === "none") {
            this.state.gstPercentage = 0;
        }
    }

    selectGstPreset(pct) {
        this.state.gstPercentage = pct;
    }

    /**
     * Mirrors the backend's _apply_gst_calculation() exactly, so the
     * numbers shown here match what gets stored: 'none' -> no tax;
     * 'exclusive' -> tax added on top of the entered (base) amount;
     * 'inclusive' -> the entered amount is treated as the GST-inclusive
     * bill total and split back into base + tax.
     */
    get computed() {
        const amount = Number(this.state.amount) || 0;
        const pct = Number(this.state.gstPercentage) || 0;
        if (this.state.gstType === "none" || !pct) {
            return { base: amount, tax: 0, total: amount };
        }
        const rate = pct / 100;
        if (this.state.gstType === "exclusive") {
            const tax = Math.round(amount * rate * 100) / 100;
            return { base: amount, tax, total: amount + tax };
        }
        // inclusive
        const base = Math.round((amount / (1 + rate)) * 100) / 100;
        const tax = Math.round((amount - base) * 100) / 100;
        return { base, tax, total: amount };
    }

    triggerFilePicker() {
        this.fileInputRef.el?.click();
    }

    onFilesSelected(ev) {
        const newFiles = Array.from(ev.target.files || []);
        this.state.files.push(...newFiles);
        ev.target.value = "";
    }

    removeFile(index) {
        this.state.files.splice(index, 1);
    }

    fileToBase64(file) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result.split(",")[1] || "");
            reader.onerror = reject;
            reader.readAsDataURL(file);
        });
    }

    get canSubmit() {
        return (
            this.state.branchId &&
            this.state.accountId &&
            this.state.categoryId &&
            Number(this.state.amount) > 0 &&
            !this.state.saving
        );
    }

    async submitRequest() {
        this.state.error = "";
        if (!this.canSubmit) {
            this.state.error = "Please select a branch, cash account, category, and an amount greater than zero.";
            return;
        }
        this.state.saving = true;
        try {
            let attachmentIds = [];
            if (this.state.files.length) {
                const attachmentVals = await Promise.all(this.state.files.map(async (file) => ({
                    name: file.name,
                    datas: await this.fileToBase64(file),
                    mimetype: file.type || "application/octet-stream",
                })));
                attachmentIds = await this.orm.create("ir.attachment", attachmentVals);
            }

            const { base, tax } = this.computed;
            const [expenseId] = await this.orm.create("otm.petty.cash.expense", [{
                branch_id: this.state.branchId,
                cash_account_id: this.state.accountId,
                category_id: this.state.categoryId,
                payment_mode: this.state.paymentMode,
                gst_type: this.state.gstType,
                gst_percentage: this.state.gstPercentage,
                amount: base,
                tax_amount: tax,
                description: this.state.description,
                bill_attachment_ids: attachmentIds.length ? [[6, 0, attachmentIds]] : [],
            }]);
            await this.orm.call("otm.petty.cash.expense", "action_submit", [[expenseId]]);
            this.notification.add("Expense submitted.", { type: "success" });
            if (this.props.onSuccess) {
                this.props.onSuccess();
            }
            this.props.close();
        } catch (error) {
            this.state.error = (error?.data?.message) || "Could not submit the expense.";
        } finally {
            this.state.saving = false;
        }
    }
}
