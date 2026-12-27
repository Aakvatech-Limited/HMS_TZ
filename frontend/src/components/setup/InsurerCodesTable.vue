<template>
  <table class="w-auto text-left text-base">
    <thead class="border-b text-sm text-gray-600">
      <tr>
        <th class="w-10 px-4 py-3">
          <Checkbox
            :model-value="isEveryTicked"
            :disabled="disabled || !tickable.length"
            aria-label="Select all rows with a code to save"
            @update:model-value="tickAll"
          />
        </th>
        <th
          v-for="field in fields"
          :key="field.fieldname"
          class="whitespace-nowrap px-4 py-3 font-medium"
        >
          {{ field.label }}
        </th>
      </tr>
    </thead>
    <tbody>
      <tr
        v-for="record in records"
        :key="record.name"
        class="border-b last:border-b-0"
      >
        <td class="w-10 px-4 py-2">
          <Checkbox
            v-if="canTick(record, entries[record.name])"
            :model-value="isRowTicked(record, entries[record.name])"
            :disabled="disabled"
            :aria-label="`Save the codes of ${record.service}`"
            @update:model-value="edits.setChoice(record, $event)"
          />
        </td>
        <td
          v-for="field in fields"
          :key="field.fieldname"
          class="px-4 py-2 text-gray-900"
        >
          <template v-if="field.fieldname === 'service'">
            {{ record.service }}
            <p
              v-if="entries[record.name]?.error"
              class="max-w-md text-sm text-red-600"
              role="alert"
            >
              {{ entries[record.name].error }}
            </p>
          </template>
          <div
            v-else-if="CODE_FIELDS.includes(field.fieldname)"
            class="flex items-center gap-2 whitespace-nowrap"
          >
            <InsurerCodeCell
              :record="record"
              :field="getEditorField(field)"
              :draft="entries[record.name]?.draft"
              :company="company"
              :disabled="
                disabled ||
                (field.fieldname === 'jubilee_code' && jubileeDisabled)
              "
              @edit="edits.setDraft(record, $event)"
            />
            <template v-if="isSuggestionShown(record, field)">
              <Button
                v-if="isLeftOut(record)"
                variant="ghost"
                label="Use"
                tooltip="Not saved until you use it"
                @click="useSuggestion(record)"
              />
              <span
                v-if="record.jubilee_code"
                class="text-gray-500 line-through"
                >{{ record.jubilee_code }}</span
              >
            </template>
          </div>
          <span v-else-if="field.fieldname === 'jubilee_item'">
            {{ getItemName(record) }}
            <span
              v-if="isSuggestionShown(record)"
              :class="
                record.suggestion.is_exact ? 'text-blue-700' : 'text-amber-700'
              "
              >({{
                record.suggestion.is_exact ? "Suggested" : "Close name"
              }})</span
            >
          </span>
          <template v-else>{{ record[field.fieldname] }}</template>
        </td>
      </tr>
    </tbody>
  </table>
</template>

<script setup>
import InsurerCodeCell from "@/components/setup/InsurerCodeCell.vue";
import {
  canTick,
  canTickAll,
  getTickAllChoice,
  isRowTicked,
} from "@/data/insurerCodes";
import { Button, Checkbox } from "frappe-ui";
import { computed } from "vue";

/** Services with their insurer codes, edited in the cells and ticked to be saved. */
const props = defineProps({
  fields: { type: Array, required: true },
  records: { type: Array, required: true },
  // The object useCodeEdits returns.
  edits: { type: Object, required: true },
  company: { type: String, required: true },
  disabled: Boolean,
  jubileeDisabled: Boolean,
  // Without NHIF items the NHIF code is typed instead of picked.
  hasNhifItems: Boolean,
});

const CODE_FIELDS = ["nhif_code", "jubilee_code"];

const entries = computed(() => props.edits.entries.value);
const tickable = computed(() =>
  props.records.filter((record) =>
    canTickAll(record, entries.value[record.name])
  )
);
const isEveryTicked = computed(
  () =>
    tickable.value.length > 0 &&
    tickable.value.every((record) =>
      isRowTicked(record, entries.value[record.name])
    )
);

function getEditorField(field) {
  if (field.fieldname !== "nhif_code" || props.hasNhifItems) return field;
  return { ...field, search_method: null };
}

function tickAll(isTicked) {
  for (const record of tickable.value) {
    const choice =
      isTicked && getTickAllChoice(record, entries.value[record.name]);
    props.edits.setChoice(record, choice);
  }
}

// Shown until the user types or picks another code.
function isSuggestionShown(record, field) {
  if (field && field.fieldname !== "jubilee_code") return false;
  const draft = entries.value[record.name]?.draft;
  return Boolean(record.suggestion) && draft?.jubilee_code === undefined;
}

// A ticked row whose close suggestion was not accepted, such as after an NHIF edit.
function isLeftOut(record) {
  const entry = entries.value[record.name];
  return (
    !record.suggestion.is_exact && !entry?.choice && isRowTicked(record, entry)
  );
}

function useSuggestion(record) {
  const { jubilee_code, jubilee_item } = record.suggestion;
  props.edits.setDraft(record, { jubilee_code, jubilee_item });
}

function getItemName(record) {
  const draft = entries.value[record.name]?.draft;
  if (draft?.jubilee_item !== undefined) return draft.jubilee_item;
  return record.suggestion?.jubilee_item || record.jubilee_item;
}
</script>
