<template>
  <SetupLayout ref="layout" :company="company" @select-company="selectCompany">
    <header class="border-b bg-white px-6 py-4">
      <h1 class="text-3xl-semibold text-gray-900">{{ title }}</h1>
    </header>

    <main class="mx-auto max-w-screen-2xl space-y-6 p-6">
      <ErrorMessage v-if="screen.error" :message="screen.error" />
      <LoadingText v-else-if="!screen.data" />
      <p v-else-if="!company" class="text-base text-gray-600">
        Select a company to see its {{ screen.data.plural_label }}.
      </p>
      <ErrorMessage v-else-if="records.error" :message="records.error" />
      <LoadingText v-else-if="!records.data" />

      <template v-else>
        <Alert
          v-if="records.data.notice"
          theme="amber"
          :title="records.data.notice"
        />

        <Alert
          v-if="!records.data.settings_complete"
          theme="blue"
          title="Complete the settings first"
          :description="`${title} can be added once every settings group of ${company} is complete on the setup page.`"
        />

        <Alert
          v-if="records.data.unlisted_count"
          theme="amber"
          :title="`Jubilee codes not listed in the Jubilee items: ${records.data.unlisted_count}`"
          description="The old codes stay on their services until you change them. Tick a suggested code and update, or click the code to search for its item."
        />

        <section
          v-if="importResult"
          class="rounded-6 border bg-white px-6 py-4 text-base"
        >
          <div class="flex items-center justify-between">
            <p class="text-gray-900">
              Import: {{ importResult.added }} added,
              {{ importResult.changed }} changed,
              {{ importResult.errors.length }} not imported
            </p>
            <Button
              variant="ghost"
              icon="lucide-x"
              label="Close"
              @click="importResult = null"
            />
          </div>
          <ul
            v-if="importResult.errors.length"
            class="mt-3 space-y-1 text-sm text-gray-700"
          >
            <li v-for="error in importResult.errors" :key="error.row">
              Row {{ error.row }}: {{ error.message }}
            </li>
          </ul>
        </section>

        <section class="rounded-6 border bg-white">
          <div class="flex items-center justify-between border-b px-6 py-4">
            <h2 class="text-lg-semibold text-gray-900">
              {{
                getCountText(
                  records.data.records.length,
                  screen.data,
                  records.data.has_more
                )
              }}
              <span
                v-if="records.data.unlinked_count"
                class="text-sm font-normal text-orange-600"
              >
                · {{ records.data.unlinked_count }} without an insurer code
              </span>
              <span
                v-if="records.data.missing_count"
                class="text-sm font-normal text-orange-600"
              >
                · {{ records.data.missing_count }} without a service unit
              </span>
            </h2>
            <div class="flex flex-wrap items-center gap-2">
              <Dropdown
                v-for="group in records.data.action_groups"
                :key="group.label"
                :options="getActionOptions(group, actionRuns, runAction)"
              >
                <Button
                  :label="group.label"
                  icon-left="lucide-list"
                  icon-right="lucide-chevron-down"
                  :loading="isGroupRunning(group, actionRuns)"
                />
              </Dropdown>
              <InsurerCodeFiles
                v-if="screen.data.proposes_codes"
                :company="company"
                :disabled="!records.data.settings_complete"
                @imported="reloadWithSidebar"
              />
              <SaveCodes
                v-if="screen.data.proposes_codes"
                :company="company"
                :rows="codeEdits.pending.value"
                :disabled="!records.data.settings_complete"
                @saving="savingCodes = $event"
                @saved="onCodesSaved"
              />
              <Button
                v-if="screen.data.assigns_service_unit"
                label="Assign service unit"
                icon-left="lucide-map-pin"
                :disabled="!records.data.settings_complete"
                @click="openAssign"
              />
              <template v-if="screen.data.has_add_actions">
                <template v-if="screen.data.has_import">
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
                        label="Import"
                        icon-left="lucide-upload"
                        :loading="uploading || importing"
                        :disabled="!records.data.settings_complete"
                        @click="openFileSelector()"
                      />
                    </template>
                  </FileUploader>
                </template>
                <Button
                  variant="solid"
                  :label="`Add ${screen.data.label}`"
                  icon-left="lucide-plus"
                  :disabled="!records.data.settings_complete"
                  @click="openRecord()"
                />
              </template>
            </div>
          </div>
          <div v-if="filterSections.length" class="border-b px-6 py-4">
            <FieldMap :sections="filterSections" :data="filterData" />
          </div>
          <p
            v-if="hiddenCount"
            class="border-b px-6 py-2 text-sm text-gray-600"
          >
            Unsaved rows not listed here: {{ hiddenCount }}. Update saves them
            too.
          </p>
          <p
            v-if="!records.data.records.length"
            class="px-6 py-8 text-base text-gray-600"
          >
            No {{ screen.data.plural_label }} yet.
          </p>
          <div v-else-if="screen.data.proposes_codes" class="overflow-x-auto">
            <InsurerCodesTable
              :fields="screen.data.fields"
              :records="records.data.records"
              :edits="codeEdits"
              :company="company"
              :disabled="!records.data.settings_complete || savingCodes"
              :jubilee-disabled="Boolean(records.data.notice)"
              :has-nhif-items="records.data.has_nhif_items"
            />
          </div>
          <div v-else class="overflow-x-auto">
            <table class="w-full text-left text-base">
              <thead class="border-b text-sm text-gray-600">
                <tr>
                  <th
                    v-for="field in listFields"
                    :key="field.fieldname"
                    class="whitespace-nowrap px-6 py-3 font-medium"
                  >
                    {{ field.label }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="record in records.data.records"
                  :key="record.name"
                  class="cursor-pointer border-b last:border-b-0 hover:bg-gray-50"
                  :class="{
                    'pointer-events-none':
                      !records.data.settings_complete &&
                      !screen.data.is_read_only,
                  }"
                  @click="openRecord(record)"
                >
                  <td
                    v-for="field in listFields"
                    :key="field.fieldname"
                    class="px-6 py-3 text-gray-900"
                  >
                    <template v-if="field.fieldtype === 'Check'">
                      {{ record[field.fieldname] ? "Yes" : "" }}
                    </template>
                    <template v-else>{{ record[field.fieldname] }}</template>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section v-if="runRows.length" class="rounded-6 border bg-white">
          <h2 class="border-b px-6 py-4 text-lg-semibold text-gray-900">
            Last runs
          </h2>
          <div class="overflow-x-auto">
            <table class="w-full text-left text-base">
              <thead class="border-b text-sm text-gray-600">
                <tr>
                  <th class="px-6 py-3 font-medium">Action</th>
                  <th class="px-6 py-3 font-medium">Status</th>
                  <th class="px-6 py-3 font-medium">Started</th>
                  <th class="px-6 py-3 font-medium">Finished</th>
                  <th class="px-6 py-3 font-medium">Result</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in runRows"
                  :key="row.key"
                  class="border-b last:border-b-0"
                >
                  <td class="px-6 py-3 text-gray-900">{{ row.label }}</td>
                  <td class="px-6 py-3">
                    <Badge
                      :label="row.run?.status || 'Not run yet'"
                      :theme="RUN_THEMES[row.run?.status] || 'gray'"
                      variant="subtle"
                    />
                  </td>
                  <td class="whitespace-nowrap px-6 py-3 text-gray-700">
                    {{ row.run?.started_on || "" }}
                  </td>
                  <td class="whitespace-nowrap px-6 py-3 text-gray-700">
                    {{ row.run?.finished_on || "" }}
                  </td>
                  <td class="px-6 py-3 text-gray-700">
                    <template v-if="row.run?.status === 'Failed'">
                      {{ row.run.error }}
                      <a
                        v-if="row.run.error_log"
                        class="underline"
                        :href="`/desk/error-log/${row.run.error_log}`"
                        target="_blank"
                        >Error Log</a
                      >
                    </template>
                    <template v-else>{{ row.run?.result || "" }}</template>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </main>

    <Dialog
      v-if="screen.data?.assigns_service_unit"
      v-model:open="assignOpen"
      title="Assign service unit"
      :actions="assignActions"
    >
      <p class="mb-4 text-base text-gray-700">
        Every one of the {{ screen.data.plural_label }} matching the current
        filters that has no service unit for {{ company }} gets this one. Those
        already set stay as they are.
      </p>
      <FieldMap :sections="assignSections" :data="assignment" />
    </Dialog>

    <Dialog
      v-if="screen.data"
      v-model:open="dialogOpen"
      :title="getDialogTitle(screen.data, editing)"
      :size="screen.data.has_child_rows ? '5xl' : '2xl'"
      :actions="dialogActions"
    >
      <FieldMap :sections="dialogSections" :data="data" />
      <section v-if="screen.data.has_child_rows" class="mt-6 space-y-3">
        <p class="text-base-semibold text-gray-900">
          {{ childRows.rows.length }} of {{ childRows.total }} rows
        </p>
        <div class="max-h-96 overflow-auto rounded-4 border">
          <table class="w-full text-left text-sm">
            <thead class="sticky top-0 border-b bg-gray-50 text-gray-600">
              <tr>
                <th
                  v-for="field in childRows.fields"
                  :key="field.fieldname"
                  class="whitespace-nowrap px-3 py-2 font-medium"
                >
                  {{ field.label }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(row, index) in childRows.rows"
                :key="index"
                class="border-b last:border-b-0"
              >
                <td
                  v-for="field in childRows.fields"
                  :key="field.fieldname"
                  class="px-3 py-2 align-top text-gray-900"
                >
                  {{ row[field.fieldname] }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <Button
          v-if="childRows.rows.length < childRows.total"
          label="Show more"
          :loading="loadingChildRows"
          @click="loadChildRows(childRows.rows.length)"
        />
      </section>
    </Dialog>
  </SetupLayout>
</template>

<script setup>
import FieldMap from "@/components/controls/FieldMap.vue";
import InsurerCodeFiles from "@/components/setup/InsurerCodeFiles.vue";
import InsurerCodesTable from "@/components/setup/InsurerCodesTable.vue";
import SaveCodes from "@/components/setup/SaveCodes.vue";
import SetupLayout from "@/components/setup/SetupLayout.vue";
import { useCodeEdits } from "@/composables/useCodeEdits";
import { serverErrorText, useToast } from "@/composables/useToast";
import { SERVICE_SCREENS } from "@/data/setupNavigation";
import {
  capitalize,
  getActionOptions,
  getRunRows,
  getCountText,
  getDialogFields,
  getDialogTitle,
  isGroupRunning,
  isRunActive,
} from "@/data/setupRecords";
import {
  getSettingTabs,
  getVisibleSections,
  toSettingForm,
  toSettingValues,
} from "@/data/setupSettings";
import {
  Dialog,
  Dropdown,
  FileUploader,
  call,
  createResource,
  usePageMeta,
} from "frappe-ui";
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

/** One setup screen of company records, such as "doctors"; the server holds its DocType and fields. */
const props = defineProps({ screen: { type: String, required: true } });

const API = "hms_tz.api.setup_records";

const route = useRoute();
const router = useRouter();
const { showSuccess, showError } = useToast();

const company = ref(route.query.company || "");
const layout = ref(null);
const data = reactive({});
const dialogOpen = ref(false);
const editing = ref(null);
const saving = ref(false);
const importing = ref(false);
const RUN_POLL_MS = 3000;
const RUN_THEMES = {
  Queued: "blue",
  Running: "blue",
  Done: "green",
  Failed: "red",
};
let runPoll = null;
const importResult = ref(null);
const childRows = ref({ fields: [], rows: [], total: 0 });
const loadingChildRows = ref(false);

const filterData = reactive({});
const savingCodes = ref(false);
const assignment = reactive({});
const assignOpen = ref(false);
const assigning = ref(false);

const screen = createResource({
  url: `${API}.get_screen_fields`,
  params: { screen: props.screen },
  auto: true,
  onSuccess: resetFilters,
});

const records = createResource({
  url: `${API}.get_company_records`,
  makeParams: () => ({
    screen: props.screen,
    company: company.value,
    list_filters: filterData[screen.data?.doctype] || {},
  }),
  auto: Boolean(company.value),
});

const listedRecords = computed(() => records.data?.records || []);
const codeEdits = useCodeEdits(company, listedRecords);
const hiddenCount = computed(() => {
  const listed = new Set(listedRecords.value.map((record) => record.name));
  return Object.keys(codeEdits.pending.value).filter(
    (name) => !listed.has(name)
  ).length;
});

async function onCodesSaved(result) {
  codeEdits.applyResult(result);
  await records.reload();
}

const filterSections = computed(() => {
  const doctype = screen.data?.doctype;
  const [tab] = getSettingTabs(screen.data?.list_filters || []);
  if (!tab || !filterData[doctype]) return [];
  return getVisibleSections(tab, filterData, company.value).map((section) => ({
    ...section,
    hideLabel: true,
    hideBorder: true,
  }));
});

// A changed filter, such as a picked coverage plan, lists the matching records.
watch(
  () => JSON.stringify(filterData),
  () => company.value && records.reload()
);

function resetFilters() {
  Object.assign(filterData, toSettingForm(screen.data?.list_filters || []));
}

const assignFields = computed(() =>
  (screen.data?.fields || []).filter((field) =>
    ["service_unit", "is_not_available"].includes(field.fieldname)
  )
);

const assignSections = computed(() => {
  const [tab] = getSettingTabs(assignFields.value);
  if (!tab || !assignment[screen.data.doctype]) return [];
  return getVisibleSections(tab, assignment, company.value).map((section) => ({
    ...section,
    columns: 1,
    hideLabel: true,
  }));
});

const assignActions = computed(() => [
  {
    label: "Cancel",
    variant: "subtle",
    onClick: () => (assignOpen.value = false),
  },
  {
    label: "Assign",
    variant: "solid",
    loading: assigning.value,
    onClick: assignServiceUnit,
  },
]);

function openAssign() {
  Object.assign(assignment, toSettingForm(assignFields.value));
  assignOpen.value = true;
}

async function assignServiceUnit() {
  const doctype = screen.data.doctype;
  const values = toSettingValues(assignFields.value, assignment)[doctype];
  if (!values.service_unit) return showError("Select a service unit");
  assigning.value = true;
  try {
    const count = await call(`${API}.assign_service_unit`, {
      screen: props.screen,
      company: company.value,
      list_filters: filterData[doctype] || {},
      ...values,
    });
    showSuccess(
      `Service unit assigned to ${getCountText(count, screen.data)}`
    );
    assignOpen.value = false;
    await records.reload();
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    assigning.value = false;
  }
}

const actionRuns = computed(() => records.data?.action_runs || {});
const runRows = computed(() =>
  getRunRows(records.data?.action_groups || [], actionRuns.value)
);

// Keep the runs current while one is queued or running; the job writes its status as it goes.
watch(
  () => runRows.value.some((row) => isRunActive(row.run)),
  (isActive) => {
    clearInterval(runPoll);
    if (isActive) runPoll = setInterval(() => records.reload(), RUN_POLL_MS);
  }
);
onBeforeUnmount(() => clearInterval(runPoll));

// A service screen is headed by its menu name.
const title = computed(
  () =>
    SERVICE_SCREENS.find((item) => item.service === route.meta.service)
      ?.label ||
    capitalize(screen.data?.plural_label) ||
    "Setup"
);
usePageMeta(() => ({ title: `${title.value} - HMS TZ` }));

// A password is never read back and a form_only field is never listed, so neither has a list column.
const listFields = computed(() =>
  screen.data.fields.filter(
    (field) => field.fieldtype !== "Password" && !field.form_only
  )
);

const dialogSections = computed(() => {
  const doctype = screen.data?.doctype;
  const fields = getDialogFields(
    screen.data?.fields || [],
    Boolean(editing.value),
    Boolean(screen.data?.is_read_only)
  );
  const [tab] = getSettingTabs(fields);
  if (!tab || !data[doctype]) return [];
  return getVisibleSections(tab, data, company.value).map((section) => ({
    ...section,
    columns: 2,
    hideLabel: true,
  }));
});

const dialogActions = computed(() => [
  {
    label: screen.data?.is_read_only ? "Close" : "Cancel",
    variant: "subtle",
    onClick: () => (dialogOpen.value = false),
  },
  ...(screen.data?.is_read_only ? [] : [saveAction.value]),
]);

const saveAction = computed(() => ({
  label: editing.value ? "Save" : `Add ${screen.data.label}`,
  variant: "solid",
  loading: saving.value,
  onClick: save,
}));

function selectCompany(value) {
  company.value = value;
  router.replace({ query: { company: value } });
  importResult.value = null;
  resetFilters();
  records.reset();
  records.fetch();
}

function reloadWithSidebar() {
  layout.value.reload();
  return records.reload();
}

function openRecord(record) {
  editing.value = record || null;
  const values = record ? { [screen.data.doctype]: record } : {};
  Object.assign(data, toSettingForm(screen.data.fields, values));
  dialogOpen.value = true;
  childRows.value = { fields: [], rows: [], total: 0 };
  if (record && screen.data.has_child_rows) loadChildRows(0);
}

async function loadChildRows(start) {
  loadingChildRows.value = true;
  try {
    const page = await call(`${API}.get_record_child_rows`, {
      screen: props.screen,
      company: company.value,
      name: editing.value.name,
      start,
    });
    childRows.value = {
      ...page,
      rows: [...childRows.value.rows, ...page.rows],
    };
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    loadingChildRows.value = false;
  }
}

async function save() {
  saving.value = true;
  try {
    await call(`${API}.save_company_record`, {
      screen: props.screen,
      company: company.value,
      name: editing.value?.name,
      values: toSettingValues(screen.data.fields, data)[screen.data.doctype],
    });
    const label = capitalize(screen.data.label);
    showSuccess(editing.value ? `${label} saved` : `${label} added`);
    dialogOpen.value = false;
    await reloadWithSidebar();
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    saving.value = false;
  }
}

const templateOptions = computed(() =>
  [
    { label: "Headers only", samples: "0" },
    { label: "With 2 samples", samples: "2" },
    { label: "With 5 samples", samples: "5" },
    { label: `With all ${screen.data?.plural_label}`, samples: "all" },
  ].map(({ label, samples }) => ({
    label,
    onClick: () => downloadTemplate(samples),
  }))
);

function downloadTemplate(samples) {
  const query = new URLSearchParams({
    screen: props.screen,
    company: company.value,
    samples,
  });
  window.open(
    `/api/method/${API}.download_records_template?${query}`,
    "_blank"
  );
}

async function runAction(action) {
  try {
    await call(`${API}.run_screen_action`, {
      screen: props.screen,
      company: company.value,
      action: action.key,
    });
    showSuccess(`${action.label}: queued`);
    await records.reload();
  } catch (error) {
    showError(serverErrorText(error));
  }
}

async function importFile(file) {
  importing.value = true;
  try {
    importResult.value = await call(`${API}.import_company_records`, {
      screen: props.screen,
      company: company.value,
      file_url: file.file_url,
    });
    await reloadWithSidebar();
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    importing.value = false;
  }
}
</script>
