import { getPendingRows, getRowValues } from "@/data/insurerCodes";
import { computed, reactive } from "vue";

// Unsaved edits by company and record name. Held by the module, so filtering,
// changing company or leaving the screen keeps them; only a page reload loses them.
const store = reactive({});

const hasUnsavedInput = ({ record, draft }) =>
  Object.keys(getRowValues({ ...record, suggestion: null }, { draft }))
    .length > 0;

window.addEventListener("beforeunload", (event) => {
  const entries = Object.values(store).flatMap(Object.values);
  if (entries.some(hasUnsavedInput)) event.preventDefault();
});

/** The insurer code edits of a company's listed records, including those a filter now hides. */
export function useCodeEdits(company, records) {
  const entries = computed(() => store[company.value] || {});
  const rows = computed(() => {
    const listed = new Set(records.value.map((record) => record.name));
    const hidden = Object.values(entries.value)
      .map((entry) => entry.record)
      .filter((record) => !listed.has(record.name));
    return [...records.value, ...hidden];
  });
  const pending = computed(() => getPendingRows(rows.value, entries.value));

  function getEntry(record) {
    store[company.value] ||= {};
    store[company.value][record.name] ||= { record, draft: {} };
    const entry = store[company.value][record.name];
    entry.record = record;
    return entry;
  }

  /** An edited row ticks itself. */
  function setDraft(record, patch) {
    const entry = getEntry(record);
    Object.assign(entry.draft, patch);
    if (entry.choice === false) entry.choice = undefined;
    entry.error = "";
  }

  function setChoice(record, isTicked) {
    getEntry(record).choice = isTicked;
  }

  /** Drop the saved rows; a refused row keeps its input and shows why. */
  function applyResult({ saved, errors }) {
    for (const name of saved) delete store[company.value]?.[name];
    for (const [name, error] of Object.entries(errors)) {
      const record = rows.value.find((row) => row.name === name);
      getEntry(record).error = error;
    }
  }

  return { entries, pending, setDraft, setChoice, applyResult };
}
