<template>
  <Dialog
    :open="open"
    title="Make payments"
    icon="lucide-banknote"
    size="3xl"
    @update:open="emit('update:open', $event)"
  >
    <div class="flex flex-col gap-6">
      <div class="grid grid-cols-2 gap-4">
        <Link
          label="Patient"
          :value="patient"
          doctype="Patient"
          :search-method="SEARCH_PATIENTS_METHOD"
          :page-length="20"
          placeholder="Search by name, ID, mobile or card no"
          @change="(value) => (patient = value || '')"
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
        <FormControl
          label="Patient name"
          :model-value="(patient && patientName.data?.patient_name) || ''"
          disabled
        />
      </div>

      <template v-if="patient">
        <ErrorMessage :message="loadError" />

        <section v-if="drafts.data?.length" class="flex flex-col gap-2">
          <h3 class="text-base-semibold text-ink-gray-8">Draft invoices</h3>
          <div
            v-for="invoice in drafts.data"
            :key="invoice.name"
            class="rounded-6 border border-outline-gray-2 p-3"
          >
            <div class="flex items-center gap-3">
              <span class="text-base-medium text-ink-gray-8">
                {{ invoice.name }}
              </span>
            </div>
            <ul class="mt-2 flex flex-col gap-1">
              <li
                v-for="item in invoice.items"
                :key="item.name"
                class="flex items-center gap-2 text-sm text-ink-gray-7"
              >
                <Badge :label="orderType(item.reference_dt)" size="sm" />
                <span class="min-w-0 flex-1 truncate">{{
                  item.item_name
                }}</span>
                <span class="tabular-nums">
                  {{ formatAmount(item.amount, currency) }}
                </span>
              </li>
            </ul>
            <div
              class="mt-2 flex items-center justify-between border-t border-outline-gray-1 pt-2"
            >
              <span class="text-sm text-ink-gray-6">Total</span>
              <span class="text-base-semibold tabular-nums text-ink-gray-9">
                {{ formatAmount(invoice.amount_to_pay, currency) }}
              </span>
            </div>
            <div class="mt-3 flex items-center justify-end gap-3">
              <Badge
                v-if="invoice.discount"
                class="mr-auto"
                size="lg"
                :theme="DISCOUNT_STATUS[invoice.discount].theme"
                :label="DISCOUNT_STATUS[invoice.discount].label"
              >
                <template #prefix>
                  <span
                    :class="DISCOUNT_STATUS[invoice.discount].icon"
                    class="size-3.5"
                    aria-hidden="true"
                  />
                </template>
              </Badge>
              <Button
                variant="solid"
                label="Pay"
                icon-left="lucide-credit-card"
                :disabled="invoice.discount === 'Pending'"
                :tooltip="
                  invoice.discount === 'Pending'
                    ? 'Wait until the discount request is approved or rejected'
                    : ''
                "
                @click="payingInvoice = { ...invoice, ...params(), currency }"
              />
            </div>
          </div>
        </section>

        <section class="flex flex-col gap-2">
          <h3 class="text-base-semibold text-ink-gray-8">Unpaid orders</h3>
          <div
            v-if="services.loading && !services.data"
            class="py-6 text-center text-sm text-ink-gray-5"
          >
            Loading orders…
          </div>
          <div
            v-else-if="!services.data?.length"
            class="flex flex-col items-center gap-2 rounded-6 bg-surface-gray-2 py-6 text-ink-gray-7"
          >
            <span
              class="lucide-clipboard-check size-6 text-ink-gray-6"
              aria-hidden="true"
            />
            <span class="text-base-medium text-ink-gray-8"
              >No unpaid orders from the last 7 days</span
            >
          </div>
          <template v-else>
            <div
              class="max-h-[40vh] overflow-y-auto rounded-6 border border-outline-gray-2"
            >
              <div
                :class="ORDER_GRID"
                class="sticky top-0 z-10 border-b border-outline-gray-2 bg-surface-gray-2 py-2 text-sm-medium text-ink-gray-6"
              >
                <Checkbox
                  :model-value="allSelected"
                  aria-label="Select all"
                  @update:model-value="toggleAll"
                />
                <span>Type</span>
                <span>Item</span>
                <span class="text-right">Qty</span>
                <span class="text-right">Rate</span>
                <span class="text-right">Amount</span>
              </div>
              <label
                v-for="service in services.data"
                :key="service.reference_name"
                :class="ORDER_GRID"
                class="cursor-pointer border-b border-outline-gray-1 py-2 text-base text-ink-gray-8 last:border-b-0 hover:bg-surface-gray-1"
              >
                <Checkbox
                  :model-value="selected.has(service.reference_name)"
                  @update:model-value="toggle(service.reference_name)"
                />
                <Badge
                  :label="orderType(service.reference_type)"
                  class="w-full justify-center"
                />
                <span class="truncate">
                  {{ service.service }}
                </span>
                <span class="text-right tabular-nums">{{ service.qty }}</span>
                <span class="text-right tabular-nums">
                  {{ formatAmount(service.rate, currency) }}
                </span>
                <span class="text-right tabular-nums">
                  {{ formatAmount(service.amount, currency) }}
                </span>
              </label>
            </div>
            <div class="flex items-center justify-end gap-3">
              <span class="text-sm text-ink-gray-6">
                {{ selected.size }} selected ·
                {{ formatAmount(selectedTotal, currency) }}
              </span>
              <Button
                variant="solid"
                label="Create invoice"
                icon-left="lucide-file-plus"
                :disabled="!selected.size"
                @click="payingInvoice = selectedOrders()"
              />
            </div>
          </template>
        </section>
      </template>
    </div>

    <PaymentDialog
      :show-dialog="Boolean(payingInvoice)"
      :invoice="payingInvoice"
      @update:show-dialog="(show) => !show && (payingInvoice = null)"
      @payment-completed="done"
      @discount-requested="done"
    />
  </Dialog>
</template>

<script setup>
import { useMethod } from "@/data/api";
import { computed, ref, watch } from "vue";
import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  ErrorMessage,
  FormControl,
} from "frappe-ui";
import Link from "@/components/controls/Link.vue";
import PaymentDialog from "@/components/appointments/PaymentDialog.vue";
import { SEARCH_PATIENTS_METHOD } from "@/data/insurance";
import { serverErrorText } from "@/composables/useToast";
import {
  DRAFT_INVOICES_METHOD,
  UNPAID_SERVICES_METHOD,
  formatAmount,
  orderType,
} from "./receptionApi";

const props = defineProps({
  open: { type: Boolean, default: false },
  company: { type: String, default: "" },
  currency: { type: String, default: "" },
});
const emit = defineEmits(["update:open", "paid"]);

const ORDER_GRID =
  "grid grid-cols-[1rem_6rem_minmax(0,1fr)_3rem_7rem_7rem] items-center gap-3 px-3";

const DISCOUNT_STATUS = {
  Pending: {
    theme: "blue",
    icon: "lucide-hourglass",
    label: "Waiting for discount approval",
  },
  Approved: {
    theme: "green",
    icon: "lucide-badge-check",
    label: "Discount approved",
  },
  Rejected: {
    theme: "red",
    icon: "lucide-badge-x",
    label: "Discount rejected",
  },
};

const patient = ref("");
const selected = ref(new Set());
const payingInvoice = ref(null);

const params = () => ({ patient: patient.value, company: props.company });
const services = useMethod(UNPAID_SERVICES_METHOD, {
  method: "GET",
  params,
});
// Not useDoc: it refetches when the patient is cleared, and Patient with no name is the patient list.
const patientName = useMethod("frappe.client.get_value", {
  params: () => ({
    doctype: "Patient",
    filters: patient.value,
    fieldname: "patient_name",
  }),
});
const drafts = useMethod(DRAFT_INVOICES_METHOD, {
  method: "GET",
  params,
});

const loadError = computed(() => {
  const error = services.error || drafts.error;
  return error ? serverErrorText(error) : "";
});

const reload = () => {
  selected.value = new Set();
  if (!patient.value) return;
  patientName.reload();
  services.reload();
  drafts.reload();
};
watch(patient, reload);
watch(
  () => props.open,
  (open) => {
    if (open) patient.value = "";
  }
);

const toggle = (name) => {
  const next = new Set(selected.value);
  next.has(name) ? next.delete(name) : next.add(name);
  selected.value = next;
};
const allSelected = computed(
  () =>
    Boolean(services.data?.length) &&
    selected.value.size === services.data.length
);
const toggleAll = () => {
  selected.value = allSelected.value
    ? new Set()
    : new Set(services.data.map((service) => service.reference_name));
};

const selectedServices = computed(() =>
  (services.data || []).filter((service) =>
    selected.value.has(service.reference_name)
  )
);
const selectedTotal = computed(() =>
  selectedServices.value.reduce((total, service) => total + service.amount, 0)
);

const selectedOrders = () => ({
  ...params(),
  currency: props.currency,
  references: [...selected.value],
  amount_to_pay: selectedTotal.value,
  items: selectedServices.value.map((service) => ({
    reference_dn: service.reference_name,
    reference_dt: service.reference_type,
    item_name: service.service,
    amount: service.amount,
  })),
});

const done = () => {
  payingInvoice.value = null;
  reload();
  emit("paid");
};
</script>
