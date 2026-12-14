<template>
  <Dialog
    :open="open"
    title="Create claim"
    icon="lucide-file-check"
    size="3xl"
    @update:open="emit('update:open', $event)"
  >
    <div class="flex flex-col gap-6">
      <TabButtons
        class="w-fit"
        :options="insurerOptions"
        :model-value="insurer"
        @update:model-value="setInsurer"
      />
      <Link
        :key="insurer"
        label="Appointment"
        :value="appointment"
        doctype="Patient Appointment"
        :filters="APPOINTMENT_FILTERS[insurer]"
        placeholder="Search by appointment or patient"
        @change="(value) => (appointment = value || '')"
      />

      <template v-if="appointment">
        <ErrorMessage :message="errorText" />
        <div
          v-if="preview.loading"
          class="flex items-center gap-2 text-sm text-ink-gray-6"
        >
          <LoadingIndicator class="size-4" />
          Building the claim...
        </div>

        <section v-else-if="claim" class="flex flex-col gap-2">
          <h3 class="text-base-semibold text-ink-gray-8">
            {{ claim.patient_name }}
            <span class="text-ink-gray-5">· {{ claim.patient }}</span>
          </h3>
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
                } items`"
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
          <h3 class="text-base-semibold text-ink-gray-8">Patient signature</h3>
          <TabButtons
            v-if="isNhif"
            class="w-fit"
            :options="SIGN_OPTIONS"
            :model-value="signMethod"
            @update:model-value="setSignMethod"
          />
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
            <span
              v-if="fingerprint"
              class="flex items-center gap-1 text-sm text-ink-green-6"
            >
              <span class="lucide-circle-check size-4" aria-hidden="true" />
              Fingerprint captured
            </span>
            <span v-else class="text-sm text-ink-gray-6">
              No fingerprint captured yet
            </span>
            <Button
              size="sm"
              icon-left="lucide-fingerprint"
              :label="fingerprint ? 'Recapture' : 'Capture fingerprint'"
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
import { computed, reactive, ref, watch } from "vue";
import {
  Badge,
  Button,
  Dialog,
  ErrorMessage,
  FormControl,
  LoadingIndicator,
  TabButtons,
  call,
  createResource,
} from "frappe-ui";
import Link from "@/components/controls/Link.vue";
import SignaturePad from "@/components/controls/SignaturePad.vue";
import BiometricCaptureDialog from "@/components/appointments/create/BiometricCaptureDialog.vue";
import { serverErrorText, useToast } from "@/composables/useToast";
import {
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
// Same as the patient_appointment queries of the NHIF and Jubilee claim forms
const APPOINTMENT_FILTERS = {
  NHIF: {
    nhif_patient_claim: ["in", ["", "None"]],
    insurance_company: ["like", "NHIF%"],
    insurance_subscription: ["not in", ["", "None"]],
  },
  Jubilee: {
    jubilee_patient_claim: ["in", ["", "None"]],
    insurance_company: ["like", "%Jubilee%"],
    insurance_subscription: ["not in", ["", "None"]],
  },
};
const SIGN_OPTIONS = [
  { label: "Draw signature", value: "signature" },
  { label: "Fingerprint", value: "fingerprint" },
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

const { showSuccess, showError } = useToast();
const insurer = ref("NHIF");
const appointment = ref("");
const signMethod = ref("signature");
const signature = ref("");
const signer = reactive({ name: "", relation: "PATIENT" });
const creating = ref(false);
const showCapture = ref(false);
const fingerprint = ref(null);
// Items stay folded to keep the dialog short; open them when the patient wants to check
const showItems = ref(false);

const isNhif = computed(() => insurer.value === "NHIF");
const insurerOptions = computed(() =>
  props.insurers.map((value) => ({ label: value, value }))
);

const preview = createResource({
  url: CLAIM_PREVIEW_METHOD,
  makeParams: () => ({
    insurer: insurer.value,
    appointment: appointment.value,
  }),
  onSuccess: (data) => (signer.name = data.patient_name || ""),
});
const claim = computed(() => preview.data);
const errorText = computed(() =>
  preview.error ? serverErrorText(preview.error) : ""
);

const canCreate = computed(() => {
  if (!claim.value?.items.length || creating.value) return false;
  if (signMethod.value === "fingerprint") return Boolean(fingerprint.value);
  return Boolean(signature.value) && (!isNhif.value || signer.name.trim());
});

const reset = () => {
  signature.value = "";
  fingerprint.value = null;
  signMethod.value = "signature";
  signer.relation = "PATIENT";
  showItems.value = false;
  preview.reset();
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
  try {
    const result = await call(CREATE_CLAIM_METHOD, {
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
    showError(serverErrorText(error));
  } finally {
    creating.value = false;
  }
};

const setSignMethod = (value) => {
  signMethod.value = value;
  if (value === "fingerprint" && !fingerprint.value) showCapture.value = true;
};

// The claim is created first; the server then signs its folio with NHIF
const createClaim = () =>
  submit(
    signMethod.value === "fingerprint"
      ? {
          signature_method: "fingerprint",
          fingerprint: fingerprint.value.Data,
          fpcode: fingerprint.value.fpCode,
        }
      : {
          signature_method: "signature",
          signature: signature.value,
          signed_by: signer.relation,
          signed_by_name: signer.name,
        }
  );

const onCaptured = (capture) => {
  if (capture) fingerprint.value = capture;
};
</script>
