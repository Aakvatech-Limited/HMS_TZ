const RECEPTION_API = "hms_tz.api.reception";

export const RECEPTION_SUMMARY_METHOD = `${RECEPTION_API}.get_reception_summary`;
export const COLLECT_DEPOSIT_METHOD = `${RECEPTION_API}.collect_deposit`;
export const MY_INVOICES_METHOD = `${RECEPTION_API}.get_my_invoices`;

export const formatAmount = (amount, currency) =>
  new Intl.NumberFormat(undefined, {
    style: currency ? "currency" : "decimal",
    currency: currency || undefined,
    maximumFractionDigits: 0,
  }).format(amount || 0);
