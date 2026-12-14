<template>
  <Dialog
    :open="open"
    title="Make deposit"
    icon="lucide-wallet"
    size="lg"
    @update:open="emit('update:open', $event)"
  >
    <form class="flex flex-col gap-4" @submit.prevent="submit">
      <Link
        label="Patient"
        :value="form.patient"
        doctype="Patient"
        :search-method="SEARCH_PATIENTS_METHOD"
        :page-length="20"
        placeholder="Search by name, ID, mobile or card no"
        @change="(value) => (form.patient = value || '')"
      >
        <template #item-label="{ option }">
          <div class="flex min-w-0 flex-col">
            <span class="truncate text-ink-gray-8">
              {{ option.patient_name || option.value }}
            </span>
            <span class="truncate text-sm text-ink-gray-5">
              {{ [option.value, option.mobile].filter(Boolean).join(" · ") }}
            </span>
          </div>
        </template>
      </Link>
      <div class="grid grid-cols-2 gap-4">
        <FormControl
          v-model="form.amount"
          type="number"
          label="Amount"
          required
        />
        <FormControl
          v-model="form.mode_of_payment"
          type="select"
          label="Mode of payment"
          required
          :options="modesOfPayment.data?.map((mode) => mode.mode_of_payment)"
        />
      </div>
      <div v-if="needsReference" class="grid grid-cols-2 gap-4">
        <FormControl
          v-model="form.reference_number"
          label="Reference no"
          required
        />
        <FormControl
          v-model="form.reference_date"
          type="date"
          label="Reference date"
          required
        />
      </div>
      <ErrorMessage
        :message="
          error ||
          (modesOfPayment.error && serverErrorText(modesOfPayment.error))
        "
      />
    </form>

    <template #actions>
      <div class="flex justify-end gap-2">
        <Button label="Cancel" @click="emit('update:open', false)" />
        <Button
          variant="solid"
          label="Make deposit"
          :loading="deposit.loading"
          :disabled="!canSubmit"
          @click="submit"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import {
  Button,
  Dialog,
  ErrorMessage,
  FormControl,
  createResource,
} from "frappe-ui";
import Link from "@/components/controls/Link.vue";
import { SEARCH_PATIENTS_METHOD } from "@/data/insurance";
import { serverErrorText, useToast } from "@/composables/useToast";
import { COLLECT_DEPOSIT_METHOD, formatAmount } from "./receptionApi";

const props = defineProps({
  open: { type: Boolean, default: false },
  company: { type: String, default: "" },
});
const emit = defineEmits(["update:open", "collected"]);
const { showSuccess } = useToast();

const EMPTY_FORM = {
  patient: "",
  amount: "",
  mode_of_payment: "",
  reference_number: "",
  reference_date: "",
};
const form = reactive({ ...EMPTY_FORM });
const error = ref("");

const modesOfPayment = createResource({
  url: "hms_tz.api.appointment.get_mode_of_payment",
  method: "GET",
});

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    Object.assign(form, EMPTY_FORM);
    error.value = "";
    if (!modesOfPayment.data) modesOfPayment.reload();
  }
);

const needsReference = computed(() => {
  const mode = modesOfPayment.data?.find(
    ({ mode_of_payment }) => mode_of_payment === form.mode_of_payment
  );
  return Boolean(mode) && mode.type !== "Cash";
});

const canSubmit = computed(
  () =>
    form.patient &&
    Number(form.amount) > 0 &&
    form.mode_of_payment &&
    (!needsReference.value || (form.reference_number && form.reference_date))
);

const deposit = createResource({
  url: COLLECT_DEPOSIT_METHOD,
  method: "POST",
  onSuccess: (payment) => {
    showSuccess(
      `Deposit ${payment.name} of ${formatAmount(payment.amount)} collected`
    );
    emit("collected", payment);
    emit("update:open", false);
  },
  onError: (reply) => (error.value = serverErrorText(reply)),
});

const submit = () => {
  if (!canSubmit.value || deposit.loading) return;
  error.value = "";
  deposit.submit({
    ...form,
    company: props.company,
    reference_number: needsReference.value ? form.reference_number : null,
    reference_date: needsReference.value ? form.reference_date : null,
  });
};
</script>
