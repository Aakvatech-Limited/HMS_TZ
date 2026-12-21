<template>
  <Dialog
    :open="open"
    :title="selected || (creating ? 'New sales order' : 'Sales orders')"
    icon="lucide-clipboard-list"
    size="6xl"
    @update:open="emit('update:open', $event)"
  >
    <DialogErrorPanel
      v-if="dialogError"
      class="mb-4"
      :error="dialogError"
      @close="dialogError = null"
    />
    <SalesOrderDetail
      v-if="selected"
      :name="selected"
      :currency="currency"
      @back="closeOrder"
      @paid="emit('paid')"
    >
      <template #actions="slotProps">
        <slot name="order-actions" v-bind="slotProps" />
      </template>
    </SalesOrderDetail>
    <NewSalesOrder
      v-else-if="creating"
      :company="filters.company"
      :default-price-list="page.default_price_list"
      :currency="currency"
      @back="closeNew"
      @created="openCreated"
    />
    <div v-else class="flex flex-col gap-10">
      <div v-if="page.can_create" class="-mb-7 flex justify-end">
        <Button
          variant="solid"
          label="Make Order"
          icon-left="plus"
          :disabled="!filters.company"
          @click="creating = true"
        />
      </div>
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
        <Link
          v-for="field in LINK_FILTERS"
          :key="field.key"
          :label="field.label"
          :doctype="field.doctype"
          :value="filters[field.key]"
          :filters="
            field.key === 'warehouse' ? { company: filters.company } : {}
          "
          @change="(value) => (filters[field.key] = value || '')"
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
        v-if="orders.loading && !rows.length"
        class="py-8 text-center text-sm text-ink-gray-5"
      >
        Loading sales orders…
      </div>
      <div
        v-else-if="!rows.length"
        class="flex flex-col items-center gap-2 py-8 text-ink-gray-5"
      >
        <span class="lucide-clipboard-list size-6" aria-hidden="true" />
        <span class="text-sm">No sales orders for these filters</span>
      </div>
      <div
        v-if="rows.length"
        class="max-h-[55vh] overflow-y-auto rounded-8 border border-outline-gray-2"
      >
        <div
          :class="ROW_GRID"
          class="sticky top-0 z-10 border-b border-outline-gray-2 bg-surface-gray-2 py-2 text-sm-medium text-ink-gray-6"
        >
          <span>Order</span>
          <span>Customer</span>
          <span>Patient</span>
          <span>Date</span>
          <span class="text-right">No of Items</span>
          <span class="text-right">Total</span>
          <span>Status</span>
          <span />
        </div>
        <div
          v-for="order in rows"
          :key="order.name"
          role="button"
          tabindex="0"
          :class="ROW_GRID"
          class="cursor-pointer border-b border-outline-gray-1 py-2 text-base text-ink-gray-8 last:border-b-0 hover:bg-surface-gray-1"
          @click="selected = order.name"
          @keydown.enter="selected = order.name"
        >
          <span class="truncate">{{ order.name }}</span>
          <span class="truncate">
            {{ order.customer_name || order.customer }}
          </span>
          <span class="truncate">{{
            order.patient_name || order.patient || "—"
          }}</span>
          <span class="tabular-nums">{{ order.transaction_date }}</span>
          <span class="text-right tabular-nums">{{ order.items_count }}</span>
          <span class="text-right tabular-nums">
            {{ formatAmount(order.grand_total, currency) }}
          </span>
          <span class="flex flex-wrap gap-1">
            <Badge
              :label="order.docstatus ? 'Submitted' : 'Draft'"
              theme="gray"
            />
            <Badge
              v-if="order.med_change_request_status === 'Pending'"
              label="Change pending"
              theme="amber"
            />
          </span>
          <span class="flex justify-end">
            <Button
              v-if="!order.docstatus && page.can_submit"
              size="sm"
              variant="subtle"
              :class="{
                '!text-ink-blue-7':
                  order.med_change_request_status !== 'Pending',
              }"
              label="Submit"
              :loading="submitting === order.name"
              :disabled="order.med_change_request_status === 'Pending'"
              :tooltip="
                order.med_change_request_status === 'Pending'
                  ? 'Wait until the doctor approves the medication change'
                  : ''
              "
              @click.stop="submit(order)"
            />
            <BillOrderButton
              v-else-if="BILLABLE.includes(order.status) && page.can_bill"
              size="sm"
              variant="subtle"
              class="!text-ink-green-7"
              :sales-order="order.name"
              :currency="currency"
              @paid="paid"
            />
          </span>
        </div>
        <div v-if="hasMore" class="flex justify-center py-3">
          <Button
            label="Load more"
            :loading="orders.loading"
            @click="orders.reload()"
          />
        </div>
      </div>
    </div>
  </Dialog>
</template>

<script setup>
import { useMethod } from "@/data/api";
import Link from "@/components/controls/Link.vue";
import DialogErrorPanel from "@/components/appointments/DialogErrorPanel.vue";
import { provideDialogError } from "@/composables/dialogError";
import { serverErrorText, useToast } from "@/composables/useToast";
import { SEARCH_PATIENTS_METHOD } from "@/data/insurance";
import dayjs from "dayjs";
import { Badge, Button, Dialog, FormControl } from "frappe-ui";
import { reactive, ref, watch } from "vue";
import BillOrderButton from "./BillOrderButton.vue";
import NewSalesOrder from "./NewSalesOrder.vue";
import SalesOrderDetail from "./SalesOrderDetail.vue";
import {
  SALES_ORDERS_METHOD,
  SUBMIT_SALES_ORDER_METHOD,
  formatAmount,
} from "./receptionApi";

const props = defineProps({
  open: { type: Boolean, default: false },
  company: { type: String, default: "" },
  currency: { type: String, default: "" },
});
const emit = defineEmits(["update:open", "paid"]);

const ROW_GRID =
  "grid grid-cols-[10.5rem_minmax(0,1.5fr)_minmax(0,1.5fr)_6rem_5.5rem_7rem_minmax(0,1.1fr)_8.5rem] items-center gap-3 px-3";
// Submitted orders that still need an invoice.
const BILLABLE = ["To Bill", "To Deliver and Bill"];
const STATUS_OPTIONS = [
  { label: "", value: "" },
  { label: "Draft", value: "Draft" },
  { label: "Submitted, not invoiced", value: "Submitted" },
];
const LINK_FILTERS = [
  { key: "company", label: "Company", doctype: "Company" },
  { key: "customer", label: "Customer", doctype: "Customer" },
  { key: "warehouse", label: "Warehouse", doctype: "Warehouse" },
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
  company: props.company,
  customer: "",
  patient: "",
  warehouse: "",
});
const selected = ref("");
const creating = ref(false);
const rows = ref([]);
const hasMore = ref(false);
const page = ref({});
const submitting = ref("");

const dateRange = () => {
  if (filters.period === "Custom") return [filters.from_date, filters.to_date];
  return PERIODS[filters.period]().map((day) => day.format("YYYY-MM-DD"));
};

// Errors of this dialog and the components inside it stay in one panel until closed.
const dialogError = provideDialogError();
const { showError } = useToast(dialogError);
const showServerError = (error) => showError(serverErrorText(error));

const orders = useMethod(SALES_ORDERS_METHOD, {
  method: "GET",
  params: () => {
    const [from_date, to_date] = dateRange();
    const { company, status, customer, patient, warehouse } = filters;
    return {
      company,
      from_date,
      to_date,
      ...(status && { status }),
      ...(customer && { customer }),
      ...(patient && { patient }),
      ...(warehouse && { warehouse }),
      start: rows.value.length,
    };
  },
  onError: showServerError,
  onSuccess: (result) => {
    rows.value = [...rows.value, ...result.orders];
    hasMore.value = result.has_more;
    page.value = result;
  },
});

const load = () => {
  const [from, to] = dateRange();
  if (
    props.open &&
    !selected.value &&
    !creating.value &&
    filters.company &&
    from &&
    to
  ) {
    rows.value = [];
    hasMore.value = false;
    orders.reload();
  }
};
watch(
  () => props.company,
  (company) => (filters.company = company),
  { immediate: true }
);
watch(() => [props.open, { ...filters }], load, { deep: true });

const closeOrder = () => {
  selected.value = "";
  load();
};

// Closing the dialog drops the open order, so it opens on the list next time.
watch(
  () => props.open,
  (open) => {
    if (open) return;
    selected.value = "";
    creating.value = false;
    dialogError.value = null;
  }
);

const closeNew = () => {
  creating.value = false;
  load();
};
const openCreated = (name) => {
  creating.value = false;
  selected.value = name;
};

const submitOrder = useMethod(SUBMIT_SALES_ORDER_METHOD, {
  method: "POST",
  onSuccess: () => load(),
  onError: showServerError,
});
const submit = (order) => {
  submitting.value = order.name;
  submitOrder
    .submit({ name: order.name })
    .catch(() => {})
    .finally(() => (submitting.value = ""));
};
const paid = () => {
  load();
  emit("paid");
};
</script>
