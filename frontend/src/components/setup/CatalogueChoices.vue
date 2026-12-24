<template>
  <section class="space-y-4 rounded-6 border bg-white px-6 py-4">
    <div>
      <h2 class="text-lg-semibold text-gray-900">Catalogue</h2>
      <p class="text-sm text-gray-600">
        Choose the service groups the facility offers.
        {{
          catalogue.nhif_enabled
            ? "NHIF is on, so the templates are built from the NHIF items."
            : "NHIF is off, so the templates come from the starter catalogue."
        }}
      </p>
    </div>
    <div class="flex flex-wrap gap-x-6 gap-y-2">
      <Checkbox
        v-for="group in catalogue.groups"
        :key="group.fieldname"
        :label="group.label"
        :model-value="Boolean(group.offered)"
        :disabled="disabled"
        @update:model-value="
          (offered) => emit('save', { offers: { [group.fieldname]: offered } })
        "
      />
    </div>
  </section>
</template>

<script setup>
import { Checkbox } from "frappe-ui";

defineProps({
  catalogue: { type: Object, required: true },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["save"]);
</script>
