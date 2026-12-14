<template>
  <Dialog
    :open="open"
    title="My invoices"
    icon="lucide-receipt"
    size="3xl"
    @update:open="emit('update:open', $event)"
  >
    <div class="flex flex-col gap-4">
      <div class="grid grid-cols-2 gap-3">
        <FormControl
          v-model="filters.period"
          type="select"
          label="Period"
          :options="Object.keys(PERIODS)"
        />
        <FormControl
          v-model="filters.status"
          type="select"
          label="Status"
          :options="STATUS_OPTIONS"
        />
      </div>

      <ErrorMessage
        v-if="invoices.error"
        :message="serverErrorText(invoices.error)"
      />
      <div
        v-else-if="invoices.loading && !invoices.data"
        class="py-8 text-center text-sm text-ink-gray-5"
      >
        Loading invoices…
      </div>
      <div
        v-else-if="!invoices.data?.length"
        class="flex flex-col items-center gap-2 py-8 text-ink-gray-5"
      >
        <span class="lucide-receipt size-6" aria-hidden="true" />
        <span class="text-sm">No invoices for these filters</span>
      </div>
      <div v-else class="max-h-[50vh] overflow-y-auto">
        <div
          class="grid grid-cols-[1.4fr_2fr_1fr_1fr_6rem] gap-3 border-b border-outline-gray-1 px-2 pb-2 text-sm text-ink-gray-5"
        >
          <span>Invoice</span>
          <span>Patient</span>
          <span>Date</span>
          <span class="text-right">Total</span>
          <span class="text-right">Status</span>
        </div>
        <a
          v-for="invoice in invoices.data"
          :key="invoice.name"
          :href="`/app/sales-invoice/${encodeURIComponent(invoice.name)}`"
          target="_blank"
          class="grid grid-cols-[1.4fr_2fr_1fr_1fr_6rem] items-center gap-3 rounded-4 px-2 py-2 text-base text-ink-gray-8 hover:bg-surface-gray-1"
        >
          <span class="truncate">{{ invoice.name }}</span>
          <span class="truncate">
            {{ invoice.patient_name || invoice.customer_name }}
          </span>
          <span class="tabular-nums">{{ invoice.posting_date }}</span>
          <span class="text-right tabular-nums">
            {{ formatAmount(invoice.grand_total, currency) }}
          </span>
          <span class="text-right">
            <Badge
              :label="invoice.docstatus ? 'Submitted' : 'Draft'"
              :theme="invoice.docstatus ? 'green' : 'gray'"
            />
          </span>
        </a>
      </div>
    </div>
  </Dialog>
</template>

<script setup>
import { reactive, watch } from "vue";
import dayjs from "dayjs";
import {
  Badge,
  Dialog,
  ErrorMessage,
  FormControl,
  createResource,
} from "frappe-ui";
import { serverErrorText } from "@/composables/useToast";
import { MY_INVOICES_METHOD, formatAmount } from "./receptionApi";

const props = defineProps({
  open: { type: Boolean, default: false },
  company: { type: String, default: "" },
  currency: { type: String, default: "" },
});
const emit = defineEmits(["update:open"]);

const STATUS_OPTIONS = [
  { label: "All", value: "" },
  { label: "Draft", value: "Draft" },
  { label: "Submitted", value: "Submitted" },
];
const range = (unit, offset = 0) => {
  const day = dayjs().add(offset, unit);
  return [day.startOf(unit), day.endOf(unit)];
};
const PERIODS = {
  Today: () => range("day"),
  Yesterday: () => range("day", -1),
  "This week": () => range("week"),
  "Last week": () => range("week", -1),
  "This month": () => range("month"),
  "Last month": () => range("month", -1),
};
const filters = reactive({ period: "Today", status: "" });

const invoices = createResource({
  url: MY_INVOICES_METHOD,
  method: "GET",
  makeParams: () => {
    const [from, to] = PERIODS[filters.period]();
    return {
      company: props.company,
      from_date: from.format("YYYY-MM-DD"),
      to_date: to.format("YYYY-MM-DD"),
      ...(filters.status && { status: filters.status }),
    };
  },
});

watch(
  () => [props.open, { ...filters }],
  () => props.open && props.company && invoices.reload(),
  { deep: true }
);
</script>
