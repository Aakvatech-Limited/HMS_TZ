<template>
  <div v-for="field in props.section.fields" :key="field.name">
    <div
      v-if="field.type != 'Check'"
      class="mb-2 text-base-semibold text-gray-900"
    >
      {{ field.label }}
      <span v-if="field.reqd" class="text-red-500 text-2xl">*</span>
    </div>
    <FormControl
      v-if="field.read_only && field.type !== 'Check'"
      type="text"
      :placeholder="field.placeholder || field.label"
      v-model="data[section.doctype][field.name]"
      :disabled="true"
      variant="outline"
      :class="field.highlight && 'rounded-4 ring-2 ring-orange-400 shadow-md'"
    />
    <Link
      v-else-if="field.search_method"
      class="form-control"
      :value="data[section.doctype][field.name]"
      :doctype="field.options || section.doctype"
      :search-method="field.search_method"
      :filters="field.filters"
      :page-length="SEARCH_PAGE_LENGTH"
      :placeholder="`Search by name or code`"
      @change="(value) => setSearched(field, value)"
      @select="(option) => setDetail(field, option.description)"
    >
      <template #item-label="{ option }">
        <div class="min-w-0">
          <p class="truncate">{{ option.description || option.value }}</p>
          <p v-if="option.description" class="text-xs text-gray-600">
            {{ option.value }}
          </p>
        </div>
      </template>
    </Link>
    <Select
      v-else-if="field.type === 'Select'"
      :options="field.options"
      v-model="data[section.doctype][field.name]"
      :placeholder="field.placeholder || field.label"
    />
    <div
      v-else-if="field.type === 'MultiCheck'"
      class="grid max-h-48 justify-items-start gap-2 overflow-y-auto rounded-4 border p-3"
    >
      <Checkbox
        v-for="option in field.options"
        :key="option"
        :modelValue="getPicked(field).includes(option)"
        :label="option"
        @update:modelValue="(isPicked) => setPicked(field, option, isPicked)"
      />
    </div>
    <Checkbox
      v-else-if="field.type === 'Check'"
      v-model="data[section.doctype][field.name]"
      :label="field.label"
      :disabled="Boolean(field.read_only)"
      :required="field.reqd"
    />
    <Link
      v-else-if="field.type === 'Link'"
      class="form-control"
      :value="data[section.doctype][field.name]"
      :doctype="field.options"
      :filters="field.filters || {}"
      @change="(value) => setLinked(field, value)"
      :placeholder="field.placeholder || field.label"
      :onCreate="field.create"
    />
    <DatePicker
      v-else-if="field.type === 'Date'"
      v-model="data[section.doctype][field.name]"
      :placeholder="field.placeholder || field.label"
    />
    <FormControl
      v-else-if="field.type === 'Time'"
      type="time"
      :placeholder="field.placeholder || field.label"
      v-model="data[section.doctype][field.name]"
    />
    <FormControl
      v-else-if="['Small Text', 'Text', 'Long Text'].includes(field.type)"
      type="textarea"
      :placeholder="field.placeholder || field.label"
      v-model="data[section.doctype][field.name]"
    />
    <FormControl
      v-else-if="field.type === 'Password'"
      type="password"
      :placeholder="field.placeholder || field.label"
      v-model="data[section.doctype][field.name]"
    />
    <FormControl
      v-else-if="['Int', 'Float', 'Currency'].includes(field.type)"
      type="number"
      :placeholder="field.placeholder || field.label"
      v-model="data[section.doctype][field.name]"
    />
    <FormControl
      v-else
      type="text"
      :placeholder="field.placeholder || field.label"
      v-model="data[section.doctype][field.name]"
      :disabled="Boolean(field.read_only)"
    />
  </div>
</template>

<script setup>
import Link from "./Link.vue";

const props = defineProps({
  section: Object,
  data: Object,
});

const SEARCH_PAGE_LENGTH = 20;

// A MultiCheck keeps its picked options as one comma separated value.
function getPicked(field) {
  const value = props.data[props.section.doctype][field.name] || "";
  return value.split(", ").filter(Boolean);
}

function setPicked(field, option, isPicked) {
  const others = getPicked(field).filter((value) => value !== option);
  const picked = isPicked ? [...others, option] : others;
  props.data[props.section.doctype][field.name] = picked.join(", ");
}

// A new DocType makes the value picked from the old one meaningless, as in the desk.
function setLinked(field, value) {
  const doc = props.data[props.section.doctype];
  if (doc[field.name] === value) return;
  doc[field.name] = value;
  for (const other of props.section.fields) {
    if (other.linked_by === field.name) doc[other.name] = "";
  }
}

function setSearched(field, value) {
  props.data[props.section.doctype][field.name] = value;
  if (!value) setDetail(field, "");
}

// The field that names the picked value, such as the item of a code.
function setDetail(field, text) {
  if (field.detail) props.data[props.section.doctype][field.detail] = text;
}
</script>

<style scoped>
:deep(.form-control.prefix select) {
  padding-left: 2rem;
}
</style>
