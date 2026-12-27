import assert from "node:assert/strict";
import { describe, test } from "node:test";
import {
  getShownRows,
  ignoreStale,
  filterRows,
  getChosenEdits,
  getBulkColumns,
  getColumns,
  getEmptyMessage,
  keepSelectable,
  setForRows,
  getRowValue,
  getRunOutcome,
  getSelectableKeys,
} from "../src/data/reviewCreate.js";

const rows = [
  {
    key: "a",
    name: "Full Blood Picture",
    nhif_code: "1001",
  },
  { key: "b", name: "Blood Sugar", nhif_code: "1002" },
  { key: "c", name: "Urinalysis", exists: true },
  { key: "d", name: "Electrolytes", missing: ["Na"] },
];

describe("review and create", () => {
  test("search matches every word in the name or code", () => {
    assert.deepEqual(
      filterRows(rows, "blood 1002").map((row) => row.key),
      ["b"]
    );
    assert.equal(filterRows(rows, "").length, 4);
  });

  test("select all ticks every row that can be created", () => {
    assert.deepEqual(getSelectableKeys(rows), ["a", "b"]);
  });

  test("a typed value shows until the row exists and is sent when chosen", () => {
    const edits = { a: { name: "Own Haemogram" }, b: { name: "" } };
    assert.equal(getRowValue(rows[0], edits, "name"), "Own Haemogram");
    assert.equal(getRowValue(rows[1], edits, "name"), "");
    assert.equal(
      getRowValue(rows[2], { c: { name: "x" } }, "name"),
      "Urinalysis"
    );
    assert.deepEqual(getChosenEdits(edits, ["a", "c"]), {
      a: { name: "Own Haemogram" },
    });
  });

  test("only the columns the service offers show", () => {
    assert.deepEqual(getColumns(null || undefined), []);
    assert.deepEqual(
      getColumns({ item_group: [] }).map((column) => column.key),
      ["item_group"]
    );
  });
});

test("one choice fills every ticked row and keeps its other edits", () => {
  const columns = getColumns({
    item_group: ["Laboratory"],
    modality_type: ["X-Ray"],
    service_unit: ["Lab - A"],
  });
  assert.deepEqual(
    getBulkColumns(columns).map((column) => column.key),
    ["item_group", "service_unit"]
  );
  const edits = setForRows(
    { a: { name: "Own" }, c: { name: "Kept" } },
    ["a", "b"],
    "item_group",
    "Laboratory"
  );
  assert.deepEqual(edits, {
    a: { name: "Own", item_group: "Laboratory" },
    b: { item_group: "Laboratory" },
    c: { name: "Kept" },
  });
});

test("only listed rows that can be created stay ticked", () => {
  assert.deepEqual(keepSelectable(rows, new Set(["a", "c", "d", "gone"])), [
    "a",
  ]);
  assert.deepEqual(keepSelectable([], ["a"]), []);
});

test("an empty list says why", () => {
  const all = { total_count: 3, existing_count: 3 };
  const none = { total_count: 3, existing_count: 0 };
  assert.match(getEmptyMessage(all, "No"), /already created/);
  assert.match(getEmptyMessage(all, "No", "x"), /already created/);
  assert.match(getEmptyMessage(none, "No", "x"), /search/);
  assert.equal(getEmptyMessage(none, "Yes"), "Nothing is created yet.");
  assert.equal(
    getEmptyMessage({ total_count: 0, existing_count: 0 }, "No"),
    "Nothing to show."
  );
});

test("a long list draws one page, with problem rows first", () => {
  const list = [{ key: "a" }, { key: "b" }, { key: "c" }];
  assert.deepEqual(
    getShownRows(list, new Set(["c"]), 2).map((r) => r.key),
    ["c", "a"]
  );
});

test("an answer for a tab the user left is dropped", async () => {
  let tab = "old";
  const fetcher = ignoreStale(
    async (options) => options.params.service,
    (params) => params.service === tab
  );
  const old = fetcher({ params: { service: "old" } });
  tab = "new";
  await assert.rejects(old, { name: "AbortError" });
  assert.equal(await fetcher({ params: { service: "new" } }), "new");

  const failing = ignoreStale(
    async () => {
      throw new Error("No permission");
    },
    (params) => params.service === tab
  );
  await assert.rejects(failing({ params: { service: "old" } }), {
    name: "AbortError",
  });
  await assert.rejects(failing({ params: { service: "new" } }), /permission/);
});

test("a run gives its summary and the reason of every failed row", () => {
  const rowErrors = { 3: "No price." };
  assert.deepEqual(
    getRunOutcome({
      result: JSON.stringify({ message: "1 failed", row_errors: rowErrors }),
    }),
    { summary: "1 failed", rowErrors }
  );
  assert.deepEqual(getRunOutcome({ result: "2 created, 0 failed" }), {
    summary: "2 created, 0 failed",
    rowErrors: {},
  });
  assert.equal(
    getRunOutcome({ result: null, error: "Stopped" }).summary,
    "Stopped"
  );
  assert.equal(getRunOutcome(undefined).summary, "");
});
