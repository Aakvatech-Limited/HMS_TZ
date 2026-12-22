const RECEPTION_API = "hms_tz.api.reception";

export const RECEPTION_SUMMARY_METHOD = `${RECEPTION_API}.get_reception_summary`;
export const MAKE_DEPOSIT_METHOD = `${RECEPTION_API}.make_deposit`;

const MAKE_PAYMENTS_API = "hms_tz.api.make_payments";
export const UNPAID_SERVICES_METHOD = `${MAKE_PAYMENTS_API}.get_unpaid_services`;
export const DRAFT_INVOICES_METHOD = `${MAKE_PAYMENTS_API}.get_draft_invoices`;
export const REQUEST_DISCOUNT_METHOD = `${MAKE_PAYMENTS_API}.request_discount`;

export const DEFAULT_ITEM_TAX_TEMPLATE_METHOD =
  "hms_tz.api.item_tax.get_default_item_tax_template";

const CLAIMS_API = "hms_tz.api.claims";
export const CLAIM_APPOINTMENTS_METHOD = `${CLAIMS_API}.search_claim_appointments`;
export const CLAIM_PREVIEW_METHOD = `${CLAIMS_API}.get_claim_preview`;
export const CREATE_CLAIM_METHOD = `${CLAIMS_API}.create_claim`;

export const formatAmount = (amount, currency) =>
  new Intl.NumberFormat(undefined, {
    style: currency ? "currency" : "decimal",
    currency: currency || undefined,
    maximumFractionDigits: 0,
  }).format(amount || 0);

const ORDER_TYPES = {
  "Lab Prescription": "Lab",
  "Radiology Procedure Prescription": "Radiology",
  "Procedure Prescription": "Procedure",
  "Drug Prescription": "Medication",
  "Therapy Plan Detail": "Therapy",
  "Inpatient Occupancy": "Bed",
  "Inpatient Consultancy": "Ward round",
  "Consumable Item": "Consumable",
  "Patient Appointment": "Consultation",
};
export const orderType = (doctype) =>
  ORDER_TYPES[doctype] || doctype || "Other";

const SALES_ORDERS_API = "hms_tz.api.sales_orders";
export const SALES_ORDERS_METHOD = `${SALES_ORDERS_API}.get_sales_orders`;
export const SALES_ORDER_METHOD = `${SALES_ORDERS_API}.get_sales_order`;
export const SUBMIT_SALES_ORDER_METHOD = `${SALES_ORDERS_API}.submit_sales_order`;
export const MEDICATION_CHANGE_METHOD = `${SALES_ORDERS_API}.request_medication_change`;
export const CREATE_ORDER_INVOICE_METHOD = `${SALES_ORDERS_API}.create_invoice`;
export const SALES_ITEMS_METHOD = `${SALES_ORDERS_API}.get_sales_items`;
export const CREATE_SALES_ORDER_METHOD = `${SALES_ORDERS_API}.create_sales_order`;
export const SAVE_SALES_ORDER_METHOD = `${SALES_ORDERS_API}.save_sales_order`;

const MY_INVOICES_API = "hms_tz.api.my_invoices";
export const MY_INVOICES_METHOD = `${MY_INVOICES_API}.get_my_invoices`;
export const INVOICE_METHOD = `${MY_INVOICES_API}.get_invoice`;
export const SAVE_INVOICE_METHOD = `${MY_INVOICES_API}.save_invoice`;
export const GENERATE_VFD_METHOD = `${MY_INVOICES_API}.generate_vfd`;

// The invoice's default print format in a new tab, with the browser's print dialog.
export const printInvoice = (name) =>
  window.open(
    `/printview?doctype=Sales%20Invoice&name=${encodeURIComponent(
      name
    )}&trigger_print=1`,
    "_blank"
  );
