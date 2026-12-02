/**
 * ConsumableDialog
 * Books consumable items for a patient from any form.
 *
 * Usage:
 * new ConsumableDialog({
 *   patient: frm.doc.patient,
 *   patient_name: frm.doc.patient_name,
 *   company: frm.doc.company,
 *   appointment: frm.doc.appointment,
 *   payment_type: "Cash" | "Insurance",
 *   insurance_subscription: frm.doc.insurance_subscription,
 *   insurance_company: frm.doc.insurance_company,
 *   insurance_coverage_plan: frm.doc.insurance_coverage_plan,
 *   prescribed_by: frm.doc.practitioner,
 *   source_doctype: frm.doc.doctype,
 *   source_docname: frm.doc.name,
 *   service_name: frm.doc.template,
 *   on_success: () => frm.reload_doc(),
 * });
 */

const CONSUMABLE_API =
  "hms_tz.hms_tz.doctype.consumable_record.consumable_api";

class ConsumableDialog {
  constructor(options) {
    this.options = Object.assign({}, options || {});
    if (!this.options.patient) {
      frappe.msgprint(__("Please select a Patient first."));
      return;
    }
    if (!this.options.company) {
      frappe.msgprint(__("Company is required."));
      return;
    }
    this.is_insurance = this.options.payment_type === "Insurance";
    this.previous_item_codes = {};
    this.init();
  }

  async init() {
    const { message } = await frappe.db.get_value(
      "HMS TZ Setting",
      { company: this.options.company },
      "consumable_item_group"
    );
    this.consumable_item_group = message && message.consumable_item_group;
    this.make_dialog();
    this.bind_item_events();
    this.set_patient_name();
    this.dialog.show();
  }

  make_dialog() {
    this.dialog = new frappe.ui.Dialog({
      title: __("Add Consumable Items"),
      size: "extra-large",
      fields: [
        ...this.get_header_fields(),
        { fieldtype: "Section Break", label: __("Consumable Items") },
        {
          fieldname: "items",
          fieldtype: "Table",
          label: __("Items"),
          cannot_add_rows: false,
          in_place_edit: true,
          data: [],
          fields: this.get_item_fields(),
        },
      ],
      primary_action_label: __("Create"),
      primary_action: () => this.create(),
    });
    this.grid = this.dialog.fields_dict.items.grid;
  }

  get_header_fields() {
    const opts = this.options;
    const insurance_only = "eval:doc.payment_type=='Insurance'";
    return [
      { fieldtype: "Section Break", label: __("Patient Details") },
      {
        fieldname: "patient",
        fieldtype: "Link",
        label: __("Patient"),
        options: "Patient",
        default: opts.patient,
        read_only: 1,
      },
      {
        fieldname: "patient_name",
        fieldtype: "Data",
        label: __("Patient Name"),
        default: opts.patient_name || "",
        read_only: 1,
      },
      { fieldtype: "Column Break" },
      {
        fieldname: "company",
        fieldtype: "Link",
        label: __("Company"),
        options: "Company",
        default: opts.company,
        read_only: 1,
      },
      {
        fieldname: "payment_type",
        fieldtype: "Select",
        label: __("Payment Type"),
        options: "\nCash\nInsurance",
        default: opts.payment_type || "",
        read_only: 1,
      },
      {
        fieldname: "total_amount",
        fieldtype: "Currency",
        label: __("Total Amount"),
        read_only: 1,
        default: 0,
      },
      { fieldtype: "Column Break" },
      {
        fieldname: "insurance_subscription",
        fieldtype: "Link",
        label: __("Insurance Subscription"),
        options: "Healthcare Insurance Subscription",
        default: opts.insurance_subscription || "",
        read_only: 1,
        hidden: 1,
      },
      {
        fieldname: "insurance_coverage_plan",
        fieldtype: "Data",
        label: __("Coverage Plan"),
        default: opts.insurance_coverage_plan || "",
        read_only: 1,
        depends_on: insurance_only,
      },
      {
        fieldname: "insurance_company",
        fieldtype: "Link",
        label: __("Insurance Company"),
        options: "Healthcare Insurance Company",
        default: opts.insurance_company || "",
        read_only: 1,
        depends_on: insurance_only,
      },
      {
        fieldname: "warehouse",
        fieldtype: "Link",
        label: __("Warehouse"),
        options: "Warehouse",
        reqd: 1,
        default: this.get_only_permitted_warehouse(),
        get_query: () => ({
          filters: { is_group: 0, company: opts.company },
        }),
      },
      { fieldtype: "Section Break" },
      {
        fieldname: "source_doctype",
        fieldtype: "Select",
        label: __("Source Doctype"),
        options:
          "\nLab Test\nRadiology Examination\nClinical Procedure\nTherapy Session",
        default: opts.source_doctype || "",
      },
      { fieldtype: "Column Break" },
      {
        fieldname: "source_docname",
        fieldtype: "Dynamic Link",
        label: __("Source Document"),
        options: "source_doctype",
        default: opts.source_docname || "",
        get_query: () => ({
          filters: { patient: opts.patient, appointment: opts.appointment },
        }),
      },
      { fieldtype: "Column Break" },
      {
        fieldname: "service_name",
        fieldtype: "Data",
        label: __("Service Name"),
        default: opts.service_name || "",
      },
    ];
  }

  get_item_fields() {
    const hidden_data = (fieldname, label) => ({
      fieldname,
      fieldtype: "Data",
      label: __(label),
      hidden: 1,
    });
    return [
      {
        fieldname: "item_code",
        fieldtype: "Link",
        label: __("Item Code"),
        options: "Item",
        in_list_view: 1,
        reqd: 1,
        columns: 3,
        get_query: () => ({
          query: `${CONSUMABLE_API}.get_items_with_stock`,
          filters: {
            warehouse: this.dialog.get_value("warehouse"),
            item_group: this.consumable_item_group,
          },
        }),
      },
      {
        fieldname: "uom",
        fieldtype: "Link",
        label: __("UOM"),
        options: "UOM",
        in_list_view: 1,
        reqd: 1,
        columns: 1,
        get_query: (row) => ({
          query: "erpnext.controllers.queries.get_item_uom_query",
          filters: { item_code: row.item_code },
        }),
      },
      {
        fieldname: "qty_requested",
        fieldtype: "Float",
        label: __("Qty"),
        in_list_view: 1,
        default: 1,
        columns: 1,
      },
      {
        fieldname: "rate",
        fieldtype: "Currency",
        label: __("Rate"),
        in_list_view: 1,
        read_only: 1,
        columns: 1,
      },
      {
        fieldname: "amount",
        fieldtype: "Currency",
        label: __("Amount"),
        in_list_view: 1,
        read_only: 1,
        columns: 1,
      },
      {
        fieldname: "percent_covered",
        fieldtype: "Percent",
        label: __("%Covered"),
        in_list_view: 1,
        default: 100,
        read_only: !this.is_insurance,
        hidden: !this.is_insurance,
        columns: 1,
      },
      {
        fieldname: "payment_type",
        fieldtype: "Select",
        label: __("Payment Type"),
        options: "\nCash\nInsurance",
        in_list_view: 1,
        columns: 1,
      },
      {
        fieldname: "is_billable",
        fieldtype: "Check",
        label: __("Billable"),
        in_list_view: 1,
        default: 1,
        columns: 1,
      },
      { ...hidden_data("item_name", "Item Name"), read_only: 1 },
      {
        fieldname: "is_stock_item",
        fieldtype: "Check",
        label: __("Stock Item"),
        read_only: 1,
        hidden: 1,
      },
      hidden_data("price_list", "Price List"),
      hidden_data("stock_uom", "Stock UOM"),
      {
        fieldname: "conversion_factor",
        fieldtype: "Float",
        label: __("UOM Conversion Factor"),
        default: 1,
        hidden: 1,
      },
      {
        fieldname: "stock_uom_rate",
        fieldtype: "Currency",
        label: __("Rate per Stock UOM"),
        hidden: 1,
      },
      hidden_data("insurance_subscription", "Ins. Subscription"),
      hidden_data("insurance_company", "Ins. Company"),
      hidden_data("insurance_coverage_plan", "Coverage Plan"),
    ];
  }

  get_only_permitted_warehouse() {
    const permissions =
      frappe.defaults.get_user_permissions()["Warehouse"] || [];
    const warehouses = permissions
      .filter(
        (permission) =>
          !permission.applicable_for ||
          permission.applicable_for === "Consumable Record"
      )
      .map((permission) => permission.doc);
    return warehouses.length === 1 ? warehouses[0] : "";
  }

  set_patient_name() {
    if (this.options.patient_name) return;
    frappe.db.get_value(
      "Patient",
      this.options.patient,
      "patient_name",
      (r) => {
        if (r && r.patient_name) {
          this.dialog.set_value("patient_name", r.patient_name);
        }
      }
    );
  }

  get_row(cdn) {
    const grid_row = this.grid.grid_rows.find((row) => row.doc.name === cdn);
    return grid_row ? grid_row.doc : null;
  }

  refresh_row(cdn) {
    // grid.refresh() does not redraw cell values in dialog tables
    const grid_row = this.grid.grid_rows.find((row) => row.doc.name === cdn);
    if (grid_row) grid_row.refresh();
  }

  get_items() {
    return this.grid.grid_rows.map((row) => row.doc);
  }

  bind_item_events() {
    // The dialog grid calls on_add_row before it draws the row,
    // so defaults go on grid.df.data, not on the grid row doc.
    this.dialog.fields_dict.items.df.on_add_row = (row_idx) => {
      const row = this.grid.df.data[row_idx - 1];
      if (row) this.set_row_defaults(row);
    };

    const dialog = this;
    this.set_change_handler("item_code", function () {
      const row = this.doc;
      if (!row || !row.item_code) return;
      if (row.item_code === dialog.previous_item_codes[row.name]) return;
      dialog.previous_item_codes[row.name] = row.item_code;
      row.uom = "";
      row.conversion_factor = 1;
      dialog.fetch_item_details(row);
    });
    this.set_change_handler("uom", function () {
      const row = this.doc;
      if (row && row.item_code && row.uom) dialog.fetch_conversion_factor(row);
    });
    this.set_change_handler("qty_requested", function () {
      const row = this.doc;
      if (!row) return;
      dialog.set_amount(row);
      dialog.refresh_row(row.name);
      dialog.recalculate_total();
    });
    this.set_change_handler("payment_type", function () {
      const row = this.doc;
      if (!row) return;
      if (row.payment_type === "Cash") row.percent_covered = 100;
      if (row.item_code) dialog.fetch_item_details(row);
      dialog.refresh_row(row.name);
    });
  }

  set_change_handler(fieldname, handler) {
    // grid_row.make_control uses df.change for every field type,
    // including Link selection, where DOM change events do not fire.
    const docfield = this.grid.docfields.find(
      (df) => df.fieldname === fieldname
    );
    if (docfield) docfield.change = handler;
  }

  set_row_defaults(row) {
    const opts = this.options;
    row.payment_type = this.is_insurance ? "Insurance" : "Cash";
    row.percent_covered = 100;
    if (this.is_insurance) {
      row.insurance_subscription = opts.insurance_subscription || "";
      row.insurance_company = opts.insurance_company || "";
      row.insurance_coverage_plan = opts.insurance_coverage_plan || "";
    }
  }

  async fetch_item_details(row) {
    const cdn = row.name;
    const payment_type =
      row.payment_type || this.dialog.get_value("payment_type") || "";
    const { message: details } = await frappe.call({
      method: `${CONSUMABLE_API}.get_consumable_item_details`,
      args: {
        item_code: row.item_code,
        company: this.dialog.get_value("company"),
        payment_type: payment_type,
        insurance_subscription:
          this.dialog.get_value("insurance_subscription") || "",
        insurance_company: this.dialog.get_value("insurance_company") || "",
        patient: this.dialog.get_value("patient"),
        warehouse: this.dialog.get_value("warehouse"),
      },
    });
    const current_row = this.get_row(cdn);
    if (!details || !current_row) return;

    Object.assign(current_row, {
      item_name: details.item_name || "",
      stock_uom: details.uom || "",
      uom: current_row.uom || details.uom || "",
      is_stock_item: details.is_stock_item || 0,
      stock_uom_rate: flt(details.rate),
      price_list: details.price_list || "",
    });
    this.set_amount(current_row);
    this.refresh_row(cdn);
    this.recalculate_total();

    if (details.is_stock_item && flt(details.actual_qty) <= 0) {
      frappe.msgprint({
        title: __("No Stock"),
        message: __(
          "Item <b>{0}</b> has no stock in Warehouse <b>{1}</b>. Request it from the main store before you issue it.",
          [row.item_code, this.dialog.get_value("warehouse")]
        ),
        indicator: "red",
      });
    }
    if (payment_type === "Insurance" && this.is_nhif_plan()) {
      this.fetch_coverage_percent(current_row);
    }
    if (details.error) {
      frappe.msgprint({
        title: __("Rate Lookup Warning"),
        message: details.error,
        indicator: "orange",
      });
    }
  }

  async fetch_conversion_factor(row) {
    const cdn = row.name;
    let conversion_factor = 1;
    try {
      ({ message: conversion_factor } = await frappe.call({
        method: `${CONSUMABLE_API}.get_uom_conversion_factor`,
        args: { item_code: row.item_code, uom: row.uom },
      }));
    } catch (error) {
      const current_row = this.get_row(cdn);
      if (current_row) current_row.uom = current_row.stock_uom;
    }
    const current_row = this.get_row(cdn);
    if (!current_row) return;
    current_row.conversion_factor = flt(conversion_factor) || 1;
    this.set_amount(current_row);
    this.refresh_row(cdn);
    this.recalculate_total();
  }

  set_amount(row) {
    row.rate = flt(row.stock_uom_rate) * flt(row.conversion_factor || 1);
    row.amount = (flt(row.qty_requested) || 1) * row.rate;
  }

  is_nhif_plan() {
    const opts = this.options;
    return (
      opts.insurance_coverage_plan &&
      opts.insurance_company &&
      opts.insurance_company.includes("NHIF")
    );
  }

  async fetch_coverage_percent(row) {
    const cdn = row.name;
    const { message } = await frappe.call({
      method: `${CONSUMABLE_API}.get_nhif_coverage_percent`,
      args: {
        appointment: this.options.appointment,
        company: this.options.company,
        item_code: row.item_code,
        insurance_coverage_plan: this.options.insurance_coverage_plan,
        insurance_company: this.options.insurance_company,
        payment_type: row.payment_type,
      },
    });
    const current_row = this.get_row(cdn);
    if (message === undefined || !current_row) return;

    const percent = flt(message);
    current_row.percent_covered = percent;
    if (percent > 0 && percent < 100) {
      frappe.show_alert(
        {
          message: __(
            "Item <b>{0}</b> is covered at <b>{1}%</b>. Add another row for the remaining <b>{2}%</b> and set payment type to Cash.",
            [row.item_code, percent, 100 - percent]
          ),
          indicator: "orange",
        },
        10
      );
    } else if (percent === 0) {
      current_row.payment_type = "Cash";
      frappe.show_alert(
        {
          message: __(
            "Item <b>{0}</b> is not covered by insurance. Payment type changed to Cash.",
            [row.item_code]
          ),
          indicator: "red",
        },
        7
      );
    }
    this.refresh_row(cdn);
  }

  recalculate_total() {
    const total = this.get_items().reduce(
      (sum, item) => sum + flt(item.amount),
      0
    );
    this.dialog.set_value("total_amount", total);
  }

  validate_items(items) {
    if (!items.length) {
      frappe.msgprint(__("Please add at least one item."));
      return false;
    }
    for (const item of items) {
      if (!item.item_code) {
        frappe.msgprint(__("Row {0}: Item Code is required.", [item.idx]));
        return false;
      }
      if (flt(item.qty_requested) <= 0) {
        frappe.msgprint(
          __("Row {0}: Qty must be greater than 0.", [item.idx])
        );
        return false;
      }
    }
    return true;
  }

  async has_sufficient_deposit(items) {
    if (this.dialog.get_value("payment_type") !== "Cash") return true;
    const cash_total = items
      .filter((item) => !item.payment_type || item.payment_type === "Cash")
      .reduce((sum, item) => sum + flt(item.amount), 0);
    if (cash_total <= 0) return true;

    const { message } = await frappe.call({
      method: `${CONSUMABLE_API}.validate_patient_deposit`,
      args: {
        patient: this.dialog.get_value("patient"),
        company: this.dialog.get_value("company"),
        appointment: this.options.appointment || "",
        inpatient_record: this.options.inpatient_record || "",
        total_amount: cash_total,
      },
    });
    if (!message || message.has_sufficient_balance) return true;

    frappe.msgprint({
      title: __("Insufficient Deposit"),
      message: __(
        "Patient does not have sufficient deposit.<br>Required: <b>{0}</b><br>Available: <b>{1}</b><br>Please request the patient to deposit <b>{2}</b> more.",
        [
          format_currency(cash_total),
          format_currency(message.current_balance),
          format_currency(message.required_amount),
        ]
      ),
      indicator: "red",
    });
    return false;
  }

  get_payload(items) {
    const values = this.dialog.get_values();
    const opts = this.options;
    return {
      patient: values.patient,
      company: values.company,
      appointment: opts.appointment || "",
      encounter: opts.encounter || "",
      payment_type: values.payment_type,
      insurance_subscription: values.insurance_subscription || "",
      insurance_company: values.insurance_company || "",
      insurance_coverage_plan: values.insurance_coverage_plan || "",
      prescribed_by: opts.prescribed_by || "",
      source_doctype: opts.source_doctype || "",
      source_docname: opts.source_docname || "",
      items: items.map((item) => ({
        item_code: item.item_code,
        item_name: item.item_name,
        qty_requested: flt(item.qty_requested),
        warehouse: values.warehouse,
        rate: flt(item.rate),
        uom: item.uom,
        price_list: item.price_list,
        payment_type: item.payment_type || values.payment_type,
        percent_covered: flt(item.percent_covered) || 100,
        is_billable: item.is_billable ? 1 : 0,
        insurance_subscription: item.insurance_subscription || "",
        insurance_company: item.insurance_company || "",
        insurance_coverage_plan: item.insurance_coverage_plan || "",
      })),
    };
  }

  async create() {
    if (!this.dialog.get_values()) return;
    const items = this.get_items();
    if (!this.validate_items(items)) return;
    if (!(await this.has_sufficient_deposit(items))) return;

    frappe.dom.freeze(__("Creating Consumable Record..."));
    try {
      const { message } = await frappe.call({
        method: `${CONSUMABLE_API}.create_consumable_record`,
        args: { args: JSON.stringify(this.get_payload(items)) },
      });
      if (!message) return;
      frappe.show_alert(
        {
          message: message.message || __("Consumable Record created."),
          indicator: message.has_pending_payment ? "orange" : "green",
        },
        7
      );
      this.dialog.hide();
      if (this.options.on_success) this.options.on_success(message);
    } finally {
      frappe.dom.unfreeze();
    }
  }
}

window.ConsumableDialog = ConsumableDialog;
