<template>
  <Button
    variant="solid"
    :label="`Update ${count} ${count === 1 ? 'code' : 'codes'}`"
    icon-left="lucide-check"
    :loading="saving"
    :disabled="disabled || !count"
    @click="save"
  />
</template>

<script setup>
import { serverErrorText, useToast } from "@/composables/useToast";
import { call } from "frappe-ui";
import { computed, ref } from "vue";

/** Saves the codes of the ticked rows. */
const props = defineProps({
  company: { type: String, required: true },
  rows: { type: Object, required: true },
  disabled: Boolean,
});
const emit = defineEmits(["saving", "saved"]);

const { showSuccess, showError } = useToast();
const saving = ref(false);
const count = computed(
  () => Object.values(props.rows).flatMap(Object.keys).length
);

async function save() {
  saving.value = true;
  emit("saving", true);
  try {
    const result = await call("hms_tz.api.insurer_codes.save_codes", {
      company: props.company,
      rows: props.rows,
    });
    const refused = Object.keys(result.errors).length;
    showSuccess(`Codes saved for ${result.saved.length} services`);
    if (refused) showError(`${refused} not saved; see the marked rows`);
    emit("saved", result);
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    saving.value = false;
    emit("saving", false);
  }
}
</script>
