<template>
  <div class="flex flex-col gap-4">
    <div v-if="!order.data" class="py-8 text-center text-sm text-ink-gray-5">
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
      <div
        v-if="order.data.can_edit"
        class="grid grid-cols-3 gap-3 rounded-8 border border-outline-gray-2 p-3"
      >
        <Link
          label="Price list"
          doctype="Price List"
          :value="form.price_list"
          :filters="{ selling: 1, enabled: 1 }"
          @change="setPriceList"
        />
        <Link
          label="Item tax template"
          doctype="Item Tax Template"
          :value="form.item_tax_template"
          :filters="{ company: order.data.company, disabled: 0 }"
          @change="(value) => (form.item_tax_template = value || '')"
        />
        <FormControl
          v-if="!order.data.patient"
          v-model="form.patient_name"
          label="Patient Actual Name"
        />
      </div>

      <div class="mt-4 rounded-6 border border-outline-gray-2">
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
          <span />
        </div>
        <div
          v-for="item in form.items"
          :key="item.name || item.item_code"
          :class="ITEM_GRID"
          class="border-b border-outline-gray-1 py-2 text-base text-ink-gray-8 last:border-b-0"
        >
          <Badge :label="itemType(item)" class="w-full justify-center" />
          <span class="truncate" :title="item.item_code">
            {{ item.item_name }}
          </span>
          <Link
            v-if="order.data.can_edit && item.warehouse"
            doctype="Warehouse"
            :value="item.warehouse"
            :filters="{ company: order.data.company, is_group: 0 }"
            @change="(value) => setWarehouse(item, value)"
          />
          <span v-else class="truncate text-ink-gray-6">
            {{ item.warehouse || "—" }}
          </span>
          <span
            class="text-right tabular-nums"
            :class="stockClass(item)"
            :title="isShort(item) ? shortReason(item) : ''"
          >
            {{ item.available_qty ?? (item.is_short ? "Not stocked" : "—") }}
          </span>
          <FormControl
            v-if="order.data.can_edit_items"
            v-model.number="item.qty"
            type="number"
            min="1"
          />
          <span
            v-else
            class="text-right tabular-nums"
            :class="{ 'text-ink-red-6': isShort(item) }"
          >
            {{ item.qty }}
          </span>
          <span
            class="text-right tabular-nums"
            :class="{ 'text-ink-red-7': !item.rate }"
          >
            {{ item.rate ? formatAmount(item.rate, currency) : "No price" }}
          </span>
          <span class="text-right tabular-nums">
            {{ formatAmount(item.rate * item.qty, currency) }}
          </span>
          <Button
            v-if="order.data.can_edit_items && form.items.length > 1"
            variant="ghost"
            :aria-label="`Remove ${item.item_name}`"
            @click="form.items.splice(form.items.indexOf(item), 1)"
          >
            <span class="lucide-x size-4" aria-hidden="true" />
          </Button>
          <span v-else />
        </div>
        <div
          class="flex items-center justify-between border-t border-outline-gray-2 px-3 py-2"
        >
          <span class="text-sm text-ink-gray-6">Total</span>
          <span class="text-base-semibold tabular-nums text-ink-gray-9">
            {{ formatAmount(total, currency) }}
          </span>
        </div>
      </div>
      <div v-if="order.data.can_edit_items" class="w-1/3">
        <Link
          doctype="Item"
          value=""
          :filters="{ is_sales_item: 1, is_stock_item: 1, disabled: 0 }"
          placeholder="Add item"
          @change="addItem"
        />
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

      <div class="flex items-center justify-end gap-3">
        <Button
          class="mr-auto"
          variant="ghost"
          icon-left="lucide-arrow-left"
          label="All sales orders"
          @click="emit('back')"
        />
        <template v-if="isDirty">
          <Button variant="ghost" label="Discard" @click="resetForm" />
          <Button
            variant="subtle"
            class="!text-ink-blue-7"
            label="Save"
            icon-left="lucide-save"
            :loading="saveOrder.loading"
            :disabled="!form.price_list"
            @click="save"
          />
        </template>
        <Button
          v-else-if="order.data.can_submit"
          variant="subtle"
          :class="{ '!text-ink-blue-7': !submitBlock }"
          label="Submit order"
          icon-left="lucide-check"
          :loading="submitOrder.loading"
          :disabled="Boolean(submitBlock)"
          :tooltip="submitBlock"
          @click="submitOrder.submit({ name })"
        />
        <slot name="actions" :order="order.data" :is-dirty="isDirty" />
        <BillOrderButton
          v-if="order.data.can_invoice && !isDirty"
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
import { callMethod, useMethod } from "@/data/api";
import Link from "@/components/controls/Link.vue";
import { serverErrorText, useToast } from "@/composables/useToast";
import { Badge, Button, FormControl } from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import BillOrderButton from "./BillOrderButton.vue";
import {
  MEDICATION_CHANGE_METHOD,
  SALES_ITEMS_METHOD,
  SALES_ORDER_METHOD,
  SAVE_SALES_ORDER_METHOD,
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
  "grid grid-cols-[6rem_minmax(0,1.6fr)_minmax(0,1.3fr)_6rem_5rem_7rem_7rem_2rem] items-center gap-3 px-3";
const ITEM_KEYS = ["name", "item_code", "qty", "warehouse"];

const { showSuccess, showError, clearError } = useToast();
const showServerError = (error) => showError(serverErrorText(error));
const changeComment = ref("");

// Save and submit reply with the saved order, so the shown order lives here, not in the request.
const order = reactive({ data: null });
const loadOrder = useMethod(SALES_ORDER_METHOD, {
  method: "GET",
  params: () => ({ name: props.name }),
  onSuccess: (data) => (order.data = data),
  onError: showServerError,
});
watch(
  () => props.name,
  () => loadOrder.reload(),
  { immediate: true }
);
const showOrder = (data) => (order.data = data);

// Edits stay on screen until Save; the saved order is the one in order.data.
const form = reactive({
  price_list: "",
  item_tax_template: "",
  patient_name: "",
  items: [],
});
const savedForm = (data) => ({
  price_list: data.selling_price_list || "",
  item_tax_template: data.item_tax_template || "",
  patient_name: data.patient_name || "",
  items: data.items.map((item) => ({ ...item })),
});
const resetForm = () => Object.assign(form, savedForm(order.data));
watch(
  () => order.data,
  (data) => data && resetForm()
);

const editable = (values) =>
  JSON.stringify({
    ...values,
    patient_name: values.patient_name.trim(),
    items: values.items.map((item) => ITEM_KEYS.map((key) => item[key])),
  });
const isDirty = computed(
  () =>
    Boolean(order.data) && editable(form) !== editable(savedForm(order.data))
);
const total = computed(() =>
  isDirty.value
    ? form.items.reduce((sum, item) => sum + item.rate * (item.qty || 0), 0)
    : order.data.amount_to_pay
);

// Each call has its own request, so lookups made together all finish.
// Rate on the form's price list and stock in the warehouse, for stock items only.
const fetchItems = (codes, warehouse) =>
  callMethod(
    SALES_ITEMS_METHOD,
    {
      price_list: form.price_list,
      warehouse,
      item_codes: JSON.stringify(codes),
    },
    "GET"
  ).catch((error) => {
    showServerError(error);
    throw error;
  });

// A new row gets qty 1 and the order's warehouse, else the first row's.
const addItem = async (item_code) => {
  if (!item_code || form.items.some((item) => item.item_code === item_code))
    return;
  const warehouse = order.data.set_warehouse || form.items[0]?.warehouse || "";
  const details = await fetchItems([item_code], warehouse);
  if (details[item_code])
    form.items.push({ item_code, qty: 1, warehouse, ...details[item_code] });
};
const setWarehouse = async (item, warehouse) => {
  if (!warehouse || warehouse === item.warehouse) return;
  item.warehouse = warehouse;
  const details = await fetchItems([item.item_code], warehouse);
  if (details[item.item_code])
    item.available_qty = details[item.item_code].available_qty;
};
const setPriceList = async (priceList) => {
  if (!priceList) return;
  form.price_list = priceList;
  const details = await fetchItems(
    form.items.map((item) => item.item_code),
    form.items[0]?.warehouse
  );
  form.items.forEach((item) => {
    if (details[item.item_code]) item.rate = details[item.item_code].rate;
  });
};

const saveOrder = useMethod(SAVE_SALES_ORDER_METHOD, {
  method: "POST",
  onSuccess: (data) => {
    clearError();
    showOrder(data);
    showSuccess(`Sales order ${props.name} saved`);
  },
  onError: showServerError,
});
const save = () =>
  saveOrder.submit({
    sales_order: props.name,
    price_list: form.price_list,
    item_tax_template: form.item_tax_template || null,
    patient_name: form.patient_name,
    items: form.items.map((item) =>
      Object.fromEntries(ITEM_KEYS.map((key) => [key, item[key]]))
    ),
  });

// Rows without a prescription type are stock items sold at the counter.
const itemType = (item) =>
  item.reference_dt || item.available_qty === null
    ? orderType(item.reference_dt)
    : "Medication";

const submitOrder = useMethod(SUBMIT_SALES_ORDER_METHOD, {
  method: "POST",
  onSuccess: (data) => {
    showOrder(data);
    showSuccess(`Sales order ${props.name} submitted`);
  },
  onError: showServerError,
});
const medicationChange = useMethod(MEDICATION_CHANGE_METHOD, {
  method: "POST",
  onSuccess: (data) => {
    showOrder(data.sales_order);
    changeComment.value = "";
    showSuccess(`Medication change request ${data.name} sent to the doctor`);
  },
  onError: showServerError,
});

const canRequestChange = computed(
  () =>
    order.data?.can_edit &&
    order.data.allow_med_change_request &&
    order.data.med_change_request_status !== "Pending"
);
const shortReason = (item) =>
  item.available_qty === null
    ? "This drug keeps no stock, so the order cannot be submitted"
    : `Only ${item.available_qty} in ${item.warehouse}; pick another warehouse`;
// A stock row is short when its warehouse holds less than its qty.
const isShort = (item) =>
  item.available_qty === null ? item.is_short : item.qty > item.available_qty;

/** Why Submit is blocked: the same checks the Sales Order makes on submit. */
const submitBlock = computed(() => {
  if (order.data?.med_change_request_status === "Pending") {
    return "Wait until the doctor approves the medication change";
  }
  const short = form.items.find(isShort);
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
    { label: "Price list", value: !data.can_edit && data.selling_price_list },
  ].filter((detail) => detail.value);
});

/** Green when the warehouse covers the qty; red when it is short or empty. */
const stockClass = (item) => {
  if (item.available_qty === null) {
    return item.is_short ? "text-ink-red-6" : "text-ink-gray-5";
  }
  return isShort(item) || item.available_qty <= 0
    ? "text-ink-red-6"
    : "text-ink-green-6";
};

const paid = () => {
  loadOrder.reload();
  emit("paid");
};
</script>
