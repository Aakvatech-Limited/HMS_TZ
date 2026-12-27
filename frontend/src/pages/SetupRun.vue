<template>
  <SetupLayout ref="layout" :company="company" @select-company="selectCompany">
    <header class="border-b bg-white px-6 py-4">
      <h1 class="text-3xl-semibold text-gray-900">Run setup</h1>
    </header>

    <main class="mx-auto max-w-5xl space-y-6 p-6">
      <p v-if="!company" class="text-base text-gray-600">
        Select a company to run its setup.
      </p>
      <ErrorMessage v-else-if="run.error" :message="run.error" />
      <LoadingText v-else-if="!run.data" />

      <template v-else>
        <section
          class="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-6 border bg-white px-6 py-4 text-base text-gray-900"
        >
          <span
            v-for="item in banner"
            :key="item.label"
            class="flex items-center gap-2"
          >
            <span
              class="h-4 w-4 shrink-0"
              :class="
                item.ok
                  ? 'lucide-check-circle text-green-600'
                  : 'lucide-alert-circle text-orange-500'
              "
              aria-hidden="true"
            />
            {{ item.label }}
          </span>
        </section>

        <Alert
          v-if="lockReason"
          theme="blue"
          title="Setup is locked"
          :description="lockReason"
        />

        <section class="rounded-6 border bg-white">
          <div
            class="flex flex-wrap items-center justify-between gap-4 border-b px-6 py-4"
          >
            <div>
              <h2 class="text-lg-semibold text-gray-900">
                Setting up {{ company }}
              </h2>
              <p class="text-sm text-gray-600">
                {{ doneCount }} of {{ steps.length }} steps done
              </p>
            </div>
            <Button
              variant="solid"
              label="Start setup"
              icon-left="lucide-play"
              :loading="isBusy"
              :disabled="Boolean(lockReason) || !steps.length"
              @click="start()"
            />
          </div>

          <p v-if="!steps.length" class="px-6 py-8 text-base text-gray-600">
            No setup steps are installed yet.
          </p>

          <ol v-else class="px-6 py-4">
            <li
              v-for="(step, index) in shownSteps"
              :key="step.step"
              class="relative flex gap-3 pb-5 last:pb-0"
            >
              <span
                v-if="index < shownSteps.length - 1"
                class="absolute -bottom-1 left-[7.5px] top-5 w-px"
                :class="
                  step.status === 'Done' ? 'bg-green-600' : 'bg-gray-300'
                "
                aria-hidden="true"
              />
              <span
                class="flex h-5 w-4 shrink-0 items-center justify-center"
                aria-hidden="true"
              >
                <LoadingIndicator
                  v-if="step.status === 'Running'"
                  class="h-3.5 w-3.5 text-gray-600"
                />
                <span
                  v-else
                  class="h-2 w-2 rounded-full"
                  :class="DOT_COLOURS[step.status]"
                />
              </span>
              <div class="min-w-0 flex-1">
                <div class="flex items-center justify-between gap-4">
                  <div class="flex items-center gap-3 text-base text-gray-900">
                    {{ step.label }}
                    <Badge
                      v-if="getStepOwner(step)"
                      :label="getStepOwner(step)"
                      theme="blue"
                      variant="subtle"
                    />
                  </div>
                  <span class="text-sm text-gray-600">{{
                    getStepState(step)
                  }}</span>
                </div>
                <div
                  v-if="step.status === 'Failed'"
                  class="mt-2 flex flex-wrap items-center justify-between gap-3"
                >
                  <p class="text-sm text-red-600">{{ step.error }}</p>
                  <Button
                    label="Try again"
                    icon-left="lucide-refresh-cw"
                    :disabled="isBusy"
                    @click="start(step.step)"
                  />
                </div>
              </div>
            </li>
          </ol>

          <div
            v-if="runReport"
            class="space-y-1 border-t px-6 py-4 text-base text-gray-900"
          >
            <p>{{ runReport }}</p>
            <p>
              Next: download insurer prices and coverage from the Insurance
              page, then create the templates and consultation items on
              <router-link
                class="underline"
                :to="{ name: 'ReviewCreate', query: { company } }"
                >Review and create templates</router-link
              >.
            </p>
          </div>
        </section>
      </template>
    </main>
  </SetupLayout>
</template>

<script setup>
import SetupLayout from "@/components/setup/SetupLayout.vue";
import { serverErrorText, useToast } from "@/composables/useToast";
import {
  advanceReplay,
  applyStepProgress,
  getLockReason,
  getRunReport,
  getShownSteps,
  getStepOwner,
  getStepState,
  startReplay,
} from "@/data/setupRun";
import { useSocket } from "@/socket";
import {
  LoadingIndicator,
  call,
  createResource,
  usePageMeta,
} from "frappe-ui";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

usePageMeta(() => ({ title: "Run setup - HMS TZ" }));

const DOT_COLOURS = {
  Waiting: "bg-gray-400",
  Done: "bg-green-600",
  Failed: "bg-red-600",
};
const POLL_MS = 2000;
// The least time each step stays on screen, however fast the job is.
const STEP_MS = 700;

const route = useRoute();
const router = useRouter();
const { showError } = useToast();

const company = ref(route.query.company || "");
const starting = ref(false);
const replay = ref(null);
const layout = ref(null);
let pollTimer = null;
let replayTimer = null;

const run = createResource({
  url: "hms_tz.api.setup_run.get_setup_run",
  makeParams: () => ({ company: company.value }),
  auto: Boolean(company.value),
});

const steps = computed(() => run.data?.steps || []);
const shownSteps = computed(() => getShownSteps(steps.value, replay.value));
const doneCount = computed(
  () => shownSteps.value.filter((step) => step.status === "Done").length
);
const runReport = computed(() => getRunReport(shownSteps.value));
const isBusy = computed(
  () =>
    starting.value ||
    Boolean(run.data?.is_running) ||
    Boolean(replay.value?.loading)
);
const lockReason = computed(() => getLockReason(run.data));

const banner = computed(() => {
  const records = run.data.standard_records;
  return [
    {
      ok: run.data.settings_complete,
      label: run.data.settings_complete
        ? "Settings complete"
        : "Settings incomplete",
    },
    {
      ok: true,
      label:
        `Standard records from HMS TZ: ${records.insurers} insurers, ${records.plans} plans, ` +
        `${records.schedules} schedules, ${records.room_types} room types`,
    },
  ];
});

watch(
  () => run.data?.is_running,
  (isRunning, wasRunning) => {
    clearInterval(pollTimer);
    // The sidebar counts the finished steps.
    if (wasRunning && !isRunning) layout.value?.reload();
    if (!isRunning) return;
    pollTimer = setInterval(() => run.reload(), POLL_MS);
    // A run already going when the page opens: replay from its first unfinished step.
    replay.value ||= startReplay(
      steps.value.findIndex((step) => step.status !== "Done")
    );
  }
);
watch(
  () => Boolean(replay.value) && !starting.value,
  (isReplaying) => {
    clearInterval(replayTimer);
    if (!isReplaying) return;
    replayTimer = setInterval(() => {
      replay.value = advanceReplay(
        replay.value,
        steps.value,
        run.data?.is_running
      );
    }, STEP_MS);
  }
);
// Live step progress from the setup job; polling above is the fallback without a socket.
const socket = useSocket();
const onProgress = (message) => applyStepProgress(run.data, message);
onMounted(() => socket?.on("hms_tz_setup_progress", onProgress));
onBeforeUnmount(() => {
  clearInterval(pollTimer);
  clearInterval(replayTimer);
  socket?.off("hms_tz_setup_progress", onProgress);
});

function selectCompany(value) {
  company.value = value;
  replay.value = null;
  router.replace({ query: { company: value } });
  run.reset();
  run.fetch();
}

async function start(fromStep = null) {
  starting.value = true;
  replay.value = startReplay(
    fromStep ? steps.value.findIndex((step) => step.step === fromStep) : 0
  );
  try {
    await call("hms_tz.api.setup_run.start_company_setup", {
      company: company.value,
      from_step: fromStep,
    });
    await run.reload();
  } catch (error) {
    replay.value = null;
    showError(serverErrorText(error));
  } finally {
    starting.value = false;
  }
}
</script>
