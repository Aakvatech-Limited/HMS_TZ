<template>
  <div
    ref="panel"
    class="flex-shrink-0 border-t border-outline-gray-2 bg-surface-white"
  >
    <div class="flex h-11 items-center gap-2 px-6">
      <span class="mr-1 text-sm-semibold text-ink-gray-7">{{ dayLabel }}</span>
      <Button
        v-for="count in counts"
        :key="count.key"
        size="sm"
        :variant="count.active ? 'subtle' : 'ghost'"
        :disabled="!count.onClick"
        @click="count.onClick?.()"
      >
        <span class="text-ink-gray-6">{{ count.label }}</span>
        <span class="ml-1.5 text-sm-semibold tabular-nums text-ink-gray-9">
          {{ count.value }}
        </span>
      </Button>
      <div class="ml-auto">
        <Button
          size="sm"
          variant="ghost"
          :icon-right="isOpen ? 'lucide-chevron-down' : 'lucide-chevron-up'"
          label="Actions"
          @click="isOpen = !isOpen"
        />
      </div>
    </div>

    <div
      v-if="isOpen"
      class="flex items-center gap-2 border-t border-outline-gray-1 px-6 py-2.5"
    >
      <Button
        v-if="summary.data?.can_collect_deposit"
        icon-left="lucide-wallet"
        label="Collect deposit"
        @click="openDialog('deposit')"
      />
      <Button
        icon-left="lucide-receipt"
        label="My invoices"
        @click="openDialog('invoices')"
      />
    </div>

    <DepositDialog
      v-model:open="showDeposit"
      :company="company"
      @collected="summary.reload()"
    />
    <MyInvoicesDialog
      v-model:open="showInvoices"
      :company="company"
      :currency="summary.data?.currency"
    />
  </div>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import { Button, createResource } from "frappe-ui";
import { onClickOutside, useIntervalFn } from "@vueuse/core";
import { useAppointmentStore } from "@/data/appointment";
import { useDateStore } from "@/data/date";
import { isWaitingToPay } from "@/data/appointmentFilters";
import DepositDialog from "./DepositDialog.vue";
import MyInvoicesDialog from "./MyInvoicesDialog.vue";
import { RECEPTION_SUMMARY_METHOD, formatAmount } from "./receptionApi";

const props = defineProps({
  company: { type: String, default: "" },
});

// Cash and claims change outside this page, so they refresh on a timer too.
const SUMMARY_REFRESH_MS = 60_000;

const appointmentStore = useAppointmentStore();
const dateStore = useDateStore();
// The counts follow the grid's day; cash and claims are always today's.
const dayLabel = computed(() =>
  dateStore.selectedDate === dayjs().format("YYYY-MM-DD")
    ? "Today"
    : dayjs(dateStore.selectedDate).format("D MMM")
);
const panel = ref(null);
const isOpen = ref(false);
const showDeposit = ref(false);
const showInvoices = ref(false);

// The panel closes by itself when the user works on the grid again.
onClickOutside(panel, () => {
  if (!showDeposit.value && !showInvoices.value) isOpen.value = false;
});

const summary = createResource({
  url: RECEPTION_SUMMARY_METHOD,
  method: "GET",
  makeParams: () => ({ company: props.company }),
});

const loadSummary = () => props.company && summary.reload();
watch(() => props.company, loadSummary, { immediate: true });
watch(() => appointmentStore.appointments, loadSummary);
useIntervalFn(loadSummary, SUMMARY_REFRESH_MS);

const openDialog = (name) => {
  showDeposit.value = name === "deposit";
  showInvoices.value = name === "invoices";
};

const active = (appointments) =>
  appointments.filter(({ status }) => status !== "cancelled");

/** A count click filters the grid; a second click on the same count clears it. */
const toggleFilter = (key, value) => {
  const filters = appointmentStore.filters;
  filters[key] = filters[key] === value ? "" : value;
};

const counts = computed(() => {
  const appointments = active(appointmentStore.appointments);
  const filters = appointmentStore.filters;
  const items = [
    {
      key: "waiting",
      label: "Waiting for doctor",
      value: appointments.filter(({ status }) => status === "open").length,
      active: filters.status === "open",
      onClick: () => toggleFilter("status", "open"),
    },
    {
      key: "unpaid",
      label: "Waiting to pay",
      value: appointments.filter(isWaitingToPay).length,
      active: filters.waiting_to_pay,
      onClick: () => (filters.waiting_to_pay = !filters.waiting_to_pay),
    },
    {
      key: "seen",
      label: "Seen",
      value: appointments.filter(({ status }) => status === "closed").length,
      active: filters.status === "closed",
      onClick: () => toggleFilter("status", "closed"),
    },
    {
      key: "cash",
      label: "Cash collected today",
      value: formatAmount(
        summary.data?.cash_collected,
        summary.data?.currency
      ),
      onClick: () => openDialog("invoices"),
    },
  ];
  if (summary.data?.claims_to_review != null) {
    items.push({
      key: "claims",
      label: "Claims to review",
      value: summary.data.claims_to_review,
      onClick: () =>
        window.open("/app/nhif-patient-claim?docstatus=0", "_blank"),
    });
  }
  return items;
});
</script>
