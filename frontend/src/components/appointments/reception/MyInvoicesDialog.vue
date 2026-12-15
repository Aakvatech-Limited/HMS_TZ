<template>
  <Dialog
    :open="open"
    :title="selected || 'My invoices'"
    icon="lucide-receipt"
    size="7xl"
    @update:open="emit('update:open', $event)"
  >
    <DialogErrorPanel
      v-if="dialogError"
      class="mb-4"
      :error="dialogError"
      @close="dialogError = null"
    />
    <InvoiceDetail
      v-if="selected"
      :name="selected"
      :currency="currency"
      @back="closeInvoice"
      @paid="paid"
    />
    <div v-else class="flex flex-col gap-10">
      <div
        class="grid grid-cols-3 gap-3 rounded-8 border border-outline-gray-2 p-3"
      >
        <FormControl
          v-model="filters.period"
          type="select"
          label="Period"
          :options="[...Object.keys(PERIODS), 'Custom']"
        />
        <template v-if="filters.period === 'Custom'">
          <FormControl v-model="filters.from_date" type="date" label="From" />
          <FormControl v-model="filters.to_date" type="date" label="To" />
        </template>
        <FormControl
          v-model="filters.status"
          type="select"
          label="Status"
          :options="STATUS_OPTIONS"
        />
        <FormControl
          v-if="vfdStatuses.length"
          v-model="filters.vfd_status"
          type="select"
          label="VFD Status"
          :options="['', ...vfdStatuses]"
        />
        <Link
          label="Customer"
          doctype="Customer"
          :value="filters.customer"
          @change="(value) => (filters.customer = value || '')"
        />
        <Link
          label="Patient"
          doctype="Patient"
          :value="filters.patient"
          :search-method="SEARCH_PATIENTS_METHOD"
          :page-length="20"
          placeholder="Search by name, ID, mobile or card no"
          @change="(value) => (filters.patient = value || '')"
        >
          <template #item-label="{ option }">
            <div class="flex min-w-0 flex-col">
              <span class="truncate text-ink-gray-8">
                {{ option.patient_name || option.value }}
              </span>
              <span class="truncate text-sm text-ink-gray-5">
                {{
                  [option.value, option.sex, option.mobile]
                    .filter(Boolean)
                    .join(" · ")
                }}
              </span>
            </div>
          </template>
        </Link>
      </div>

      <div
        v-if="invoices.loading && !rows.length"
        class="py-8 text-center text-sm text-ink-gray-5"
      >
        Loading invoices…
      </div>
      <div
        v-else-if="!rows.length"
        class="flex flex-col items-center gap-2 py-8 text-ink-gray-5"
      >
        <span class="lucide-receipt size-6" aria-hidden="true" />
        <span class="text-sm">No invoices for these filters</span>
      </div>
      <div
        v-else
        class="max-h-[55vh] overflow-y-auto rounded-8 border border-outline-gray-2"
      >
        <div
          :class="ROW_GRID"
          class="sticky top-0 z-10 border-b border-outline-gray-2 bg-surface-gray-2 py-2 text-sm-medium text-ink-gray-6"
        >
          <span>Invoice</span>
          <span>Customer</span>
          <span>Patient</span>
          <span>Date</span>
          <span class="text-right">No of Items</span>
          <span class="text-right">Total</span>
          <span>Status</span>
          <span />
          <span />
        </div>
        <div
          v-for="invoice in rows"
          :key="invoice.name"
          role="button"
          tabindex="0"
          :class="ROW_GRID"
          class="cursor-pointer border-b border-outline-gray-1 py-2 text-base text-ink-gray-8 last:border-b-0 hover:bg-surface-gray-1"
          @click="selected = invoice.name"
          @keydown.enter="selected = invoice.name"
        >
          <span class="truncate" :title="invoice.name">{{
            invoice.name
          }}</span>
          <span class="truncate">
            {{ invoice.customer_name || invoice.customer }}
          </span>
          <span class="truncate">
            {{ invoice.patient_name || invoice.patient || "—" }}
          </span>
          <span class="tabular-nums">{{ invoice.posting_date }}</span>
          <span class="text-right tabular-nums">
            {{ invoice.items_count }}
          </span>
          <span class="text-right tabular-nums">
            {{ formatAmount(invoice.grand_total, currency) }}
          </span>
          <span>
            <Badge
              :label="invoice.docstatus ? 'Submitted' : 'Draft'"
              :theme="invoice.docstatus ? 'green' : 'gray'"
            />
          </span>
          <span class="flex justify-end">
            <Button
              v-if="invoice.needs_vfd"
              size="sm"
              variant="subtle"
              class="!text-ink-blue-7"
              label="Send VFD"
              icon-left="lucide-send"
              :loading="sending === invoice.name"
              @click.stop="sendVfd(invoice.name)"
            />
          </span>
          <span class="flex justify-end">
            <PayInvoiceButton
              v-if="isPayable(invoice)"
              size="sm"
              variant="subtle"
              class="!text-ink-green-7"
              :invoice="invoice"
              :currency="currency"
              @paid="paid"
            />
            <Button
              v-else-if="invoice.docstatus"
              size="sm"
              variant="subtle"
              label="Print"
              icon-left="lucide-printer"
              @click.stop="printInvoice(invoice.name)"
            />
          </span>
        </div>
      </div>
    </div>
  </Dialog>
</template>

<script setup>
import Link from "@/components/controls/Link.vue";
import DialogErrorPanel from "@/components/appointments/DialogErrorPanel.vue";
import { provideDialogError } from "@/composables/dialogError";
import { serverErrorText, useToast } from "@/composables/useToast";
import { SEARCH_PATIENTS_METHOD } from "@/data/insurance";
import dayjs from "dayjs";
import { Badge, Button, Dialog, FormControl, createResource } from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import InvoiceDetail from "./InvoiceDetail.vue";
import PayInvoiceButton from "./PayInvoiceButton.vue";
import {
  GENERATE_VFD_METHOD,
  printInvoice,
  MY_INVOICES_METHOD,
  formatAmount,
} from "./receptionApi";

const props = defineProps({
  open: { type: Boolean, default: false },
  company: { type: String, default: "" },
  currency: { type: String, default: "" },
});
const emit = defineEmits(["update:open", "paid"]);

const ROW_GRID =
  "grid grid-cols-[10.5rem_minmax(0,1.4fr)_minmax(0,1.4fr)_6rem_5rem_7rem_6.5rem_7rem_5.5rem] items-center gap-3 px-3";
const STATUS_OPTIONS = [
  { label: "", value: "" },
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
const today = dayjs().format("YYYY-MM-DD");
const filters = reactive({
  period: "Today",
  from_date: today,
  to_date: today,
  status: "",
  customer: "",
  patient: "",
  vfd_status: "",
});
const selected = ref("");

const dateRange = () => {
  if (filters.period === "Custom") return [filters.from_date, filters.to_date];
  return PERIODS[filters.period]().map((day) => day.format("YYYY-MM-DD"));
};

// Errors of this dialog and the components inside it stay in one panel until closed.
const dialogError = provideDialogError();
const { showError, showSuccess } = useToast(dialogError);

const invoices = createResource({
  url: MY_INVOICES_METHOD,
  method: "GET",
  makeParams: () => {
    const [from_date, to_date] = dateRange();
    const { status, customer, patient, vfd_status } = filters;
    return {
      company: props.company,
      from_date,
      to_date,
      ...(status && { status }),
      ...(customer && { customer }),
      ...(patient && { patient }),
      ...(vfd_status && { vfd_status }),
    };
  },
  onError: (error) => showError(serverErrorText(error)),
});
const rows = computed(() => invoices.data?.invoices || []);
const vfdStatuses = computed(() => invoices.data?.vfd_statuses || []);

// A draft can be paid from the list unless its discount request still waits.
const isPayable = (invoice) =>
  invoices.data?.can_pay &&
  !invoice.docstatus &&
  invoice.hms_tz_discount_status !== "Pending";

const load = () =>
  props.open &&
  !selected.value &&
  props.company &&
  dateRange().every(Boolean) &&
  invoices.reload();
watch(() => [props.open, { ...filters }], load, { deep: true });

const closeInvoice = () => {
  selected.value = "";
  load();
};

// Closing the dialog drops the open invoice, so it opens on the list next time.
watch(
  () => props.open,
  (open) => {
    if (open) return;
    selected.value = "";
    dialogError.value = null;
  }
);

const sending = ref("");
const generateVfd = createResource({
  url: GENERATE_VFD_METHOD,
  method: "POST",
  onError: (error) => showError(serverErrorText(error)),
});
const sendVfd = (name) => {
  sending.value = name;
  generateVfd
    .submit({ invoice: name })
    .then(() => {
      showSuccess(`Invoice ${name} sent to TRA`);
      load();
    })
    .catch(() => {})
    .finally(() => (sending.value = ""));
};

const paid = () => {
  load();
  emit("paid");
};
</script>
