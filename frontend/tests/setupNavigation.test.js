import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, test } from "node:test";
import {
  SERVICE_SCREENS,
  SETUP_GROUPS,
  getNavigationGroups,
  getRunLabel,
} from "../src/data/setupNavigation.js";

const navigation = {
  settings_complete: false,
  steps: [
    { document_type: "HMS TZ Setting", completed: 1 },
    { document_type: "Healthcare Practitioner", completed: 1 },
    { document_type: "Lab Test Template", completed: 0 },
  ],
  nhif_templates_to_review: 12,
};

const getScreens = (groups) =>
  Object.fromEntries(
    groups
      .flatMap((group) => group.screens)
      .map((screen) => [screen.label, screen])
  );

describe("setup navigation", () => {
  test("every setup screen route is in one sidebar group", () => {
    const router = readFileSync(
      new URL("../src/router.js", import.meta.url),
      "utf8"
    );
    const setupRoutes = [
      ...router.matchAll(/path: "\/setup[^"]*",\s*name: "(\w+)"/g),
    ]
      .map((match) => match[1])
      .filter((name) => name !== "SetupRun");
    const routes = SETUP_GROUPS.flatMap((group) => group.screens).map(
      (screen) => screen.route
    );
    assert.deepEqual([...routes].sort(), [...setupRoutes].sort());
  });

  test("each route opens a fresh page, so record screens sharing one page reload their own records", () => {
    const app = readFileSync(
      new URL("../src/App.vue", import.meta.url),
      "utf8"
    );
    assert.match(app, /<router-view :key="\$route\.name"/);
  });

  test("a screen is done when its setup step is done", () => {
    const screens = getScreens(getNavigationGroups(navigation));
    assert.equal(screens["Practitioners"].status, "done");
    assert.equal(screens["Service Units"].status, "todo");
    assert.equal(screens["NHIF items"].status, null);
  });

  test("the settings screen is done only when every settings group is complete", () => {
    assert.equal(
      getScreens(getNavigationGroups(navigation))["HMS TZ Setting"].status,
      "todo"
    );
    const complete = { ...navigation, settings_complete: true };
    assert.equal(
      getScreens(getNavigationGroups(complete))["HMS TZ Setting"].status,
      "done"
    );
  });

  test("NHIF templates shows the codes waiting for review", () => {
    const screens = getScreens(getNavigationGroups(navigation));
    assert.equal(screens["NHIF templates"].toReview, 12);
    assert.equal(screens["Practitioners"].toReview, 0);
  });

  test("screens have no status before the navigation loads", () => {
    const screens = getScreens(getNavigationGroups(null));
    assert.equal(screens["Practitioners"].status, null);
  });

  test("a service screen is listed only once its service has a record", () => {
    const before = getScreens(getNavigationGroups(navigation));
    assert.ok(before["Review and create"]);
    assert.equal(before["Labs"], undefined);
    assert.equal(before["Consultations"], undefined);
    const created = { "Lab Test Template": true, Consultation: false };
    const after = getScreens(getNavigationGroups({ ...navigation, created }));
    assert.equal(after["Labs"].status, "done");
    assert.equal(after["Consultations"], undefined);
  });

  test("consultation items come before the templates", () => {
    assert.deepEqual(
      SERVICE_SCREENS.map((screen) => screen.service).slice(0, 2),
      ["Consultation", "Lab Test Template"]
    );
  });

  test("Run setup counts a service step as its green screen does", () => {
    const created = { "Lab Test Template": true };
    assert.equal(
      getRunLabel({ ...navigation, created }),
      "Run setup · 3 of 3 done"
    );
  });

  test("Run setup shows how many setup steps are done", () => {
    assert.equal(getRunLabel(navigation), "Run setup · 2 of 3 done");
    assert.equal(getRunLabel({ steps: [] }), "Run setup");
    assert.equal(getRunLabel(undefined), "Run setup");
  });
});

test("the service screens carry their short names", () => {
  assert.deepEqual(
    SERVICE_SCREENS.map((screen) => screen.label),
    [
      "Consultations",
      "Labs",
      "Radiologies",
      "Procedures",
      "Therapies",
      "Medications",
    ]
  );
});
