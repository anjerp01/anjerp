/** @odoo-module **/

import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillStart, useState } from "@odoo/owl";

export class ReplenishmentRequestDialog extends Component {
    static template = "otm_petty_cash.ReplenishmentRequestDialog";
    static components = { Dialog };
    static props = {
        close: Function,
        defaultBranchId: { type: Number, optional: true },
        onSuccess: { type: Function, optional: true },
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");

        this.state = useState({
            branches: [],
            branchId: this.props.defaultBranchId || null,
            accounts: [],
            accountId: null,
            requestedAmount: 0,
            reason: "",
            error: "",
            saving: false,
        });

        onWillStart(async () => {
            this.state.branches = await this.orm.searchRead(
                "otm.petty.cash.branch", [], ["id", "name", "code"]);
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

    get canSubmit() {
        return (
            this.state.branchId &&
            this.state.accountId &&
            Number(this.state.requestedAmount) > 0 &&
            this.state.reason.trim().length > 0 &&
            !this.state.saving
        );
    }

    async submitRequest() {
        this.state.error = "";
        if (!this.canSubmit) {
            this.state.error = "Please select a branch, cash account, an amount greater than zero, and a reason.";
            return;
        }
        this.state.saving = true;
        try {
            const [requestId] = await this.orm.create("otm.petty.cash.replenishment", [{
                branch_id: this.state.branchId,
                account_id: this.state.accountId,
                requested_amount: this.state.requestedAmount,
                reason: this.state.reason,
            }]);
            await this.orm.call("otm.petty.cash.replenishment", "action_submit", [[requestId]]);
            this.notification.add("Refill request submitted.", { type: "success" });
            if (this.props.onSuccess) {
                this.props.onSuccess();
            }
            this.props.close();
        } catch (error) {
            this.state.error = (error?.data?.message) || "Could not submit the refill request.";
        } finally {
            this.state.saving = false;
        }
    }
}
