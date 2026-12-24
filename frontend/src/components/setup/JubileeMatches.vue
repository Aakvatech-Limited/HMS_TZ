<template>
  <Button
    label="Review Jubilee matches"
    icon-left="lucide-list-checks"
    :loading="loading"
    :disabled="disabled"
    @click="open"
  />
  <Dialog
    v-model:open="isOpen"
    title="Review Jubilee matches"
    size="5xl"
    :actions="actions"
  >
    <p v-if="!matches.length" class="text-base text-gray-600">
      No service without a Jubilee code has a Jubilee item of the same or a
      close name. Open a service to search for its item.
    </p>
    <template v-else>
      <p class="mb-3 text-base text-gray-700">
        Services with a Jubilee item of the same name are ticked. Those marked
        "Close name" are not: tick each one only if it is the same service.
        <span v-if="total > matches.length">
          Showing {{ matches.length }} of {{ total }}; review again for the
          rest.
        </span>
      </p>
      <div class="max-h-96 overflow-auto rounded-4 border">
        <table class="w-full text-left text-sm">
          <thead class="sticky top-0 border-b bg-gray-50 text-gray-600">
            <tr>
              <th class="w-10 px-3 py-2">
                <Checkbox
                  :model-value="isEverySameNameTicked"
                  :disabled="!sameNames.length"
                  aria-label="Select all same names"
                  @update:model-value="selectSameNames"
                />
              </th>
              <th class="px-3 py-2 font-medium">Service</th>
              <th class="px-3 py-2 font-medium">Jubilee item</th>
              <th class="px-3 py-2 font-medium">Jubilee code</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="match in matches"
              :key="match.name"
              class="border-b last:border-b-0"
            >
              <td class="px-3 py-2">
                <Checkbox
                  :model-value="selected.has(match.name)"
                  :aria-label="`Link ${match.service}`"
                  @update:model-value="select(match.name, $event)"
                />
              </td>
              <td class="px-3 py-2 text-gray-900">{{ match.service }}</td>
              <td class="px-3 py-2 text-gray-900">
                {{ match.jubilee_item }}
                <Badge
                  v-if="!match.is_exact"
                  class="ml-2"
                  label="Close name"
                  theme="orange"
                  variant="subtle"
                />
              </td>
              <td class="px-3 py-2 text-gray-700">{{ match.jubilee_code }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </Dialog>
</template>

<script setup>
import { serverErrorText, useToast } from "@/composables/useToast";
import { getSameNames } from "@/data/setupRecords";
import { Badge, Checkbox, Dialog, call } from "frappe-ui";
import { computed, reactive, ref } from "vue";

/** Jubilee codes proposed by service name; the user confirms them and links them together. */
const props = defineProps({
  company: { type: String, required: true },
  disabled: Boolean,
});
const emit = defineEmits(["linked"]);

const API = "hms_tz.api.setup_records";

const { showSuccess, showError } = useToast();
const isOpen = ref(false);
const loading = ref(false);
const linking = ref(false);
const matches = ref([]);
const total = ref(0);
const selected = reactive(new Set());

const sameNames = computed(() => getSameNames(matches.value));
const isEverySameNameTicked = computed(
  () =>
    sameNames.value.length > 0 &&
    sameNames.value.every((name) => selected.has(name))
);

const actions = computed(() => [
  {
    label: "Cancel",
    variant: "subtle",
    onClick: () => (isOpen.value = false),
  },
  {
    label: `Link ${selected.size} codes`,
    variant: "solid",
    loading: linking.value,
    disabled: !selected.size,
    onClick: link,
  },
]);

async function open() {
  loading.value = true;
  try {
    const result = await call(`${API}.get_code_matches`, {
      company: props.company,
    });
    matches.value = result.matches;
    total.value = result.total;
    selectSameNames(true);
    isOpen.value = true;
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    loading.value = false;
  }
}

function select(name, isSelected) {
  if (isSelected) selected.add(name);
  else selected.delete(name);
}

// Unticking clears everything, including close names ticked by hand.
function selectSameNames(isSelected) {
  selected.clear();
  if (isSelected) sameNames.value.forEach((name) => selected.add(name));
}

async function link() {
  linking.value = true;
  try {
    const accepted = matches.value.filter((match) => selected.has(match.name));
    const result = await call(`${API}.link_code_matches`, {
      company: props.company,
      codes: Object.fromEntries(
        accepted.map((match) => [match.name, match.jubilee_code])
      ),
    });
    showSuccess(`${result.linked} Jubilee codes linked`);
    const [first] = result.errors;
    if (first) {
      showError(
        `${result.errors.length} not linked. ${first.service}: ${first.message}`
      );
    }
    isOpen.value = false;
    emit("linked");
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    linking.value = false;
  }
}
</script>
