<template>
  <div
    class="appointment-card cursor-pointer transition-colors duration-200 w-full h-full overflow-hidden rounded-5 border border-dotted shadow-sm group"
    :class="statusStyle.card"
  >
    <div class="p-1 h-full flex flex-col">
      <!-- Patient Name -->
      <div class="flex-shrink-0 mb-1">
        <h4
          class="text-xs-bold leading-tight truncate"
          :class="statusStyle.text"
          :title="appointment.patient_name"
        >
          {{ appointment.patient_name || "Unknown Patient" }}
        </h4>
      </div>

      <!-- Compact Info Section -->
      <div class="flex flex-col space-y-0.5">
        <!-- Coverage Plan -->
        <div class="flex items-start flex-shrink-0" :class="statusStyle.text">
          <span
            class="lucide-shield h-2 w-2 mr-1 flex-shrink-0 mt-0.5"
            aria-hidden="true"
          />
          <span
            class="text-2xs-semibold leading-tight truncate"
            style="font-size: 10px"
            :title="coverageLabel"
            >{{ coverageLabel }}</span
          >
        </div>

        <!-- Billing Item -->
        <div
          v-if="appointment.billing_item"
          class="flex items-start flex-shrink-0"
          :class="statusStyle.text"
        >
          <span
            class="lucide-file-text h-2 w-2 mr-1 flex-shrink-0 mt-0.5"
            aria-hidden="true"
          />
          <span
            class="text-2xs-semibold leading-tight truncate"
            style="font-size: 10px"
            :title="appointment.billing_item"
            >{{ appointment.billing_item }}</span
          >
        </div>

        <!-- Paid Amount / Item Rate -->
        <div
          class="flex items-start gap-1 flex-shrink-0"
          :class="[statusStyle.text, { 'pr-6': hasMore }]"
        >
          <span
            class="lucide-dollar-sign h-2 w-2 flex-shrink-0 mt-0.5"
            aria-hidden="true"
          />
          <span
            class="text-2xs-semibold leading-tight whitespace-nowrap"
            style="font-size: 10px"
            >{{
              formatAmount(
                appointment.paid_amount || appointment.item_rate || 0
              )
            }}</span
          >
          <span
            v-if="paymentMarker"
            class="ml-auto flex min-w-0 items-center rounded-4 px-0.5 font-bold leading-tight"
            :class="paymentMarker.badge"
            :title="paymentMarker.label"
          >
            <span
              class="h-2 w-2 mr-0.5 flex-shrink-0"
              :class="paymentMarker.icon"
              v-if="paymentMarker.icon"
              aria-hidden="true"
            />
            <span class="truncate">{{ paymentMarker.label }}</span>
          </span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from "vue";
import { getPaymentMarker, getStatusStyle } from "./appointmentStatus";

const props = defineProps({
  appointment: {
    type: Object,
    required: true,
  },
  // The slot's "+N" chip covers the bottom-right corner of the card.
  hasMore: { type: Boolean, default: false },
});

const statusStyle = computed(() => getStatusStyle(props.appointment.status));
const paymentMarker = computed(() => getPaymentMarker(props.appointment));
// insurance_company is already "Cash" for cash appointments.
const coverageLabel = computed(
  () =>
    props.appointment.coverage_plan_name || props.appointment.insurance_company
);

const formatAmount = (amount) => {
  if (!amount || amount === 0) return "TZS 0";
  return `TZS ${Number(amount).toLocaleString()}`;
};
</script>

<style scoped>
.appointment-card {
  min-height: 100%;
}

@media (prefers-contrast: high) {
  .appointment-card {
    border: 2px solid;
  }
}
</style>
