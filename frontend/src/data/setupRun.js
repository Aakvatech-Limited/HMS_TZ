/** Why Start setup is locked, or "" once the settings are complete. */
export const getLockReason = (run) => {
  if (!run.setting)
    return "Create the HMS TZ Setting on the settings page first.";
  if (!run.settings_complete)
    return "Complete every group on the settings page first.";
  return "";
};

const getAddedText = (added) => (added ? `${added} added` : "nothing missing");

/** Right-hand text of a step: its result and what it added, its progress while running, or its status. */
export const getStepState = (step) => {
  if (step.status === "Done") {
    return `${step.result || "done"}, ${getAddedText(step.added)}`;
  }
  if (step.status === "Running") {
    return step.total ? `${step.done} of ${step.total}` : "running";
  }
  return step.status.toLowerCase();
};

/** Health check of the last run once every step is done: what it added, or that nothing was missing. */
export const getRunReport = (steps) => {
  if (!steps.length || steps.some((step) => step.status !== "Done")) return "";
  const added = steps.reduce((sum, step) => sum + (step.added || 0), 0);
  if (!added) return "Nothing missing. Everything is already set up.";
  const names = steps.filter((step) => step.added).map((step) => step.label);
  return `The last run added ${added} missing ${
    added === 1 ? "record" : "records"
  }: ${names.join(", ")}.`;
};

/** Badge text of a step another app registered, for example "Polyclinic step"; "" for HMS TZ steps. */
export const getStepOwner = (step) =>
  step.app && step.app !== "hms_tz"
    ? `${step.app_title || step.app} step`
    : "";

/** A replay of a run from the step at index; the timeline reveals one step at a time. */
export const startReplay = (index) =>
  index < 0 ? null : { index, loading: true };

/** The next frame of a replay: on to the next step once this one is done; null once all are shown. */
export const advanceReplay = (replay, steps, isRunning) => {
  const status = steps[replay.index]?.status;
  if (status === "Done") {
    const index = replay.index + 1;
    return index < steps.length ? startReplay(index) : null;
  }
  const stopped = status === "Failed" || (status === "Waiting" && !isRunning);
  return { index: replay.index, loading: !stopped };
};

/** The steps on the timeline: all of them, or during a replay those reached so far. */
export const getShownSteps = (steps, replay) => {
  if (!replay) return steps;
  const shown = steps.slice(0, replay.index + 1);
  if (replay.loading && shown[replay.index]) {
    shown[replay.index] = { ...shown[replay.index], status: "Running" };
  }
  return shown;
};

/** Apply a live progress message of the setup job to the matching step of this setting. */
export const applyStepProgress = (run, message) => {
  if (!run || message.setting !== run.setting) return;
  const step = run.steps.find((row) => row.step === message.step);
  if (!step) return;
  const { setting, ...values } = message;
  Object.assign(step, values);
};
