<template>
  <section class="space-y-4 rounded-6 border bg-white px-6 py-4">
    <div>
      <h2 class="text-lg-semibold text-gray-900">Catalogue</h2>
      <p class="text-sm text-gray-600">
        Choose where the facility's templates come from and which service
        groups it offers.
      </p>
    </div>
    <div class="max-w-sm">
      <label class="mb-1 block text-sm text-gray-700">Catalogue source</label>
      <Select
        :model-value="catalogue.source"
        :options="sourceOptions"
        :disabled="disabled"
        @update:model-value="(source) => emit('save', { source })"
      />
      <p v-if="catalogue.used_source" class="mt-1 text-sm text-gray-600">
        The catalogue was created from {{ catalogue.used_source }}, so the
        source cannot change.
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
import { Checkbox, Select } from "frappe-ui";
import { computed } from "vue";

const props = defineProps({
  catalogue: { type: Object, required: true },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["save"]);

const sourceOptions = computed(() =>
  props.catalogue.sources.map((source) => ({
    label: source,
    value: source,
    disabled: Boolean(
      props.catalogue.used_source && props.catalogue.used_source !== source
    ),
  }))
);
</script>
