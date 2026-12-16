import { useDoctype } from "frappe-ui";
import { callMethod } from "./api";

const INSURANCE_API = "hms_tz.api.appointment_insurance";

export const PAYMENT_OPTIONS = [
  { label: "Cash", value: "Cash" },
  { label: "NHIF", value: "NHIF" },
  { label: "Jubilee", value: "Jubilee" },
  { label: "Other insurance", value: "Other" },
];

// NHIF can take up to a minute to authorize, so the progress says so.
export const NHIF_WAIT_MESSAGE =
  "Waiting for NHIF. This can take up to a minute.";

export const SEARCH_PATIENTS_METHOD = `${INSURANCE_API}.search_patients`;

export const getInsuranceApiSettings = (company) =>
  callMethod(`${INSURANCE_API}.get_insurance_api_settings`, { company });

export const checkCard = (company, provider, card_no, card_type) =>
  callMethod(`${INSURANCE_API}.check_card`, {
    company,
    provider,
    card_no,
    card_type,
  });

export const getCardTypes = () =>
  callMethod("hms_tz.nhif.api.patient.get_card_verifier");

export const searchSubscriptions = (provider, txt, patient) =>
  callMethod(`${INSURANCE_API}.search_subscriptions`, {
    provider,
    txt,
    patient,
  });

export const getSubscription = (name) =>
  callMethod(`${INSURANCE_API}.get_subscription`, { name });

export const getPatient = (name) =>
  callMethod(`${INSURANCE_API}.get_patient`, { name });

const patients = useDoctype("Patient");

export const createPatient = (patient) => patients.insert.submit(patient);

export const createSubscription = (subscription_data) =>
  callMethod(`${INSURANCE_API}.create_insurance_subscription`, {
    subscription_data,
  });

export const authorizeNhifPatient = (args) =>
  callMethod(`${INSURANCE_API}.authorize_nhif_patient`, args);

export const authorizeJubileePatient = (args) =>
  callMethod(`${INSURANCE_API}.authorize_jubilee_patient`, args);

export const validateNewPatientCashBooking = (args) =>
  callMethod("hms_tz.api.appointment.validate_new_patient_cash_booking", args);

export const checkPatientCanBook = (patient) =>
  callMethod("hms_tz.api.appointment.check_patient_can_book", { patient });

export const createAppointment = (appointment_data) =>
  callMethod("hms_tz.api.appointment.create_appointment", {
    appointment_data,
  });

export const authorizeJubileeAppointment = (args) =>
  callMethod(`${INSURANCE_API}.authorize_jubilee_appointment`, args);

export const authorizeNhifAppointment = (args) =>
  callMethod(`${INSURANCE_API}.authorize_nhif_appointment`, args);
