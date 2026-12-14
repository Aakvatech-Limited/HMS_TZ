const RECEPTION_API = "hms_tz.api.reception";

export const RECEPTION_SUMMARY_METHOD = `${RECEPTION_API}.get_reception_summary`;
export const MAKE_DEPOSIT_METHOD = `${RECEPTION_API}.make_deposit`;
export const MY_INVOICES_METHOD = `${RECEPTION_API}.get_my_invoices`;

const MAKE_PAYMENTS_API = "hms_tz.api.make_payments";
export const UNPAID_SERVICES_METHOD = `${MAKE_PAYMENTS_API}.get_unpaid_services`;
export const DRAFT_INVOICES_METHOD = `${MAKE_PAYMENTS_API}.get_draft_invoices`;
export const REQUEST_DISCOUNT_METHOD = `${MAKE_PAYMENTS_API}.request_discount`;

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
