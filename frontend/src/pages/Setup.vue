<template>
  <SetupLayout ref="layout" :company="company" @select-company="selectCompany">
    <header class="border-b bg-white px-6 py-4">
      <h1 class="text-3xl-semibold text-gray-900">HMS TZ Setting</h1>
    </header>

    <main class="mx-auto max-w-screen-2xl space-y-6 p-6">
      <p v-if="!company" class="text-base text-gray-600">
        Select a company to see its setup.
      </p>
      <ErrorMessage
        v-else-if="fields.error || setup.error"
        :message="fields.error || setup.error"
      />
      <LoadingText v-else-if="!formReady" />

      <template v-else>
        <Alert
          v-if="!setting"
          theme="blue"
          title="Create the HMS TZ Setting first"
          :description="`${company} has no HMS TZ Setting. Fill in the settings below and create it before anything else.`"
        />

        <div class="grid gap-6 xl:grid-cols-[1fr_300px]">
          <section class="rounded-6 border bg-white">
            <Tabs v-model="tabIndex" :tabs="tabs">
              <template #tab-panel="{ tab }">
                <div class="p-6">
                  <FieldMap
                    :sections="getVisibleSections(tab, data, company)"
                    :data="data"
                  />
                </div>
              </template>
            </Tabs>
            <div
              class="sticky bottom-0 z-10 flex justify-end rounded-b-6 border-t bg-white px-6 py-4"
            >
              <Button
                variant="solid"
                :loading="saving"
                :label="setting ? 'Save' : 'Create HMS TZ Setting'"
                @click="save"
              />
            </div>
          </section>

          <aside class="h-fit space-y-6">
            <section class="rounded-6 border bg-white p-6">
              <div class="mb-4 flex items-baseline justify-between">
                <h2 class="text-lg-semibold text-gray-900">Settings</h2>
                <span class="text-sm text-gray-600">
                  {{ completeGroupCount }} of {{ groups.length }} complete
                </span>
              </div>
              <ul class="space-y-3">
                <li v-for="group in groups" :key="group.label">
                  <div class="flex items-center gap-2 text-base text-gray-900">
                    <span
                      class="h-4 w-4 shrink-0"
                      :class="
                        group.missing.length
                          ? 'lucide-alert-circle text-orange-500'
                          : 'lucide-check-circle text-green-600'
                      "
                      aria-hidden="true"
                    />
                    {{ group.label }}
                  </div>
                  <p
                    v-if="group.missing.length"
                    class="ml-6 mt-1 text-sm text-gray-600"
                  >
                    Missing: {{ group.missing.join(", ") }}
                  </p>
                </li>
              </ul>
              <p class="mt-4 text-sm text-gray-600">
                Checked against the saved values.
              </p>
              <p
                v-if="setting && !setup.data.settings_complete"
                class="mt-3 flex items-start gap-2 text-sm text-gray-600"
              >
                <span
                  class="lucide-lock mt-0.5 h-4 w-4 shrink-0"
                  aria-hidden="true"
                />
                Later setup stages stay locked until every settings group is
                complete.
              </p>
            </section>
          </aside>
        </div>
      </template>
    </main>
  </SetupLayout>
</template>

<script setup>
import FieldMap from "@/components/controls/FieldMap.vue";
import SetupLayout from "@/components/setup/SetupLayout.vue";
import { serverErrorText, useToast } from "@/composables/useToast";
import {
  getSettingTabs,
  getVisibleSections,
  toSettingForm,
  toSettingValues,
} from "@/data/setupSettings";
import { Tabs, call, createResource, usePageMeta } from "frappe-ui";
import { computed, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

usePageMeta(() => ({ title: "HMS TZ Setting - HMS TZ" }));

const route = useRoute();
const router = useRouter();
const { showSuccess, showError } = useToast();

const company = ref(route.query.company || "");
const data = reactive({});
const formReady = ref(false);
const saving = ref(false);
const tabIndex = ref(0);
const layout = ref(null);

const fields = createResource({
  url: "hms_tz.api.setup.get_setting_fields",
  auto: true,
});

const setup = createResource({
  url: "hms_tz.api.setup.get_company_setup",
  makeParams: () => ({ company: company.value }),
  auto: Boolean(company.value),
  onSuccess: loadSetting,
});

const setting = computed(() => setup.data?.setting);
const groups = computed(() => setup.data?.groups || []);
const completeGroupCount = computed(
  () => groups.value.filter((group) => !group.missing.length).length
);
const tabs = computed(() =>
  getSettingTabs(fields.data || []).map((tab, index) => ({
    ...tab,
    value: index,
  }))
);

async function loadSetting(result) {
  await fields.promise;
  Object.assign(data, toSettingForm(fields.data, result.values));
  formReady.value = true;
}

function selectCompany(value) {
  company.value = value;
  router.replace({ query: { company: value } });
  formReady.value = false;
  setup.reset();
  setup.fetch();
}

async function save() {
  saving.value = true;
  try {
    await call("hms_tz.api.setup.save_company_setup", {
      company: company.value,
      values: toSettingValues(fields.data, data),
    });
    showSuccess(
      setting.value ? "HMS TZ Setting saved" : "HMS TZ Setting created"
    );
    await setup.reload();
    layout.value.reload();
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    saving.value = false;
  }
}
</script>
