<template>
  <form
    class="flex flex-col gap-4 rounded-6 border border-outline-gray-2 p-4"
    @submit.prevent="submit"
  >
    <h3 class="text-base-semibold text-ink-gray-8">Request discount</h3>
    <div class="grid grid-cols-3 gap-4">
      <FormControl
        v-model="form.apply_discount_on"
        type="select"
        label="Apply discount on"
        :options="APPLY_ON"
        required
      />
      <FormControl
        v-model="form.criteria"
        type="select"
        label="Discount by"
        :options="CRITERIA"
        required
      />
      <FormControl
        v-model="form.value"
        type="number"
        :label="
          form.criteria === 'Percentage' ? 'Discount (%)' : 'Discount amount'
        "
        required
      />
    </div>
    <div
      v-if="form.apply_discount_on === 'Single Items'"
      class="max-h-[30vh] divide-y divide-outline-gray-1 overflow-y-auto rounded-6 border border-outline-gray-2"
    >
      <label
        v-for="item in target.items"
        :key="item.reference_dn"
        class="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-surface-gray-1"
      >
        <Checkbox
          :model-value="form.items.has(item.reference_dn)"
          @update:model-value="toggle(item.reference_dn)"
        />
        <Badge :label="orderType(item.reference_dt)" size="sm" />
        <span class="min-w-0 flex-1 truncate text-base text-ink-gray-8">
          {{ item.item_name }}
        </span>
        <span class="tabular-nums text-base text-ink-gray-8">
          {{ formatAmount(item.amount, currency) }}
        </span>
      </label>
    </div>
    <FormControl
      v-model="form.reason"
      type="textarea"
      label="Reason"
      placeholder="Why the patient asks for a discount"
      required
    />
    <ErrorMessage
      :message="request.error ? serverErrorText(request.error) : ''"
    />
    <div class="flex justify-end gap-2">
      <Button label="Cancel" @click="emit('cancel')" />
      <Button
        type="submit"
        variant="solid"
        label="Send request"
        :disabled="!canSubmit"
        :loading="request.loading"
      />
    </div>
  </form>
</template>

<script setup>
import { computed, reactive } from "vue";
import {
  Badge,
  Button,
  Checkbox,
  ErrorMessage,
  FormControl,
  createResource,
} from "frappe-ui";
import { serverErrorText, useToast } from "@/composables/useToast";
import {
  REQUEST_DISCOUNT_METHOD,
  formatAmount,
  orderType,
} from "./receptionApi";

// target: a draft { name, items } or chosen orders { patient, company, references, items }.
const props = defineProps({
  target: { type: Object, required: true },
  currency: { type: String, default: "" },
});
const emit = defineEmits(["cancel", "requested"]);
const { showSuccess } = useToast();

const APPLY_ON = ["Grand Total", "Net Total", "Single Items"];
const CRITERIA = ["Percentage", "Amount"];

const form = reactive({
  apply_discount_on: "Grand Total",
  criteria: "Percentage",
  value: "",
  reason: "",
  items: new Set(),
});

const toggle = (reference) => {
  const items = new Set(form.items);
  items.has(reference) ? items.delete(reference) : items.add(reference);
  form.items = items;
};

const canSubmit = computed(
  () =>
    Number(form.value) > 0 &&
    form.reason.trim() &&
    (form.apply_discount_on !== "Single Items" || form.items.size > 0)
);

const request = createResource({
  url: REQUEST_DISCOUNT_METHOD,
  method: "POST",
  onSuccess: (result) => {
    showSuccess(
      `Discount request ${result.request} sent for invoice ${result.invoice}`
    );
    emit("requested", result);
  },
});

const submit = () => {
  if (!canSubmit.value) return;
  const isPercentage = form.criteria === "Percentage";
  const { name, patient, company, references } = props.target;
  request.submit({
    ...(name ? { invoice: name } : { patient, company, references }),
    apply_discount_on: form.apply_discount_on,
    discount_reason: form.reason,
    discount_percent: isPercentage ? Number(form.value) : 0,
    discount_amount: isPercentage ? 0 : Number(form.value),
    ...(form.apply_discount_on === "Single Items" && {
      discount_references: [...form.items],
    }),
  });
};
</script>
