<template>
  <div class="flex flex-col gap-4">
    <ErrorMessage v-if="order.error" :message="serverErrorText(order.error)" />
    <div
      v-else-if="!order.data"
      class="py-8 text-center text-sm text-ink-gray-5"
    >
      Loading sales order…
    </div>
    <template v-else>
      <dl class="grid grid-cols-3 gap-x-6 gap-y-2 text-base">
        <div
          v-for="detail in details"
          :key="detail.label"
          class="flex min-w-0 gap-2"
        >
          <dt class="shrink-0 text-ink-gray-5">{{ detail.label }}:</dt>
          <dd class="truncate text-ink-gray-8" :title="detail.value">
            {{ detail.value }}
          </dd>
        </div>
        <div class="flex min-w-0 items-center gap-2">
          <dt class="shrink-0 text-ink-gray-5">Status:</dt>
          <dd class="flex flex-wrap items-center gap-2">
            <Badge
              :label="order.data.docstatus ? 'Submitted' : 'Draft'"
              :theme="order.data.docstatus ? 'green' : 'gray'"
            />
            <Badge
              v-if="order.data.med_change_request_status"
              :label="`Medication change ${order.data.med_change_request_status.toLowerCase()}`"
              :theme="
                order.data.med_change_request_status === 'Pending'
                  ? 'amber'
                  : 'blue'
              "
            />
          </dd>
        </div>
      </dl>

      <div class="rounded-6 border border-outline-gray-2">
        <div
          :class="ITEM_GRID"
          class="border-b border-outline-gray-2 bg-surface-gray-2 py-2 text-sm-medium text-ink-gray-6"
        >
          <span>Type</span>
          <span>Item</span>
          <span>Warehouse</span>
          <span class="text-right">Av. Qty</span>
          <span class="text-right">Qty</span>
          <span class="text-right">Rate</span>
          <span class="text-right">Amount</span>
        </div>
        <div
          v-for="item in order.data.items"
          :key="item.name"
          :class="ITEM_GRID"
          class="border-b border-outline-gray-1 py-2 text-base text-ink-gray-8 last:border-b-0"
        >
          <Badge
            :label="orderType(item.reference_dt)"
            class="w-full justify-center"
          />
          <span class="truncate" :title="item.item_code">
            {{ item.item_name }}
          </span>
          <Link
            v-if="order.data.can_edit && item.warehouse"
            doctype="Warehouse"
            :value="item.warehouse"
            :filters="{ company: order.data.company, is_group: 0 }"
            @change="(value) => moveItem(item, value)"
          />
          <span v-else class="truncate text-ink-gray-6">
            {{ item.warehouse || "—" }}
          </span>
          <span
            class="text-right tabular-nums"
            :class="stockClass(item)"
            :title="item.is_short ? shortReason(item) : ''"
          >
            {{ item.available_qty ?? (item.is_short ? "Not stocked" : "—") }}
          </span>
          <span
            class="text-right tabular-nums"
            :class="{ 'text-ink-red-6': item.is_short }"
          >
            {{ item.qty }}
          </span>
          <span class="text-right tabular-nums">
            {{ formatAmount(item.rate, currency) }}
          </span>
          <span class="text-right tabular-nums">
            {{ formatAmount(item.amount, currency) }}
          </span>
        </div>
        <div
          class="flex items-center justify-between border-t border-outline-gray-2 px-3 py-2"
        >
          <span class="text-sm text-ink-gray-6">Total</span>
          <span class="text-base-semibold tabular-nums text-ink-gray-9">
            {{ formatAmount(order.data.amount_to_pay, currency) }}
          </span>
        </div>
      </div>

      <section
        v-if="canRequestChange"
        class="flex flex-col gap-2 rounded-6 border border-outline-gray-2 p-3"
      >
        <FormControl
          v-model="changeComment"
          type="textarea"
          label="Medication change request"
          placeholder="Write the drugs to change and why"
        />
        <div class="flex justify-end">
          <Button
            label="Request change"
            icon-left="lucide-pill"
            :loading="medicationChange.loading"
            :disabled="!changeComment.trim()"
            @click="
              medicationChange.submit({
                sales_order: name,
                comment: changeComment,
              })
            "
          />
        </div>
      </section>

      <ErrorMessage :message="actionError" />
      <div class="flex items-center justify-end gap-3">
        <Button
          class="mr-auto"
          variant="ghost"
          icon-left="lucide-arrow-left"
          label="All sales orders"
          @click="emit('back')"
        />
        <Button
          v-if="order.data.can_submit"
          variant="subtle"
          :class="{ '!text-ink-blue-7': !submitBlock }"
          label="Submit order"
          icon-left="lucide-check"
          :loading="submitOrder.loading"
          :disabled="Boolean(submitBlock)"
          :tooltip="submitBlock"
          @click="submitOrder.submit({ name })"
        />
        <BillOrderButton
          v-if="order.data.can_invoice"
          variant="subtle"
          class="!text-ink-green-7"
          :sales-order="name"
          :currency="currency"
          label="Make Payment"
          @paid="paid"
        />
      </div>
    </template>
  </div>
</template>

<script setup>
import Link from "@/components/controls/Link.vue";
import { serverErrorText, useToast } from "@/composables/useToast";
import {
  Badge,
  Button,
  ErrorMessage,
  FormControl,
  createResource,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import BillOrderButton from "./BillOrderButton.vue";
import {
  MEDICATION_CHANGE_METHOD,
  SALES_ORDER_METHOD,
  SET_ITEM_WAREHOUSE_METHOD,
  SUBMIT_SALES_ORDER_METHOD,
  formatAmount,
  orderType,
} from "./receptionApi";

const props = defineProps({
  name: { type: String, required: true },
  currency: { type: String, default: "" },
});
const emit = defineEmits(["back", "paid"]);

const ITEM_GRID =
  "grid grid-cols-[6rem_minmax(0,1.6fr)_minmax(0,1.3fr)_6rem_3rem_7rem_7rem] items-center gap-3 px-3";

const { showSuccess } = useToast(null);
const changeComment = ref("");

const order = createResource({
  url: SALES_ORDER_METHOD,
  method: "GET",
  makeParams: () => ({ name: props.name }),
});
watch(
  () => props.name,
  () => order.reload(),
  { immediate: true }
);

const showOrder = (data) => order.setData(data);
const setItemWarehouse = createResource({
  url: SET_ITEM_WAREHOUSE_METHOD,
  method: "POST",
  onSuccess: showOrder,
  onError: () => order.reload(),
});
const submitOrder = createResource({
  url: SUBMIT_SALES_ORDER_METHOD,
  method: "POST",
  onSuccess: (data) => {
    showOrder(data);
    showSuccess(`Sales order ${props.name} submitted`);
  },
});
const medicationChange = createResource({
  url: MEDICATION_CHANGE_METHOD,
  method: "POST",
  onSuccess: (data) => {
    showOrder(data.sales_order);
    changeComment.value = "";
    showSuccess(`Medication change request ${data.name} sent to the doctor`);
  },
});

const canRequestChange = computed(
  () =>
    order.data?.can_edit &&
    order.data.allow_med_change_request &&
    order.data.med_change_request_status !== "Pending"
);
const actionError = computed(() => {
  const error =
    setItemWarehouse.error || submitOrder.error || medicationChange.error;
  return error ? serverErrorText(error) : "";
});

const shortReason = (item) =>
  item.available_qty === null
    ? "This drug keeps no stock, so the order cannot be submitted"
    : `Only ${item.available_qty} in ${item.warehouse}; pick another warehouse`;

/** Why Submit is blocked: the same checks the Sales Order makes on submit. */
const submitBlock = computed(() => {
  if (order.data?.med_change_request_status === "Pending") {
    return "Wait until the doctor approves the medication change";
  }
  const short = order.data?.items.find((item) => item.is_short);
  return short ? `${short.item_name}: ${shortReason(short)}` : "";
});

const details = computed(() => {
  const data = order.data || {};
  return [
    { label: "Customer", value: data.customer_name || data.customer },
    {
      label: "Patient",
      value: [data.patient, data.patient_name].filter(Boolean).join(" · "),
    },
    { label: "Encounter", value: data.patient_encounter },
    { label: "Date", value: data.transaction_date },
    { label: "Price list", value: data.selling_price_list },
  ].filter((detail) => detail.value);
});

/** Green when the warehouse covers the qty; red when it is short or empty. */
const stockClass = (item) => {
  if (item.available_qty === null) {
    return item.is_short ? "text-ink-red-6" : "text-ink-gray-5";
  }
  return item.is_short || item.available_qty <= 0
    ? "text-ink-red-6"
    : "text-ink-green-6";
};

const moveItem = (item, warehouse) => {
  if (!warehouse || warehouse === item.warehouse) return;
  setItemWarehouse.submit({
    sales_order: props.name,
    item: item.name,
    warehouse,
  });
};

const paid = () => {
  order.reload();
  emit("paid");
};
</script>
