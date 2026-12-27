import assert from "node:assert/strict";
import { describe, test } from "node:test";
import {
  advanceReplay,
  applyStepProgress,
  getLockReason,
  getRunReport,
  getShownSteps,
  getStepOwner,
  getStepState,
  startReplay,
} from "../src/data/setupRun.js";

const unlocked = {
  setting: "Clinic",
  settings_complete: true,
};

describe("setup run page", () => {
  test("setup is locked until the setting exists and its settings are complete", () => {
    assert.match(getLockReason({}), /HMS TZ Setting/);
    assert.match(
      getLockReason({ ...unlocked, settings_complete: false }),
      /settings page/
    );
    assert.equal(getLockReason(unlocked), "");
  });

  test("a running step shows its progress", () => {
    assert.equal(
      getStepState({ status: "Running", done: 312, total: 480 }),
      "312 of 480"
    );
    assert.equal(
      getStepState({ status: "Running", done: 0, total: 0 }),
      "running"
    );
  });

  test("a done step shows what it holds and what it added", () => {
    assert.equal(
      getStepState({ status: "Done", result: "9 types", added: 2 }),
      "9 types, 2 added"
    );
    assert.equal(
      getStepState({ status: "Done", result: "9 types", added: 0 }),
      "9 types, nothing missing"
    );
    assert.equal(getStepState({ status: "Done" }), "done, nothing missing");
  });

  test("the run report waits until every step is done", () => {
    assert.equal(getRunReport([]), "");
    assert.equal(
      getRunReport([
        { status: "Done", added: 1 },
        { status: "Failed", added: 0 },
      ]),
      ""
    );
  });

  test("the run report says nothing was missing or what was added", () => {
    const steps = [
      { label: "Visit types", status: "Done", added: 0 },
      { label: "Card verifiers", status: "Done", added: 0 },
    ];
    assert.match(getRunReport(steps), /^Nothing missing/);
    steps[1].added = 1;
    assert.equal(
      getRunReport(steps),
      "The last run added 1 missing record: Card verifiers."
    );
    steps[0].added = 2;
    assert.equal(
      getRunReport(steps),
      "The last run added 3 missing records: Visit types, Card verifiers."
    );
  });

  test("other steps show their status", () => {
    assert.equal(getStepState({ status: "Waiting" }), "waiting");
    assert.equal(getStepState({ status: "Failed" }), "failed");
  });
  const run = (...statuses) =>
    statuses.map((status, index) => ({ step: `step_${index}`, status }));
  const shown = (steps, replay) =>
    getShownSteps(steps, replay).map((step) => step.status);

  test("a finished run is revealed one step at a time", () => {
    const steps = run("Done", "Done", "Done");
    let replay = startReplay(0);
    const frames = [];
    while (replay) {
      frames.push(shown(steps, replay));
      replay = advanceReplay(replay, steps, false);
    }
    assert.deepEqual(frames, [
      ["Running"],
      ["Done", "Running"],
      ["Done", "Done", "Running"],
    ]);
    assert.deepEqual(shown(steps, replay), ["Done", "Done", "Done"]);
    assert.equal(steps[0].status, "Done");
  });

  test("the timeline waits on a step the job has not finished", () => {
    const steps = run("Running", "Waiting");
    const replay = advanceReplay(startReplay(0), steps, true);
    assert.deepEqual(shown(steps, replay), ["Running"]);
    assert.deepEqual(shown(run("Waiting"), startReplay(0)), ["Running"]);
  });

  test("a failed step loads, then stops the timeline at its error", () => {
    const steps = run("Done", "Failed", "Waiting");
    let replay = startReplay(1);
    assert.deepEqual(shown(steps, replay), ["Done", "Running"]);
    replay = advanceReplay(replay, steps, false);
    replay = advanceReplay(replay, steps, false);
    assert.deepEqual(shown(steps, replay), ["Done", "Failed"]);
    assert.equal(replay.loading, false);
  });

  test("a step the job never picked up stops loading", () => {
    const replay = advanceReplay(startReplay(0), run("Waiting"), false);
    assert.deepEqual(shown(run("Waiting"), replay), ["Waiting"]);
  });

  test("there is nothing to replay when no step is unfinished", () => {
    assert.equal(startReplay(-1), null);
  });

  test("a live progress message updates only its own step and setting", () => {
    const run = {
      setting: "Clinic",
      steps: [
        { step: "visit_types", status: "Waiting", done: 0, total: 0 },
        { step: "card_verifiers", status: "Waiting", done: 0, total: 0 },
      ],
    };
    applyStepProgress(run, {
      setting: "Clinic",
      step: "visit_types",
      status: "Running",
      done: 4,
      total: 10,
    });
    applyStepProgress(run, {
      setting: "Other",
      step: "card_verifiers",
      status: "Done",
    });
    assert.deepEqual(run.steps[0], {
      step: "visit_types",
      status: "Running",
      done: 4,
      total: 10,
    });
    assert.equal(run.steps[1].status, "Waiting");
  });

  test("a step another app registered shows that app", () => {
    assert.equal(
      getStepOwner({ app: "polyclinic_tz", app_title: "Polyclinic" }),
      "Polyclinic step"
    );
    assert.equal(getStepOwner({ app: "polyclinic_tz" }), "polyclinic_tz step");
    assert.equal(getStepOwner({ app: "hms_tz", app_title: "HMS TZ" }), "");
    assert.equal(getStepOwner({}), "");
  });
});
