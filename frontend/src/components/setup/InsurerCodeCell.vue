<template>
  <span v-if="disabled" class="text-gray-700">{{ value }}</span>

  <TextInput
    v-else-if="isEditing && !field.search_method"
    ref="input"
    class="w-36"
    :aria-label="label"
    :model-value="value"
    @update:model-value="edit({ [field.fieldname]: $event })"
    @blur="isEditing = false"
    @keydown.enter="isEditing = false"
  />

  <Combobox
    v-else-if="isEditing"
    v-model:open="isOpen"
    v-model:query="query"
    trigger="button"
    class="w-44"
    placeholder="Search item"
    empty-text="No item found"
    :filterable="false"
    :options="options"
    :model-value="value || null"
    @update:model-value="pick"
  >
    <template #footer>
      <Button
        v-if="value"
        variant="ghost"
        class="w-full"
        label="Clear code"
        icon-left="lucide-x"
        @click="pick(null)"
      />
    </template>
  </Combobox>

  <button
    v-else
    type="button"
    class="flex h-7 min-w-36 items-center rounded-4 border px-2 text-left text-gray-900 hover:border-gray-400"
    :class="isDraft ? 'border-amber-500' : 'border-gray-200'"
    :aria-label="label"
    @click="start"
    @focus="!field.search_method && start()"
  >
    {{ value }}
  </button>
</template>

<script setup>
import { useMethod, unlessAborted } from "@/data/api";
import { watchDebounced } from "@vueuse/core";
import { Button, Combobox, TextInput } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";

/** One insurer code, edited in place; the editor is only mounted while the cell is being edited. */
const props = defineProps({
  record: { type: Object, required: true },
  field: { type: Object, required: true },
  draft: { type: Object, default: () => ({}) },
  company: { type: String, required: true },
  disabled: Boolean,
});
const emit = defineEmits(["edit"]);

const isEditing = ref(false);
const isOpen = ref(false);
const query = ref("");
const input = ref(null);

const isDraft = computed(
  () => props.draft[props.field.fieldname] !== undefined
);
const isSuggested = computed(
  () =>
    !isDraft.value &&
    props.field.fieldname === "jubilee_code" &&
    Boolean(props.record.suggestion)
);
const value = computed(() => {
  if (isDraft.value) return props.draft[props.field.fieldname];
  if (isSuggested.value) return props.record.suggestion.jubilee_code;
  return props.record[props.field.fieldname] || "";
});
const label = computed(
  () => `${props.field.label} of ${props.record.service}`
);

const search = props.field.search_method
  ? useMethod(props.field.search_method)
  : null;
const options = computed(() => {
  const rows = (search?.data || []).map((row) => ({
    value: row.value,
    label: row.value,
    description: row.description,
  }));
  if (value.value && !rows.some((row) => row.value === value.value)) {
    rows.push({ value: value.value, label: value.value });
  }
  return rows;
});

function find(txt) {
  unlessAborted(
    search.submit({
      txt,
      filters: {
        company: props.company,
        service: props.record.service,
        service_type: props.record.service_type,
      },
    })
  );
}

watchDebounced(query, (txt) => isOpen.value && find(txt), { debounce: 300 });
watch(isOpen, (open) => {
  if (!open) isEditing.value = false;
});

async function start() {
  isEditing.value = true;
  if (search) {
    query.value = "";
    isOpen.value = true;
    find("");
    return;
  }
  await nextTick();
  input.value?.el?.focus();
}

function edit(patch) {
  emit("edit", patch);
}

function pick(code) {
  const item = options.value.find((row) => row.value === code);
  const { fieldname, detail } = props.field;
  edit({
    [fieldname]: code || "",
    ...(detail && { [detail]: item?.description || "" }),
  });
  isOpen.value = false;
}
</script>
