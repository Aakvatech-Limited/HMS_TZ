<template>
  <Button
    v-bind="$attrs"
    :label="label"
    icon-left="lucide-credit-card"
    @click.stop="open = true"
  />
  <PaymentDialog
    :show-dialog="open"
    :invoice="open ? payment : null"
    @update:show-dialog="open = $event"
    @payment-completed="done"
    @discount-requested="done"
  />
</template>

<script setup>
import { computed, ref } from "vue";
import { Button } from "frappe-ui";
import PaymentDialog from "@/components/appointments/PaymentDialog.vue";

defineOptions({ inheritAttrs: false });

const props = defineProps({
  invoice: { type: Object, required: true },
  currency: { type: String, default: "" },
  label: { type: String, default: "Pay" },
});
const emit = defineEmits(["paid"]);

const open = ref(false);
const payment = computed(() => ({
  name: props.invoice.name,
  patient: props.invoice.patient,
  company: props.invoice.company,
  amount_to_pay: props.invoice.amount_to_pay,
  currency: props.currency,
}));

const done = () => {
  open.value = false;
  emit("paid");
};
</script>
