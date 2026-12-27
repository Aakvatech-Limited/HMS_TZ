<template>
  <SetupLayout ref="layout" :company="company" @select-company="selectCompany">
    <header class="border-b bg-white px-6 py-4">
      <h1 class="text-3xl-semibold text-gray-900">
        Review and create templates
      </h1>
    </header>

    <main class="mx-auto max-w-7xl space-y-6 p-6">
      <p v-if="!company" class="text-base text-gray-600">
        Select a company to review what it can create.
      </p>
      <template v-else>
        <TabButtons v-model="service" :options="tabs" />

        <ErrorMessage v-if="review.error" :message="review.error" />
        <LoadingText v-else-if="!review.data" />

        <template v-else>
          <Alert
            v-if="!review.data.settings_complete"
            theme="blue"
            title="Complete the settings first"
            :description="`Nothing can be created until every settings group of ${company} is complete.`"
          />
          <Alert
            v-else-if="review.data.blocked"
            theme="blue"
            title="Run setup first"
            :description="review.data.blocked"
          />
          <Alert
            v-if="review.data.no_service_units"
            theme="amber"
            title="No service units"
            :description="review.data.no_service_units"
          />
          <Alert
            v-if="review.data.no_items"
            theme="amber"
            title="No NHIF items"
            :description="review.data.no_items"
          />
          <Alert
            v-if="review.data.unclassified"
            theme="blue"
            :title="`NHIF items not reviewed yet: ${review.data.unclassified}`"
            description="Load them to see what each one would create. Nothing is created until you confirm."
          >
            <template #actions>
              <Button
                label="Load NHIF items"
                :loading="isClassifying"
                @click="loadItems"
              />
            </template>
          </Alert>
          <Alert
            v-if="review.data.warning"
            theme="amber"
            title="Check for repeats"
            :description="review.data.warning"
          />

          <section
            v-if="importRun"
            class="rounded-6 border bg-white px-6 py-4 text-base"
          >
            <div class="flex items-center gap-3 text-gray-900">
              <Badge
                :label="importRun.status"
                :theme="RUN_THEMES[importRun.status] || 'gray'"
                variant="subtle"
              />
              <span>Last import: {{ importOutcome.summary }}</span>
            </div>
            <ul class="mt-2 space-y-1 text-sm text-gray-700">
              <li v-for="(message, row) in importOutcome.rowErrors" :key="row">
                Row {{ row }}: {{ message }}
              </li>
            </ul>
          </section>

          <section class="rounded-6 border bg-white">
            <div
              class="flex flex-wrap items-center justify-between gap-3 border-b px-6 py-4"
            >
              <div>
                <h2 class="text-lg-semibold text-gray-900">
                  From {{ review.data.source }}
                </h2>
                <p class="text-sm text-gray-600">
                  {{ review.data.total_count }} rows,
                  {{ review.data.existing_count }} already created
                </p>
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <Dropdown :options="templateOptions">
                  <Button
                    label="Download template"
                    icon-left="lucide-download"
                    icon-right="lucide-chevron-down"
                  />
                </Dropdown>
                <FileUploader
                  :file-types="['.csv', '.xlsx']"
                  private
                  @success="importFile"
                  @failure="(error) => showError(serverErrorText(error))"
                >
                  <template #default="{ openFileSelector, uploading }">
                    <Button
                      :label="
                        service === 'Consultation'
                          ? 'Import items'
                          : 'Import templates'
                      "
                      icon-left="lucide-upload"
                      :loading="uploading || importing || isImporting"
                      :disabled="!canCreate"
                      @click="openFileSelector()"
                    />
                  </template>
                </FileUploader>
                <Button
                  variant="solid"
                  :label="`Create selected (${selected.size})`"
                  :loading="creating || isRunning"
                  :disabled="!canCreate || !selected.size"
                  @click="createSelected"
                />
              </div>
            </div>

            <div
              v-if="run"
              class="flex items-center gap-2 border-b px-6 py-3 text-sm text-gray-700"
            >
              <Badge
                :label="run.status"
                :theme="RUN_THEMES[run.status] || 'gray'"
                variant="subtle"
              />
              <span>Last run: {{ runOutcome.summary }}</span>
            </div>

            <div class="flex flex-wrap items-center gap-3 border-b px-6 py-3">
              <TextInput
                v-model="search"
                class="min-w-48 flex-1"
                placeholder="Search name or code"
              />
              <span class="text-sm text-gray-600">Already created</span>
              <TabButtons
                :model-value="created"
                :options="CREATED_OPTIONS"
                @update:model-value="showCreated"
              />
            </div>
            <div
              v-if="selected.size && bulkColumns.length"
              class="flex flex-wrap items-center gap-x-6 gap-y-3 border-b px-6 py-3"
            >
              <div
                v-for="column in bulkColumns"
                :key="column.key"
                class="flex items-center gap-3"
              >
                <span class="text-sm text-gray-600">
                  {{ column.label }} for the {{ selected.size }} ticked rows
                </span>
                <Select
                  :aria-label="`${column.label} for the ticked rows`"
                  class="min-w-56"
                  :options="review.data.options[column.key]"
                  model-value=""
                  @update:model-value="(v) => setForSelected(column.key, v)"
                />
              </div>
            </div>
            <p v-if="!rows.length" class="px-6 py-8 text-base text-gray-600">
              {{ getEmptyMessage(review.data, created, search) }}
            </p>
            <div v-else class="max-h-[60vh] overflow-auto">
              <table class="w-full text-left text-base">
                <thead
                  class="sticky top-0 border-b bg-white text-sm text-gray-600"
                >
                  <tr>
                    <th class="w-12 px-6 py-3">
                      <Checkbox
                        aria-label="Select all"
                        :model-value="isAllSelected"
                        @update:model-value="selectAll"
                      />
                    </th>
                    <th class="w-96 px-3 py-3 font-medium">Name</th>
                    <th
                      v-for="column in columns"
                      :key="column.key"
                      class="px-3 py-3 font-medium"
                    >
                      {{ column.label }}
                    </th>
                    <th class="px-3 py-3 font-medium">NHIF code</th>
                    <th class="px-6 py-3 font-medium">Already created</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="row in shownRows"
                    :key="row.key"
                    class="border-b last:border-b-0"
                  >
                    <td class="px-6 py-2">
                      <Checkbox
                        :aria-label="`Select ${row.name}`"
                        :disabled="!isSelectable(row)"
                        :model-value="selected.has(row.key)"
                        @update:model-value="(on) => toggle(row.key, on)"
                      />
                    </td>
                    <td class="w-96 min-w-72 px-3 py-2 text-gray-900">
                      <TextInput
                        v-if="isEditable(row)"
                        :aria-label="`Name of ${row.name}`"
                        :model-value="getRowValue(row, edits, 'name')"
                        @update:model-value="(v) => edit(row.key, 'name', v)"
                      />
                      <span v-else>{{ row.name }}</span>
                      <ErrorMessage
                        v-if="rowErrors[row.key]"
                        class="mt-1"
                        :message="rowErrors[row.key]"
                      />
                      <p
                        v-if="!row.exists && row.missing?.length"
                        class="text-sm text-gray-600"
                      >
                        Cannot be created, these tests do not exist:
                        {{ row.missing.join(", ") }}
                      </p>
                      <p
                        v-else-if="!row.exists && row.needs?.length"
                        class="text-sm text-gray-600"
                      >
                        Also creates: {{ row.needs.join(", ") }}
                      </p>
                    </td>
                    <td
                      v-for="column in columns"
                      :key="column.key"
                      class="min-w-44 px-3 py-2 text-gray-700"
                    >
                      <Select
                        v-if="!row.exists && isSelectable(row)"
                        :aria-label="`${column.label} of ${row.name}`"
                        :options="review.data.options[column.key]"
                        :model-value="getRowValue(row, edits, column.key)"
                        @update:model-value="
                          (v) => edit(row.key, column.key, v)
                        "
                      />
                      <span v-else>{{ row[column.key] }}</span>
                    </td>
                    <td class="px-3 py-2 text-gray-700">
                      {{ row.nhif_code }}
                    </td>
                    <td class="px-6 py-2 text-gray-700">
                      {{ row.exists ? "Yes" : "No" }}
                    </td>
                  </tr>
                </tbody>
              </table>
              <div
                v-if="shownRows.length < rows.length"
                class="flex items-center gap-3 border-t px-6 py-3 text-sm text-gray-600"
              >
                <span>
                  Showing {{ shownRows.length }} of {{ rows.length }} rows
                </span>
                <Button label="Show more" @click="limit += PAGE_SIZE" />
              </div>
            </div>
          </section>
        </template>
      </template>
    </main>
  </SetupLayout>
</template>

<script setup>
import SetupLayout from "@/components/setup/SetupLayout.vue";
import { serverErrorText, useToast } from "@/composables/useToast";
import {
  PAGE_SIZE,
  filterRows,
  getBulkColumns,
  getChosenEdits,
  getColumns,
  getEmptyMessage,
  getRowValue,
  getRunOutcome,
  getSelectableKeys,
  getShownRows,
  ignoreStale,
  isSelectable,
  keepSelectable,
  setForRows,
} from "@/data/reviewCreate";
import { SERVICE_SCREENS } from "@/data/setupNavigation";
import { isRunActive } from "@/data/setupRecords";
import {
  Checkbox,
  Dropdown,
  FileUploader,
  Select,
  TabButtons,
  TextInput,
  call,
  createResource,
  frappeRequest,
  usePageMeta,
} from "frappe-ui";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

usePageMeta(() => ({ title: "Review and create templates - HMS TZ" }));

const API = "hms_tz.api.setup_review";
const POLL_MS = 3000;
const CREATED_OPTIONS = ["Yes", "No"].map((value) => ({
  label: value,
  value,
}));
const RUN_THEMES = {
  Queued: "blue",
  Running: "blue",
  Done: "green",
  Failed: "red",
};

const route = useRoute();
const router = useRouter();
const { showSuccess, showError } = useToast();

const tabs = SERVICE_SCREENS.map((screen) => ({
  label: screen.label,
  value: screen.service,
}));
const layout = ref(null);
const company = ref(route.query.company || "");
const service = ref(route.query.service || tabs[0].value);
const search = ref("");
const created = ref("No");
// What the user changed on rows, kept per tab until the company changes.
const editsByService = ref({});
const rowErrors = ref({});
const pinned = ref(new Set());
const selected = ref(new Set());
const creating = ref(false);
const importing = ref(false);
let pollTimer = null;

const review = createResource({
  url: `${API}.get_creation_review`,
  makeParams: () => ({
    company: company.value,
    service: service.value,
    created: created.value,
  }),
  resourceFetcher: ignoreStale(
    frappeRequest,
    (params) =>
      params.company === company.value &&
      params.service === service.value &&
      params.created === created.value
  ),
  auto: Boolean(company.value),
});

const rows = computed(() => filterRows(review.data?.rows || [], search.value));
const limit = ref(PAGE_SIZE);
const shownRows = computed(() =>
  getShownRows(rows.value, pinned.value, limit.value)
);
watch([search, created, service, company], () => (limit.value = PAGE_SIZE));
const isAllSelected = computed(() => {
  const keys = getSelectableKeys(rows.value);
  return keys.length > 0 && keys.every((key) => selected.value.has(key));
});
const run = computed(() => review.data?.run);
const runOutcome = computed(() => getRunOutcome(run.value));
const importRun = computed(() => review.data?.import_run);
const importOutcome = computed(() => getRunOutcome(importRun.value));
const columns = computed(() => getColumns(review.data?.options));
const bulkColumns = computed(() =>
  getBulkColumns(columns.value).filter(
    (column) => review.data.options[column.key].length
  )
);
const edits = computed(() => editsByService.value[service.value] || {});
const isRunning = computed(() => isRunActive(run.value));
const isClassifying = computed(() => isRunActive(review.data?.classify_run));
const isImporting = computed(() => isRunActive(importRun.value));
const canCreate = computed(
  () => review.data?.settings_complete && !review.data?.blocked
);

// The rows change while a job runs; the sidebar gains the new screen once it is done.
watch(
  () => isRunning.value || isClassifying.value || isImporting.value,
  (running) => {
    clearInterval(pollTimer);
    if (running) pollTimer = setInterval(() => review.reload(), POLL_MS);
    else layout.value?.reload();
  }
);
onBeforeUnmount(() => clearInterval(pollTimer));

watch(service, () => {
  router.replace({
    query: { company: company.value, service: service.value },
  });
  reset();
});

// A row that left the list or got created must not stay ticked or marked.
watch(
  () => review.data?.rows,
  (listed) => {
    if (!listed) return;
    selected.value = new Set(keepSelectable(listed, selected.value));
    rowErrors.value = Object.fromEntries(
      keepSelectable(listed, Object.keys(rowErrors.value)).map((key) => [
        key,
        rowErrors.value[key],
      ])
    );
    pinned.value = new Set(keepSelectable(listed, pinned.value));
  }
);

// Once per finished run, so a later reload does not bring back a message the user cleared.
watch(
  () => run.value?.finished_on,
  (finished) => {
    if (!finished) return;
    const failed = runOutcome.value.rowErrors;
    const keys = keepSelectable(review.data.rows, Object.keys(failed));
    for (const key of keys) rowErrors.value[key] = failed[key];
    pinned.value = new Set([...pinned.value, ...keys]);
  }
);

const isEditable = (row) =>
  !row.exists && isSelectable(row) && row.editable !== false;

function edit(key, column, value) {
  editsByService.value = {
    ...editsByService.value,
    [service.value]: {
      ...edits.value,
      [key]: { ...edits.value[key], [column]: value },
    },
  };
  delete rowErrors.value[key];
}

function showCreated(value) {
  created.value = value;
  selected.value = new Set();
  if (company.value) review.reload();
}

function reset() {
  created.value = "No";
  rowErrors.value = {};
  pinned.value = new Set();
  search.value = "";
  selected.value = new Set();
  review.reset();
  if (company.value) review.fetch();
}

function selectCompany(value) {
  company.value = value;
  editsByService.value = {};
  router.replace({ query: { company: value, service: service.value } });
  reset();
}

function toggle(key, on) {
  const keys = new Set(selected.value);
  if (on) keys.add(key);
  else keys.delete(key);
  selected.value = keys;
}

function selectAll(on) {
  const keys = new Set(selected.value);
  for (const key of getSelectableKeys(rows.value)) {
    if (on) keys.add(key);
    else keys.delete(key);
  }
  selected.value = keys;
}

function setForSelected(column, value) {
  const keys = [...selected.value];
  editsByService.value = {
    ...editsByService.value,
    [service.value]: setForRows(edits.value, keys, column, value),
  };
  for (const key of keys) delete rowErrors.value[key];
}

async function createSelected() {
  creating.value = true;
  try {
    const keys = [...selected.value];
    const errors = await call(`${API}.create_services`, {
      company: company.value,
      service: service.value,
      keys,
      edits: getChosenEdits(edits.value, keys),
    });
    rowErrors.value = errors || {};
    pinned.value = new Set(Object.keys(rowErrors.value));
    if (Object.keys(rowErrors.value).length) {
      showError("Nothing was created. Correct the marked rows first.");
      return;
    }
    selected.value = new Set();
    showSuccess("Creation queued");
    await review.reload();
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    creating.value = false;
  }
}

async function loadItems() {
  try {
    await call("hms_tz.api.setup_records.run_screen_action", {
      screen: "nhif_templates",
      company: company.value,
      action: "classify_nhif_codes",
    });
    showSuccess("Loading NHIF items");
    await review.reload();
  } catch (error) {
    showError(serverErrorText(error));
  }
}

const templateOptions = [
  { label: "Column titles only", with_samples: 0 },
  { label: "With sample rows", with_samples: 1 },
].map(({ label, with_samples }) => ({
  label,
  onClick: () => downloadTemplate(with_samples),
}));

function downloadTemplate(withSamples) {
  const query = new URLSearchParams({
    company: company.value,
    service: service.value,
    with_samples: withSamples,
  });
  window.open(
    `/api/method/${API}.download_import_template?${query}`,
    "_blank"
  );
}

async function importFile(file) {
  importing.value = true;
  try {
    await call(`${API}.import_services`, {
      company: company.value,
      service: service.value,
      file_url: file.file_url,
    });
    showSuccess("Import queued");
    await review.reload();
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    importing.value = false;
  }
}
</script>
