/** @odoo-module **/

import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillStart, useState } from "@odoo/owl";

export class TransferRequestDialog extends Component {
    static template = "otm_petty_cash.TransferRequestDialog";
    static components = { Dialog };
    static props = {
        close: Function,
        defaultSourceBranchId: { type: Number, optional: true },
        onSuccess: { type: Function, optional: true },
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");

        this.state = useState({
            branches: [],
            sourceBranchId: this.props.defaultSourceBranchId || null,
            sourceAccounts: [],
            sourceAccountId: null,
            destinationBranchId: null,
            destinationAccounts: [],
            destinationAccountId: null,
            amount: 0,
            reference: "",
            reason: "",
            error: "",
            saving: false,
        });

        onWillStart(async () => {
            this.state.branches = await this.orm.searchRead(
                "otm.petty.cash.branch", [], ["id", "name", "code"]);
            if (this.state.sourceBranchId) {
                await this.loadAccounts("source", this.state.sourceBranchId);
            }
        });
    }

    async loadAccounts(side, branchId) {
        const accounts = await this.orm.searchRead(
            "otm.petty.cash.account",
            [["branch_id", "=", branchId], ["state", "=", "active"]],
            ["id", "name"],
            { order: "name" });
        if (side === "source") {
            this.state.sourceAccounts = accounts;
            this.state.sourceAccountId = this.pickDefaultAccount(accounts);
        } else {
            this.state.destinationAccounts = accounts;
            this.state.destinationAccountId = this.pickDefaultAccount(accounts);
        }
    }

    pickDefaultAccount(accounts) {
        const mainCash = accounts.find((a) => a.name === "Main Cash");
        return (mainCash || accounts[0] || {}).id || null;
    }

    async selectSourceBranch(branchId) {
        if (this.state.sourceBranchId === branchId) {
            return;
        }
        this.state.sourceBranchId = branchId;
        this.state.sourceAccountId = null;
        this.state.sourceAccounts = [];
        await this.loadAccounts("source", branchId);
    }

    async selectDestinationBranch(branchId) {
        if (this.state.destinationBranchId === branchId) {
            return;
        }
        this.state.destinationBranchId = branchId;
        this.state.destinationAccountId = null;
        this.state.destinationAccounts = [];
        await this.loadAccounts("destination", branchId);
    }

    selectSourceAccount(accountId) {
        this.state.sourceAccountId = accountId;
    }

    selectDestinationAccount(accountId) {
        this.state.destinationAccountId = accountId;
    }

    get destinationBranches() {
        return this.state.branches.filter((b) => b.id !== this.state.sourceBranchId);
    }

    get canSubmit() {
        return (
            this.state.sourceBranchId &&
            this.state.sourceAccountId &&
            this.state.destinationBranchId &&
            this.state.destinationAccountId &&
            this.state.amount > 0 &&
            !this.state.saving
        );
    }

    async submitRequest() {
        this.state.error = "";
        if (!this.canSubmit) {
            this.state.error = "Please select both branches, both accounts, and an amount greater than zero.";
            return;
        }
        this.state.saving = true;
        try {
            const [transferId] = await this.orm.create("otm.petty.cash.transfer", [{
                source_branch_id: this.state.sourceBranchId,
                source_account_id: this.state.sourceAccountId,
                destination_branch_id: this.state.destinationBranchId,
                destination_account_id: this.state.destinationAccountId,
                amount: this.state.amount,
                reference: this.state.reference,
                reason: this.state.reason,
            }]);
            await this.orm.call("otm.petty.cash.transfer", "action_submit", [[transferId]]);
            this.notification.add("Transfer request submitted.", { type: "success" });
            if (this.props.onSuccess) {
                this.props.onSuccess();
            }
            this.props.close();
        } catch (error) {
            this.state.error = (error?.data?.message) || "Could not submit the transfer request.";
        } finally {
            this.state.saving = false;
        }
    }
}
