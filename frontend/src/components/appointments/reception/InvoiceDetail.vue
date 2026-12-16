<template>
  <div class="flex flex-col gap-4">
    <div v-if="!invoice.data" class="py-8 text-center text-sm text-ink-gray-5">
      Loading invoice…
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
              :label="invoice.data.docstatus ? 'Submitted' : 'Draft'"
              :theme="invoice.data.docstatus ? 'green' : 'gray'"
            />
            <Badge
              v-if="invoice.data.discount"
              :label="`Discount ${invoice.data.discount.toLowerCase()}`"
              :theme="invoice.data.discount === 'Pending' ? 'amber' : 'blue'"
            />
          </dd>
        </div>
      </dl>
      <div
        v-if="invoice.data.can_edit"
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
          :filters="{ company: invoice.data.company, disabled: 0 }"
          @change="(value) => (form.item_tax_template = value || '')"
        />
        <FormControl
          v-if="!invoice.data.patient"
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
            v-if="invoice.data.can_edit && item.warehouse"
            doctype="Warehouse"
            :value="item.warehouse"
            :filters="{ company: invoice.data.company, is_group: 0 }"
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
            v-if="invoice.data.can_edit_items"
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
            v-if="invoice.data.can_edit_items && form.items.length > 1"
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
      <div v-if="invoice.data.can_edit_items" class="w-1/3">
        <Link
          doctype="Item"
          value=""
          :filters="{ is_sales_item: 1, is_stock_item: 1, disabled: 0 }"
          placeholder="Add item"
          @change="addItem"
        />
      </div>

      <div class="flex items-center justify-end gap-3">
        <Button
          class="mr-auto"
          variant="ghost"
          icon-left="lucide-arrow-left"
          label="All invoices"
          @click="emit('back')"
        />
        <template v-if="isDirty">
          <Button variant="ghost" label="Discard" @click="resetForm" />
          <Button
            variant="subtle"
            class="!text-ink-blue-7"
            label="Save"
            icon-left="lucide-save"
            :loading="saveInvoice.loading"
            :disabled="!form.price_list"
            @click="save"
          />
        </template>
        <PayInvoiceButton
          v-else-if="invoice.data.can_pay"
          variant="subtle"
          class="!text-ink-green-7"
          :invoice="invoice.data"
          :currency="currency"
          label="Make Payment"
          @paid="paid"
        />
        <Button
          v-if="invoice.data.needs_vfd"
          variant="subtle"
          class="!text-ink-blue-7"
          label="Send VFD"
          icon-left="lucide-send"
          :loading="generateVfd.loading"
          @click="generateVfd.submit({ invoice: name })"
        />
        <Button
          v-if="invoice.data.docstatus && !isDirty"
          variant="subtle"
          label="Print"
          icon-left="lucide-printer"
          @click="printInvoice(name)"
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
import { computed, reactive, watch } from "vue";
import PayInvoiceButton from "./PayInvoiceButton.vue";
import {
  GENERATE_VFD_METHOD,
  INVOICE_METHOD,
  SALES_ITEMS_METHOD,
  SAVE_INVOICE_METHOD,
  formatAmount,
  orderType,
  printInvoice,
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

// Save and submit reply with the saved invoice, so the shown invoice lives here, not in the request.
const invoice = reactive({ data: null });
const loadInvoice = useMethod(INVOICE_METHOD, {
  method: "GET",
  params: () => ({ name: props.name }),
  onSuccess: (data) => (invoice.data = data),
  onError: showServerError,
});
watch(
  () => props.name,
  () => loadInvoice.reload(),
  { immediate: true }
);

// Edits stay on screen until Save; the saved invoice is the one in invoice.data.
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
const resetForm = () => Object.assign(form, savedForm(invoice.data));
watch(
  () => invoice.data,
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
    Boolean(invoice.data) &&
    editable(form) !== editable(savedForm(invoice.data))
);
const total = computed(() =>
  isDirty.value
    ? form.items.reduce((sum, item) => sum + item.rate * (item.qty || 0), 0)
    : invoice.data.amount_to_pay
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

// A new row gets qty 1 and the first row's warehouse.
const addItem = async (item_code) => {
  if (!item_code || form.items.some((item) => item.item_code === item_code))
    return;
  const warehouse = form.items[0]?.warehouse || "";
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

const saveInvoice = useMethod(SAVE_INVOICE_METHOD, {
  method: "POST",
  onSuccess: (data) => {
    clearError();
    invoice.data = data;
    showSuccess(`Invoice ${props.name} saved`);
  },
  onError: showServerError,
});
const save = () =>
  saveInvoice.submit({
    invoice: props.name,
    price_list: form.price_list,
    item_tax_template: form.item_tax_template || null,
    patient_name: form.patient_name,
    items: form.items.map((item) =>
      Object.fromEntries(ITEM_KEYS.map((key) => [key, item[key]]))
    ),
  });

// Rows without a service type are stock items sold at the counter.
const itemType = (item) =>
  item.reference_dt || item.available_qty === null
    ? orderType(item.reference_dt)
    : "Medication";

const shortReason = (item) =>
  item.available_qty === null
    ? "This drug keeps no stock"
    : `Only ${item.available_qty} in ${item.warehouse}; pick another warehouse`;
// A stock row is short when its warehouse holds less than its qty.
const isShort = (item) =>
  item.available_qty === null ? item.is_short : item.qty > item.available_qty;

const details = computed(() => {
  const data = invoice.data || {};
  return [
    { label: "Customer", value: data.customer_name || data.customer },
    {
      label: "Patient",
      value: [data.patient, data.patient_name].filter(Boolean).join(" · "),
    },
    { label: "Date", value: data.posting_date },
    { label: "Price list", value: !data.can_edit && data.selling_price_list },
    {
      label: "Outstanding",
      value:
        data.docstatus === 1 &&
        formatAmount(data.outstanding_amount, props.currency),
    },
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

const generateVfd = useMethod(GENERATE_VFD_METHOD, {
  method: "POST",
  onSuccess: (data) => {
    invoice.data = data;
    showSuccess(`Invoice ${props.name} sent to TRA`);
  },
  onError: showServerError,
});

const paid = () => {
  loadInvoice.reload();
  emit("paid");
};
</script>
