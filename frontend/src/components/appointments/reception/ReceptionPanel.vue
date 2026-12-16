<template>
  <div
    class="relative flex-shrink-0 border-t border-outline-gray-2 bg-surface-white"
    @mouseenter="isOpen = true"
    @mouseleave="isOpen = false"
    @focusin="isOpen = true"
    @focusout="onFocusOut"
  >
    <!-- Anchored to the panel bottom, so it stays put when the panel grows on hover. -->
    <div class="absolute bottom-1.5 left-4 z-10">
      <UserMenu />
    </div>
    <div class="flex h-11 items-center justify-center gap-2 px-6">
      <span class="mr-1 text-sm-semibold text-ink-gray-7">{{ dayLabel }}</span>
      <Button
        v-for="count in counts"
        :key="count.key"
        size="sm"
        :variant="count.active ? 'subtle' : 'ghost'"
        @click="count.onClick()"
      >
        <template #prefix>
          <span
            :class="[count.icon, count.color, 'size-4']"
            aria-hidden="true"
          />
        </template>
        <span class="text-ink-gray-6">{{ count.label }}</span>
        <span class="ml-1.5 text-sm-semibold tabular-nums text-ink-gray-9">
          {{ count.value }}
        </span>
      </Button>
    </div>

    <div
      v-if="isExpanded"
      class="flex items-center justify-center divide-x divide-outline-gray-4 pb-2.5"
    >
      <div class="px-2">
        <Button
          icon-left="lucide-receipt"
          label="My invoices"
          @click="openDialog('invoices')"
        />
      </div>
      <div v-if="summary.data?.can_make_payments" class="px-2">
        <Button
          icon-left="lucide-banknote"
          label="Make payments"
          @click="openDialog('payments')"
        />
      </div>
      <div v-if="summary.data?.can_make_deposit" class="px-2">
        <Button
          icon-left="lucide-wallet"
          label="Make deposit"
          @click="openDialog('deposit')"
        />
      </div>
      <div v-if="summary.data?.can_view_sales_orders" class="px-2">
        <Button
          icon-left="lucide-clipboard-list"
          label="Sales orders"
          @click="openDialog('orders')"
        />
      </div>
      <div v-if="summary.data?.claim_insurers?.length" class="px-2">
        <Button
          icon-left="lucide-file-check"
          label="Create claim"
          @click="openDialog('claim')"
        />
      </div>
    </div>

    <DepositDialog
      v-model:open="showDeposit"
      :company="company"
      @collected="summary.reload()"
    />
    <MakePaymentsDialog
      v-model:open="showPayments"
      :company="company"
      :currency="summary.data?.currency"
      @paid="summary.reload()"
    />
    <CreateClaimDialog
      v-model:open="showClaim"
      :insurers="summary.data?.claim_insurers || []"
    />
    <SalesOrdersDialog
      v-model:open="showOrders"
      :company="company"
      :currency="summary.data?.currency"
      @paid="summary.reload()"
    />
    <MyInvoicesDialog
      v-model:open="showInvoices"
      :company="company"
      :currency="summary.data?.currency"
      @paid="summary.reload()"
    />
  </div>
</template>

<script setup>
import { useMethod } from "@/data/api";
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import { Button } from "frappe-ui";
import { useIntervalFn } from "@vueuse/core";
import { useAppointmentStore } from "@/data/appointment";
import { useDateStore } from "@/data/date";
import { isWaitingToPay } from "@/data/appointmentFilters";
import CreateClaimDialog from "./CreateClaimDialog.vue";
import DepositDialog from "./DepositDialog.vue";
import MakePaymentsDialog from "./MakePaymentsDialog.vue";
import MyInvoicesDialog from "./MyInvoicesDialog.vue";
import SalesOrdersDialog from "./SalesOrdersDialog.vue";
import UserMenu from "./UserMenu.vue";
import { RECEPTION_SUMMARY_METHOD, formatAmount } from "./receptionApi";

const props = defineProps({
  company: { type: String, default: "" },
});

// Cash changes outside this page, so it refreshes on a timer too.
const SUMMARY_REFRESH_MS = 60_000;

const appointmentStore = useAppointmentStore();
const dateStore = useDateStore();
// The counts follow the grid's day; cash is always today's.
const dayLabel = computed(() =>
  dateStore.selectedDate === dayjs().format("YYYY-MM-DD")
    ? "Today"
    : dayjs(dateStore.selectedDate).format("D MMM")
);
const isOpen = ref(false);
const showDeposit = ref(false);
const showInvoices = ref(false);
const showPayments = ref(false);
const showClaim = ref(false);
const showOrders = ref(false);
// A dialog moves the mouse off the panel; keep the buttons until it closes.
const isExpanded = computed(
  () =>
    isOpen.value ||
    showDeposit.value ||
    showInvoices.value ||
    showPayments.value ||
    showClaim.value ||
    showOrders.value
);

const onFocusOut = (event) => {
  if (!event.currentTarget.contains(event.relatedTarget)) isOpen.value = false;
};

const summary = useMethod(RECEPTION_SUMMARY_METHOD, {
  method: "GET",
  params: () => ({ company: props.company }),
});

const loadSummary = () => props.company && summary.reload();
watch(() => props.company, loadSummary, { immediate: true });
watch(() => appointmentStore.appointments, loadSummary);
useIntervalFn(loadSummary, SUMMARY_REFRESH_MS);

const openDialog = (name) => {
  showDeposit.value = name === "deposit";
  showInvoices.value = name === "invoices";
  showPayments.value = name === "payments";
  showClaim.value = name === "claim";
  showOrders.value = name === "orders";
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
  return [
    {
      key: "waiting",
      label: "Waiting for doctor",
      icon: "lucide-clock",
      color: "text-ink-amber-6",
      value: appointments.filter(({ status }) => status === "open").length,
      active: filters.status === "open",
      onClick: () => toggleFilter("status", "open"),
    },
    {
      key: "unpaid",
      label: "Waiting to pay",
      icon: "lucide-banknote",
      color: "text-ink-red-6",
      value: appointments.filter(isWaitingToPay).length,
      active: filters.waiting_to_pay,
      onClick: () => (filters.waiting_to_pay = !filters.waiting_to_pay),
    },
    {
      key: "seen",
      label: "Seen",
      icon: "lucide-circle-check",
      color: "text-ink-green-6",
      value: appointments.filter(({ status }) => status === "closed").length,
      active: filters.status === "closed",
      onClick: () => toggleFilter("status", "closed"),
    },
    {
      key: "cash",
      label: "Cash collected today",
      icon: "lucide-wallet",
      color: "text-ink-blue-6",
      value: formatAmount(
        summary.data?.cash_collected,
        summary.data?.currency
      ),
      onClick: () => openDialog("invoices"),
    },
  ];
});
</script>
