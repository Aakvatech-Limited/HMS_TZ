<template>
  <div class="flex flex-col gap-6">
    <SlotFields :form="form" />

    <PaymentSection
      :form="form"
      :is-insurance="isInsurance"
      :is-nhif="isNhif"
      :can-check-card="canCheckCard"
      :checking="busy"
      :card-needs-check="cardNeedsCheck"
      @set-payment="setPayment"
      @change-card="changeCard"
      @check-card="checkCard"
      @select-subscription="selectSubscription"
    />

    <PatientSection
      :form="form"
      @select-patient="selectPatient"
      @set-patient-mode="setPatientMode"
    />

    <SubscriptionSection
      v-if="isInsurance"
      :form="form"
      @select-subscription="selectSubscription"
    />

    <NhifVerificationSection
      v-if="form.payment === 'NHIF'"
      :form="form"
      :api-enabled="settings.enable_nhif_api"
      :authorizing="busy"
      :can-authorize="canAuthorize"
      @authorize="authorizeNhif(captureBiometric)"
    />
    <JubileeAuthorizationSection
      v-else-if="isInsurance"
      :form="form"
      :api-enabled="form.payment === 'Jubilee' && settings.enable_jubilee_api"
      :authorizing="busy"
      :can-authorize="canAuthorizeJubilee"
      @authorize="authorizeJubilee"
    />

    <BiometricCaptureDialog
      v-model:show="showCapture"
      :method="form.verification.method"
      @captured="onCaptured"
    />
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from "vue";
import BiometricCaptureDialog from "./BiometricCaptureDialog.vue";
import JubileeAuthorizationSection from "./JubileeAuthorizationSection.vue";
import NhifVerificationSection from "./NhifVerificationSection.vue";
import PatientSection from "./PatientSection.vue";
import PaymentSection from "./PaymentSection.vue";
import SlotFields from "./SlotFields.vue";
import SubscriptionSection from "./SubscriptionSection.vue";
import { useBookingForm } from "./useBookingForm";

const props = defineProps({
  company: { type: String, default: "" },
  practitioner: { type: String, default: "" },
  department: { type: String, default: "" },
  appointmentDate: { type: String, default: "" },
  appointmentTime: { type: String, default: "" },
});
const emit = defineEmits(["progress", "created"]);

const {
  form,
  settings,
  busy,
  status,
  isInsurance,
  isNhif,
  canCheckCard,
  creates,
  canAuthorize,
  canAuthorizeJubilee,
  cardNeedsCheck,
  changeCard,
  canSubmit,
  loadSettings,
  setPayment,
  setPatientMode,
  selectPatient,
  selectSubscription,
  checkCard,
  authorizeNhif,
  authorizeJubilee,
  book,
} = useBookingForm({
  company: props.company,
  practitioner: props.practitioner,
  department: props.department,
  appointment_date: props.appointmentDate,
  appointment_time: props.appointmentTime,
});

const showCapture = ref(false);
let resolveCapture = null;

const captureBiometric = () =>
  new Promise((resolve) => {
    resolveCapture = resolve;
    showCapture.value = true;
  });

const onCaptured = (result) => {
  resolveCapture?.(result);
  resolveCapture = null;
};

const submit = async () => {
  const appointment = await book();
  if (appointment) emit("created", appointment, form.payment);
};

// The progress overlay would cover the capture dialog, so it waits until the capture is done.
watch([busy, status, showCapture], () =>
  emit("progress", {
    busy: busy.value && !showCapture.value,
    ...status.value,
  })
);

onMounted(loadSettings);

defineExpose({ submit, canSubmit, creates });
</script>
