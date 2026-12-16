import { defineStore } from "pinia";
import {
  EMPTY_PRACTITIONER_FILTERS,
  matchesPractitioner,
} from "./appointmentFilters";
import { useMethod } from "./api";
import { fetchLatest } from "./latestRequest";

// One request at a time: a new day aborts the load of the day before.
const practitionerList = useMethod(
  "hms_tz.api.practitioner.get_practioner_list"
);

export const usePractitionerStore = defineStore("practitioners", {
  state: () => ({
    practitioners: [],
    // Columns are medical departments when the company books by department.
    byDepartment: false,
    isFetching: false,
    loadError: null,
    filters: { ...EMPTY_PRACTITIONER_FILTERS },
    latestRequest: 0,
  }),

  getters: {
    filteredPractitioners: (state) =>
      state.practitioners.filter((practitioner) =>
        matchesPractitioner(practitioner, state.filters)
      ),
  },

  actions: {
    clearFilters() {
      this.filters = { ...EMPTY_PRACTITIONER_FILTERS };
    },

    fetchPractitioners(company, date) {
      return fetchLatest(
        this,
        () =>
          company
            ? practitionerList.submit({
                company,
                date,
                status: this.filters.practitioner_status,
              })
            : [],
        (data) => {
          this.practitioners = data?.practitioners || data || [];
          this.byDepartment = Boolean(data?.by_department);
        }
      );
    },
  },
});
