<template>
  <Dialog
    :open="open"
    title="Create claim"
    icon="lucide-file-check"
    size="3xl"
    @update:open="emit('update:open', $event)"
  >
    <div class="flex flex-col gap-6">
      <DialogErrorPanel
        v-if="dialogError"
        :error="dialogError"
        @close="dialogError = null"
      />
      <div class="flex justify-center gap-2">
        <Button
          v-for="option in insurerOptions"
          :key="option.value"
          size="md"
          class="min-w-24"
          :variant="insurer === option.value ? 'solid' : 'outline'"
          :icon-left="insurer === option.value ? 'lucide-check' : undefined"
          :theme="insurer === option.value ? 'blue' : 'gray'"
          :label="option.label"
          @click="setInsurer(option.value)"
        />
      </div>
      <div class="grid grid-cols-2 gap-4">
        <Link
          :key="insurer"
          label="Appointment"
          :value="appointment"
          doctype="Patient Appointment"
          :search-method="CLAIM_APPOINTMENTS_METHOD"
          :filters="{ insurer }"
          :page-length="20"
          placeholder="Search by appointment, patient, card or authorization no"
          @change="(value) => (appointment = value || '')"
        >
          <template #item-label="{ option }">
            <div class="flex min-w-0 flex-col">
              <span class="truncate text-ink-gray-8">
                {{ option.patient_name }}
                <span class="text-ink-gray-5">· {{ option.value }}</span>
              </span>
              <span class="truncate text-sm text-ink-gray-5">
                {{ appointmentDetails(option).join(" · ") }}
              </span>
            </div>
          </template>
        </Link>
        <FormControl
          label="Company"
          :model-value="claim?.appointment.company || ''"
          disabled
        />
      </div>

      <template v-if="appointment">
        <div
          v-for="notice in claim?.notices || []"
          :key="notice"
          :class="[
            'flex items-start gap-2 rounded-6 border px-3 py-2 text-base',
            cardNotice(notice).classes,
          ]"
        >
          <span
            :class="[cardNotice(notice).icon, 'mt-0.5 size-4 shrink-0']"
            aria-hidden="true"
          />
          <span class="whitespace-pre-line">{{ notice }}</span>
        </div>
        <div
          v-if="preview.loading"
          class="flex items-center gap-2 text-sm text-ink-gray-6"
        >
          <LoadingIndicator class="size-4" />
          Building the claim...
        </div>

        <section v-else-if="claim" class="flex flex-col gap-2">
          <dl class="grid grid-cols-3 gap-x-4 gap-y-3">
            <div v-for="detail in details" :key="detail.label" class="min-w-0">
              <dt class="text-xs text-ink-gray-5">{{ detail.label }}</dt>
              <dd class="truncate text-base text-ink-gray-8">
                {{ detail.value || "-" }}
              </dd>
            </div>
          </dl>
          <div class="rounded-6 border border-outline-gray-2">
            <template v-if="showItems">
              <div
                :class="[
                  ITEM_GRID,
                  'border-b border-outline-gray-2 py-2 text-sm text-ink-gray-5',
                ]"
              >
                <span>Type</span>
                <span>Item</span>
                <span class="text-right">Qty</span>
                <span class="text-right">Rate</span>
                <span class="text-right">Amount</span>
              </div>
              <div class="max-h-64 overflow-y-auto">
                <div
                  v-for="(item, index) in claim.items"
                  :key="index"
                  :class="[ITEM_GRID, 'py-1.5 text-sm text-ink-gray-7']"
                >
                  <Badge :label="orderType(item.ref_doctype)" size="sm" />
                  <span class="truncate" :title="item.item_name">
                    {{ item.item_name || item.item_code }}
                  </span>
                  <span class="text-right tabular-nums">
                    {{ item.item_quantity }}
                  </span>
                  <span class="text-right tabular-nums">
                    {{ formatAmount(item.unit_price) }}
                  </span>
                  <span class="text-right tabular-nums">
                    {{ formatAmount(item.amount_claimed) }}
                  </span>
                </div>
              </div>
            </template>
            <div
              :class="[
                'flex items-center gap-3 px-3 py-2',
                showItems && 'border-t border-outline-gray-2',
              ]"
            >
              <Button
                size="sm"
                variant="ghost"
                :icon-left="
                  showItems ? 'lucide-chevron-up' : 'lucide-chevron-down'
                "
                :label="`${showItems ? 'Hide' : 'Show'} ${
                  claim.items.length
                } ${claim.items.length === 1 ? 'item' : 'items'}`"
                @click="showItems = !showItems"
              />
              <span class="ml-auto text-sm text-ink-gray-6">Total</span>
              <span class="text-base-semibold tabular-nums text-ink-gray-9">
                {{ formatAmount(claim.total_amount, claim.currency) }}
              </span>
            </div>
          </div>
        </section>

        <section v-if="claim?.items.length" class="flex flex-col gap-4">
          <div v-if="isNhif" class="flex justify-center gap-3">
            <button
              v-for="option in SIGN_OPTIONS"
              :key="option.value"
              type="button"
              :class="[
                'flex items-center gap-2 rounded-6 border px-3 py-1.5',
                signMethod === option.value
                  ? 'border-outline-gray-4 bg-surface-gray-2'
                  : 'border-outline-gray-2 hover:bg-surface-gray-1',
              ]"
              @click="setSignMethod(option.value)"
            >
              <span :class="[option.icon, 'size-4']" aria-hidden="true" />
              <span class="text-sm text-ink-gray-8">{{ option.label }}</span>
            </button>
          </div>
          <div
            v-if="isNhif && signMethod === 'signature'"
            class="grid grid-cols-2 gap-4"
          >
            <FormControl v-model="signer.name" label="Signer name" required />
            <FormControl
              v-model="signer.relation"
              type="select"
              label="Relationship to patient"
              :options="RELATION_OPTIONS"
            />
          </div>
          <SignaturePad
            v-if="signMethod === 'signature'"
            :key="appointment"
            v-model="signature"
          />
          <div v-else class="flex items-center gap-3">
            <span class="text-sm text-ink-gray-6">
              The claim is created as soon as the fingerprint is scanned.
            </span>
            <Button
              size="sm"
              icon-left="lucide-fingerprint"
              label="Scan fingerprint"
              :loading="creating"
              @click="showCapture = true"
            />
          </div>
        </section>
      </template>
    </div>

    <template #actions>
      <div class="flex justify-end gap-2">
        <Button label="Cancel" @click="emit('update:open', false)" />
        <Button
          v-if="signMethod === 'signature'"
          variant="solid"
          label="Create claim"
          :disabled="!canCreate"
          :loading="creating"
          @click="createClaim"
        />
      </div>
    </template>
  </Dialog>

  <BiometricCaptureDialog
    v-model:show="showCapture"
    method="FINGERPRINT"
    @captured="onCaptured"
  />
</template>

<script setup>
import { callMethod, useMethod } from "@/data/api";
import { computed, reactive, ref, watch } from "vue";
import {
  Badge,
  Button,
  Dialog,
  FormControl,
  LoadingIndicator,
} from "frappe-ui";
import Link from "@/components/controls/Link.vue";
import SignaturePad from "@/components/controls/SignaturePad.vue";
import BiometricCaptureDialog from "@/components/appointments/create/BiometricCaptureDialog.vue";
import { serverErrorText, useToast } from "@/composables/useToast";
import { provideDialogError } from "@/composables/dialogError";
import DialogErrorPanel from "@/components/appointments/DialogErrorPanel.vue";
import {
  CLAIM_APPOINTMENTS_METHOD,
  CLAIM_PREVIEW_METHOD,
  CREATE_CLAIM_METHOD,
  formatAmount,
  orderType,
} from "./receptionApi";

const props = defineProps({
  open: { type: Boolean, default: false },
  // Insurers whose claims the user may create, from the reception summary
  insurers: { type: Array, default: () => [] },
});
const emit = defineEmits(["update:open"]);

const ITEM_GRID =
  "grid grid-cols-[6rem_minmax(0,1fr)_3rem_7rem_7rem] items-center gap-3 px-3";
// Same icons and colours as the sign folio choice on the NHIF claim form
const SIGN_OPTIONS = [
  {
    value: "signature",
    label: "Signature",
    icon: "lucide-pen text-ink-blue-5",
  },
  {
    value: "fingerprint",
    label: "Fingerprint",
    icon: "lucide-hand text-ink-green-6",
  },
];
const RELATION_OPTIONS = [
  "PATIENT",
  "PARENT",
  "CHILD",
  "SPOUSE",
  "SISTER",
  "BROTHER",
  "RELATIVE",
  "FRIEND",
  "OTHER",
].map((value) => ({
  value,
  label: value.charAt(0) + value.slice(1).toLowerCase(),
}));

const dialogError = provideDialogError();
const { showErrorReply } = useToast(dialogError);
// Results come after the dialog closes, so they go to a toast, not the dialog panel
const { showSuccess, showError } = useToast(null);

// Release lets the patient take the card; Hold keeps it for the claims of other appointments
const CARD_NOTICES = {
  release: {
    classes: "border-outline-green-2 bg-surface-green-1 text-ink-green-7",
    icon: "lucide-circle-check",
  },
  hold: {
    classes: "border-outline-red-2 bg-surface-red-1 text-ink-red-7",
    icon: "lucide-hand",
  },
  other: {
    classes: "border-outline-gray-2 bg-surface-gray-1 text-ink-gray-7",
    icon: "lucide-info",
  },
};
const cardNotice = (text) =>
  CARD_NOTICES[
    /release patient card/i.test(text)
      ? "release"
      : /hold/i.test(text)
      ? "hold"
      : "other"
  ];
const insurer = ref("NHIF");
const appointment = ref("");
const signMethod = ref("signature");
const signature = ref("");
const signer = reactive({ name: "", relation: "PATIENT" });
const creating = ref(false);
const showCapture = ref(false);
// Items stay folded to keep the dialog short; open them when the patient wants to check
const showItems = ref(false);

const isNhif = computed(() => insurer.value === "NHIF");
const insurerOptions = computed(() =>
  props.insurers.map((value) => ({ label: value, value }))
);

const preview = useMethod(CLAIM_PREVIEW_METHOD, {
  params: () => ({
    insurer: insurer.value,
    appointment: appointment.value,
  }),
  onSuccess: (data) => (signer.name = data.appointment.patient_name || ""),
  onError: (error) =>
    showErrorReply({ title: "Error", message: serverErrorText(error) }),
});
// The preview of another appointment, or of a failed load, is never shown.
const claim = computed(() =>
  appointment.value && !preview.error ? preview.data : null
);

const appointmentDetails = (row) =>
  [
    row.patient_sex,
    row.appointment_date,
    row.coverage_plan_card_number && `Card ${row.coverage_plan_card_number}`,
    row.authorization_number && `Auth ${row.authorization_number}`,
  ].filter(Boolean);

const details = computed(() => {
  const row = claim.value?.appointment || {};
  return [
    { label: "Patient", value: row.patient_name },
    { label: "Patient ID", value: row.patient },
    { label: "Gender", value: row.patient_sex },
    { label: "Appointment date", value: row.appointment_date },
    { label: "Card no", value: row.coverage_plan_card_number },
    { label: "Authorization no", value: row.authorization_number },
  ];
});

const canCreate = computed(() => {
  if (!claim.value?.items.length || creating.value) return false;
  return Boolean(signature.value) && (!isNhif.value || signer.name.trim());
});

const reset = () => {
  signature.value = "";
  dialogError.value = null;
  signMethod.value = "signature";
  signer.relation = "PATIENT";
  showItems.value = false;
};

const setInsurer = (value) => {
  insurer.value = value;
  appointment.value = "";
};

watch(
  () => props.open,
  (open) =>
    open &&
    setInsurer(props.insurers.includes("NHIF") ? "NHIF" : props.insurers[0])
);

watch(appointment, (value) => {
  reset();
  if (value) preview.reload();
});

const submit = async (params) => {
  creating.value = true;
  dialogError.value = null;
  try {
    const result = await callMethod(CREATE_CLAIM_METHOD, {
      insurer: insurer.value,
      appointment: appointment.value,
      ...params,
    });
    if (result.signed) {
      showSuccess(`Claim ${result.claim} created`);
    } else {
      showError(
        `Claim ${result.claim} was created, but NHIF did not sign the folio. Sign it from the claim form.`
      );
    }
    appointment.value = "";
    emit("update:open", false);
  } catch (error) {
    showErrorReply({ title: "Error", message: serverErrorText(error) });
  } finally {
    creating.value = false;
  }
};

const setSignMethod = (value) => {
  signMethod.value = value;
  if (value === "fingerprint") showCapture.value = true;
};

// The claim is created first; the server then signs its folio with NHIF
const createClaim = () =>
  submit({
    signature_method: "signature",
    signature: signature.value,
    signed_by: signer.relation,
    signed_by_name: signer.name,
  });

const onCaptured = (capture) => {
  // No recapture: the reception cannot judge a scan, so the first one is sent to NHIF
  if (!capture) return;
  submit({
    signature_method: "fingerprint",
    fingerprint: capture.Data,
    fpcode: capture.fpCode,
  });
};
</script>
