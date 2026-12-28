<template>
  <div class="flex flex-col gap-6">
    <div
      class="grid grid-cols-3 gap-3 rounded-8 border border-outline-gray-2 p-3"
    >
      <Link
        label="Customer"
        doctype="Customer"
        :value="form.customer"
        @change="(value) => (form.customer = value || '')"
      />
      <Link
        label="Price list"
        doctype="Price List"
        :value="form.price_list"
        :filters="{ selling: 1, enabled: 1 }"
        @change="setPriceList"
      />
      <FormControl :model-value="company" label="Company" disabled />
      <FormControl v-model="form.patient_name" label="Patient Actual Name" />
      <FormControl v-model="form.mobile" label="Mobile No" />
      <Link
        label="Warehouse"
        doctype="Warehouse"
        :value="form.warehouse"
        :filters="warehouseFilters"
        @change="(value) => (form.warehouse = value || '')"
      />
      <Link
        label="Item tax template"
        doctype="Item Tax Template"
        :value="form.item_tax_template"
        :filters="{ company, disabled: 0 }"
        @change="(value) => (form.item_tax_template = value || '')"
      />
    </div>

    <div class="mt-4 flex flex-col gap-3">
      <div class="rounded-8 border border-outline-gray-2">
        <div
          :class="ROW_GRID"
          class="border-b border-outline-gray-2 bg-surface-gray-2 py-2 text-sm-medium text-ink-gray-6"
        >
          <span>Item</span>
          <span>Warehouse</span>
          <span class="text-right">Av. Qty</span>
          <span>Qty</span>
          <span class="text-right">Rate</span>
          <span class="text-right">Amount</span>
          <span />
        </div>
        <div
          v-if="!rows.length"
          class="py-6 text-center text-sm text-ink-gray-5"
        >
          No items yet
        </div>
        <div
          v-for="row in rows"
          :key="row.item_code"
          :class="ROW_GRID"
          class="border-b border-outline-gray-1 py-2 text-base text-ink-gray-8 last:border-b-0"
        >
          <span class="flex min-w-0 flex-col">
            <span class="truncate">{{ row.item_name }}</span>
            <span class="truncate text-sm text-ink-gray-5">{{ row.uom }}</span>
          </span>
          <Link
            doctype="Warehouse"
            :value="row.warehouse"
            :filters="warehouseFilters"
            @change="(value) => setRowWarehouse(row, value)"
          />
          <span
            class="text-right tabular-nums"
            :class="
              row.available_qty >= row.qty
                ? 'text-ink-green-7'
                : 'text-ink-red-7'
            "
          >
            {{ row.available_qty }}
          </span>
          <FormControl v-model.number="row.qty" type="number" min="0" />
          <span
            class="text-right tabular-nums"
            :class="{ 'text-ink-red-7': !row.rate }"
          >
            {{ row.rate ? formatAmount(row.rate, currency) : "No price" }}
          </span>
          <span class="text-right tabular-nums">
            {{ formatAmount(row.rate * row.qty, currency) }}
          </span>
          <Button
            variant="ghost"
            :aria-label="`Remove ${row.item_name}`"
            @click="rows.splice(rows.indexOf(row), 1)"
          >
            <span class="lucide-x size-4" aria-hidden="true" />
          </Button>
        </div>
      </div>
      <div v-if="form.warehouse && form.price_list" class="w-1/3">
        <Link
          doctype="Item"
          value=""
          :filters="{ is_sales_item: 1, is_stock_item: 1, disabled: 0 }"
          placeholder="Add item"
          @change="addItem"
        />
      </div>
    </div>

    <div class="flex items-center gap-2">
      <Button class="mr-auto" label="All sales orders" @click="emit('back')">
        <template #prefix><span class="lucide-arrow-left size-4" /></template>
      </Button>
      <span class="text-base-medium text-ink-gray-8">
        Total {{ formatAmount(total, currency) }}
      </span>
      <Button
        variant="solid"
        label="Create order"
        :loading="createOrder.loading"
        :disabled="!canCreate"
        @click="create"
      />
    </div>
  </div>
</template>

<script setup>
import { callMethod, useMethod } from "@/data/api";
import Link from "@/components/controls/Link.vue";
import { serverErrorText, useToast } from "@/composables/useToast";
import { Button, FormControl } from "frappe-ui";
import { computed, onMounted, reactive, ref } from "vue";
import {
  CREATE_SALES_ORDER_METHOD,
  DEFAULT_ITEM_TAX_TEMPLATE_METHOD,
  SALES_ITEMS_METHOD,
  formatAmount,
} from "./receptionApi";

const props = defineProps({
  company: { type: String, required: true },
  defaultPriceList: { type: String, default: "" },
  currency: { type: String, default: "" },
});
const emit = defineEmits(["back", "created"]);

const ROW_GRID =
  "grid grid-cols-[minmax(0,2fr)_minmax(0,1.6fr)_5.5rem_6rem_7rem_7rem_2rem] items-center gap-3 px-3";

const warehouseFilters = computed(() => ({
  company: props.company,
  is_group: 0,
}));
const form = reactive({
  customer: "",
  price_list: props.defaultPriceList,
  patient_name: "",
  mobile: "",
  warehouse: "",
  item_tax_template: "",
});
const rows = ref([]);

onMounted(async () => {
  if (!props.defaultPriceList)
    showError(`Set Default Price List in HMS TZ Setting for ${props.company}`);
  const template = await callMethod(
    DEFAULT_ITEM_TAX_TEMPLATE_METHOD,
    { company: props.company },
    "GET"
  ).catch(() => null);
  if (template && !form.item_tax_template) form.item_tax_template = template;
});

const total = computed(() =>
  rows.value.reduce((sum, row) => sum + row.rate * (row.qty || 0), 0)
);
const canCreate = computed(
  () =>
    form.customer &&
    form.price_list &&
    rows.value.some((row) => row.qty > 0) &&
    rows.value.every((row) => row.rate && row.warehouse)
);

const { showError } = useToast();
const showServerError = (error) => showError(serverErrorText(error));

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

const addItem = async (code) => {
  if (!code || rows.value.some((row) => row.item_code === code)) return;
  const details = await fetchItems([code], form.warehouse);
  if (details[code])
    rows.value.push({
      item_code: code,
      qty: 1,
      warehouse: form.warehouse,
      ...details[code],
    });
};

// Av. Qty belongs to the row's warehouse, so a short item can come from another store.
const setRowWarehouse = async (row, warehouse) => {
  row.warehouse = warehouse || "";
  if (!row.warehouse) return;
  const details = await fetchItems([row.item_code], row.warehouse);
  row.available_qty = details[row.item_code].available_qty;
};

const setPriceList = async (priceList) => {
  form.price_list = priceList || "";
  if (!form.price_list || !rows.value.length) return;
  const details = await fetchItems(
    rows.value.map((row) => row.item_code),
    form.warehouse
  );
  rows.value.forEach((row) => (row.rate = details[row.item_code].rate));
};

const createOrder = useMethod(CREATE_SALES_ORDER_METHOD, {
  method: "POST",
  onSuccess: (order) => emit("created", order.name),
  onError: showServerError,
});
const create = () =>
  createOrder.submit({
    company: props.company,
    customer: form.customer,
    price_list: form.price_list,
    warehouse: form.warehouse || rows.value[0].warehouse,
    patient_name: form.patient_name.trim() || null,
    mobile: form.mobile.trim() || null,
    item_tax_template: form.item_tax_template || null,
    items: rows.value.map(({ item_code, qty, warehouse }) => ({
      item_code,
      qty,
      warehouse,
    })),
  });
</script>
