<template>
  <Popover side="bottom" align="end">
    <template #trigger>
      <Button
        icon-left="lucide-filter"
        :label="activeCount ? `Filters ${activeCount}` : 'Filters'"
        :variant="activeCount ? 'subtle' : 'outline'"
      />
    </template>
    <template #default="{ close }">
      <div
        class="flex w-[56rem] max-w-[calc(100vw-2rem)] flex-col gap-4 p-4"
        @keydown.esc="close()"
      >
        <div class="grid gap-4 md:grid-cols-[1fr_1fr_1.3fr]">
          <section :class="CARD_CLASS">
            <h3 class="text-sm-semibold text-ink-gray-8">
              Patient &amp; Payment
            </h3>
            <FormControl
              type="text"
              v-model="appointmentStore.filters.patient_name"
              label="Patient Name"
              placeholder="Patient name contains"
            />
            <FormControl
              type="select"
              v-model="appointmentStore.filters.payment"
              label="Payment Method"
              :options="PAYMENT_FILTER_OPTIONS"
            />
            <FormControl
              type="text"
              v-model="appointmentStore.filters.coverage_plan_name"
              label="Coverage Plan"
              placeholder="Coverage plan contains"
            />
            <FormControl
              type="checkbox"
              v-model="appointmentStore.filters.follow_up"
              label="Follow Up only"
            />
          </section>
          <section :class="CARD_CLASS">
            <h3 class="text-sm-semibold text-ink-gray-8">Visit</h3>
            <FormControl
              type="select"
              v-model="appointmentStore.filters.status"
              label="Status"
              :options="STATUS_OPTIONS"
            />
            <FormControl
              type="text"
              v-model="appointmentStore.filters.appointment_type"
              label="Visit Type"
              placeholder="Visit type contains"
            />
            <FormControl
              type="text"
              v-model="appointmentStore.filters.billing_item"
              label="Billing Item"
              placeholder="Billing item contains"
            />
            <FormControl
              type="checkbox"
              v-model="appointmentStore.filters.apply_fasttrack_charge"
              label="Fast Track only"
            />
          </section>
          <section :class="CARD_CLASS">
            <h3 class="text-sm-semibold text-ink-gray-8">
              {{ byDepartment ? "Department" : "Practitioner" }}
            </h3>
            <FormControl
              v-if="!byDepartment"
              type="text"
              v-model="practitionerStore.filters.practitioner"
              label="Practitioner Name"
              placeholder="Practitioner contains"
            />
            <FormControl
              type="select"
              v-model="practitionerStore.filters.level"
              label="Practitioner Level"
              :options="levelOptions"
            />
            <FormControl
              type="text"
              v-model="practitionerStore.filters.department"
              label="Department"
              placeholder="Department contains"
            />
            <div
              v-if="!byDepartment"
              role="radiogroup"
              aria-label="Practitioner Status"
              class="flex items-center gap-x-2.5 whitespace-nowrap"
            >
              <span class="text-xs text-ink-gray-5">Practitioner Status</span>
              <label
                v-for="status in PRACTITIONER_STATUS_OPTIONS"
                :key="status"
                class="inline-flex select-none items-center gap-1 text-sm-medium text-ink-gray-8"
              >
                <input
                  v-model="practitionerStore.filters.practitioner_status"
                  type="radio"
                  name="practitioner-status"
                  :value="status"
                  class="h-3.5 w-3.5 border-outline-gray-4 text-ink-gray-9 focus:ring-0 focus:ring-offset-0 focus-visible:ring-2 focus-visible:ring-outline-gray-3"
                />
                {{ status }}
              </label>
            </div>
          </section>
        </div>
        <Button
          class="self-end"
          label="Clear Filters"
          :disabled="!activeCount"
          @click="clearFilters"
        />
      </div>
    </template>
  </Popover>
</template>

<script setup>
import { computed, watch } from "vue";
import { useAppointmentStore } from "@/data/appointment";
import { usePractitionerStore } from "@/data/practitioner";
import {
  PRACTITIONER_STATUS_OPTIONS,
  countActiveFilters,
  getPractitionerLevels,
} from "@/data/appointmentFilters";
import { PAYMENT_OPTIONS } from "@/data/insurance";
import { APPOINTMENT_STATUSES } from "./appointmentStatus";

/** Desk list style filters for the Appointments grid; the values live in the appointment and practitioner stores. */
const ANY = { label: "All", value: "" };
const STATUS_OPTIONS = [
  ANY,
  ...APPOINTMENT_STATUSES.map(({ label, status }) => ({
    label,
    value: status,
  })),
];
const PAYMENT_FILTER_OPTIONS = [ANY, ...PAYMENT_OPTIONS];
const CARD_CLASS =
  "flex flex-col gap-3 rounded-6 border border-outline-gray-2 p-3";

const appointmentStore = useAppointmentStore();
const practitionerStore = usePractitionerStore();
// Booking by department lists departments, so practitioner name and status do not apply.
const byDepartment = computed(() => practitionerStore.byDepartment);
watch(byDepartment, (isOn) => {
  if (!isOn) return;
  practitionerStore.filters.practitioner = "";
  practitionerStore.filters.practitioner_status = "Active";
});
const levelOptions = computed(() => [
  ANY,
  ...getPractitionerLevels(practitionerStore.practitioners).map((level) => ({
    label: level,
    value: level,
  })),
]);
const activeCount = computed(
  () =>
    countActiveFilters(appointmentStore.filters) +
    countActiveFilters(practitionerStore.filters)
);

const clearFilters = () => {
  appointmentStore.clearFilters();
  practitionerStore.clearFilters();
};
</script>
