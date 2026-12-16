<template>
  <Button
    v-bind="$attrs"
    :label="label"
    icon-left="lucide-credit-card"
    :loading="createInvoice.loading"
    @click.stop="createInvoice.submit({ sales_order: salesOrder })"
  />
  <PaymentDialog
    :show-dialog="Boolean(invoice)"
    :invoice="invoice"
    @update:show-dialog="(show) => !show && (invoice = null)"
    @payment-completed="done"
    @discount-requested="done"
  />
</template>

<script setup>
import { useMethod } from "@/data/api";
import { ref } from "vue";
import { Button } from "frappe-ui";
import PaymentDialog from "@/components/appointments/PaymentDialog.vue";
import { serverErrorText, useToast } from "@/composables/useToast";
import { CREATE_ORDER_INVOICE_METHOD } from "./receptionApi";

defineOptions({ inheritAttrs: false });

const props = defineProps({
  salesOrder: { type: String, required: true },
  currency: { type: String, default: "" },
  label: { type: String, default: "Make Payment" },
});
const emit = defineEmits(["paid"]);

const { showError } = useToast(null);
const invoice = ref(null);

const createInvoice = useMethod(CREATE_ORDER_INVOICE_METHOD, {
  method: "POST",
  onSuccess: (data) => {
    invoice.value = {
      name: data.name,
      patient: data.patient,
      company: data.company,
      amount_to_pay: data.rounded_total || data.grand_total,
      currency: props.currency,
    };
  },
  onError: (error) => showError(serverErrorText(error)),
});

const done = () => {
  invoice.value = null;
  emit("paid");
};
</script>
