/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { Layout } from "@web/search/layout";
import { formatMonetary } from "@web/views/fields/formatters";
import { Component, onWillStart, useRef, useState, useEffect } from "@odoo/owl";
import { TransferRequestDialog } from "./transfer_request_dialog";
import { ExpenseRequestDialog } from "./expense_request_dialog";
import { ReplenishmentRequestDialog } from "./replenishment_request_dialog";

export class PettyCashDashboard extends Component {
    static template = "otm_petty_cash.Dashboard";
    static components = { Layout };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.dialogService = useService("dialog");
        this.categoryChartRef = useRef("categoryChart");
        this.trendChartRef = useRef("trendChart");
        this.branchChartRef = useRef("branchChart");
        this.charts = {};

        this.state = useState({
            data: null,
            loading: true,
        });

        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            await this.fetchData();
        });

        useEffect(
            () => {
                if (this.state.data) {
                    this.renderCharts();
                }
                return () => {
                    Object.values(this.charts).forEach((c) => c && c.destroy());
                };
            },
            () => [this.state.data]
        );
    }

    get display() {
        return { controlPanel: {} };
    }

    async fetchData() {
        this.state.loading = true;
        this.state.data = await this.orm.call(
            "otm.petty.cash.expense", "get_dashboard_data", []);
        this.state.loading = false;
    }

    formatMonetary(value) {
        return formatMonetary(value || 0, { currencyId: this.state.data?.currency_id });
    }

    renderCharts() {
        Object.values(this.charts).forEach((c) => c && c.destroy());
        const { category_data: categoryData, trend_data: trendData } = this.state.data;

        if (this.categoryChartRef.el) {
            this.charts.category = new Chart(this.categoryChartRef.el, {
                type: "doughnut",
                data: {
                    labels: categoryData.map((r) => r.label),
                    datasets: [{
                        data: categoryData.map((r) => r.value),
                        backgroundColor: [
                            "#00796B", "#FFC107", "#5C6BC0", "#EF5350", "#26A69A",
                            "#8D6E63", "#7E57C2", "#42A5F5", "#FF7043", "#66BB6A",
                        ],
                    }],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
                },
            });
        }

        if (this.trendChartRef.el) {
            this.charts.trend = new Chart(this.trendChartRef.el, {
                type: "bar",
                data: {
                    labels: trendData.map((r) => r.label),
                    datasets: [{
                        label: "Expenses",
                        data: trendData.map((r) => r.value),
                        backgroundColor: "#00796B",
                        borderRadius: 4,
                    }],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: { y: { beginAtZero: true } },
                },
            });
        }

        if (this.branchChartRef.el) {
            const overview = this.state.data.branch_overview || [];
            this.charts.branch = new Chart(this.branchChartRef.el, {
                type: "bar",
                data: {
                    labels: overview.map((r) => r.name),
                    datasets: [{
                        label: "This Month's Expense",
                        data: overview.map((r) => r.month_expense),
                        backgroundColor: overview.map((r, i) => (i === 0 && r.month_expense ? "#EF5350" : "#5C6BC0")),
                        borderRadius: 4,
                    }],
                },
                options: {
                    indexAxis: "y",
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: { x: { beginAtZero: true } },
                },
            });
        }
    }

    openExpense(id) {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "otm.petty.cash.expense",
            res_id: id,
            views: [[false, "form"]],
        });
    }

    openTransfer(id) {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "otm.petty.cash.transfer",
            res_id: id,
            views: [[false, "form"]],
        });
    }

    openNewTransferRequest() {
        this.dialogService.add(TransferRequestDialog, {
            defaultSourceBranchId: this.state.data?.own_branch_id || undefined,
            onSuccess: () => this.fetchData(),
        });
    }

    openNewExpenseRequest() {
        this.dialogService.add(ExpenseRequestDialog, {
            defaultBranchId: this.state.data?.own_branch_id || undefined,
            onSuccess: () => this.fetchData(),
        });
    }

    openNewReplenishmentRequest() {
        this.dialogService.add(ReplenishmentRequestDialog, {
            defaultBranchId: this.state.data?.own_branch_id || undefined,
            onSuccess: () => this.fetchData(),
        });
    }

    openReplenishment(id) {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "otm.petty.cash.replenishment",
            res_id: id,
            views: [[false, "form"]],
        });
    }

    openReplenishmentList(stateFilter) {
        const domain = stateFilter ? [["state", "in", stateFilter]] : [];
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: "Replenishment",
            res_model: "otm.petty.cash.replenishment",
            views: [[false, "list"], [false, "form"]],
            domain,
        });
    }

    openTransferList(stateFilter) {
        const domain = stateFilter ? [["state", "in", stateFilter]] : [];
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: "Transfers",
            res_model: "otm.petty.cash.transfer",
            views: [[false, "list"], [false, "form"]],
            domain,
        });
    }

    openBranch(id) {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "otm.petty.cash.branch",
            res_id: id,
            views: [[false, "form"]],
        });
    }

    openList(stateFilter) {
        const domain = stateFilter ? [["state", "in", stateFilter]] : [];
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: "Expenses",
            res_model: "otm.petty.cash.expense",
            views: [[false, "list"], [false, "form"]],
            domain,
        });
    }
}

registry.category("actions").add("otm_petty_cash_dashboard", PettyCashDashboard);
