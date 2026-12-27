import assert from "node:assert/strict";
import { test } from "node:test";
import {
  canTick,
  canTickAll,
  getTickAllChoice,
  getPendingRows,
  isRowTicked,
} from "../src/data/insurerCodes.js";

const suggested = (name, is_exact) => ({
  name,
  nhif_code: "1",
  suggestion: { jubilee_code: `J-${name}`, is_exact },
});

test("only suggestions of the same name are ticked until the user chooses", () => {
  const records = [suggested("ALP", true), suggested("Albumin", false)];
  assert.deepEqual(getPendingRows(records, {}), {
    ALP: { jubilee_code: "J-ALP" },
  });
  assert.equal(canTick(records[1]), true);
  assert.deepEqual(
    getPendingRows(records, {
      ALP: { choice: false },
      Albumin: { choice: true },
    }),
    { Albumin: { jubilee_code: "J-Albumin" } }
  );
});

test("an edited row ticks itself and saves what changed", () => {
  const record = { name: "Iron", nhif_code: "1", jubilee_code: "J-1" };
  const entry = { draft: { nhif_code: " 2 ", jubilee_code: "" } };
  assert.equal(isRowTicked(record, entry), true);
  assert.deepEqual(getPendingRows([record], { Iron: entry }), {
    Iron: { nhif_code: "2", jubilee_code: "" },
  });
  assert.equal(canTick(record, { draft: { nhif_code: "1" } }), false);
});

test("editing the NHIF code does not accept a close suggestion", () => {
  const entries = { Albumin: { draft: { nhif_code: "2" } } };
  assert.deepEqual(getPendingRows([suggested("Albumin", false)], entries), {
    Albumin: { nhif_code: "2" },
  });
});

test("select all never accepts a close name by itself", () => {
  const exact = suggested("ALP", true);
  const close = suggested("Albumin", false);
  assert.equal(canTickAll(exact), true);
  assert.equal(canTickAll(close), false);
  assert.equal(canTickAll(close, { choice: true }), true);
  const edited = { draft: { nhif_code: "2" } };
  assert.equal(canTickAll(close, edited), true);
  assert.equal(getTickAllChoice(close, edited), undefined);
  assert.equal(getTickAllChoice(exact), true);
});
