<template>
  <div class="w-full h-full">
    <div
      class="flex flex-col items-center p-3 bg-white border-2 border-gray-300 rounded-5 hover:bg-blue-50 transition-colors w-full h-full overflow-hidden shadow-sm"
    >
      <!-- Avatar on top -->
      <div class="mb-1 flex-shrink-0">
        <span
          v-if="practitioner.is_department"
          class="flex h-8 w-8 items-center justify-center rounded-full bg-gray-100 text-gray-800 ring-2 ring-blue-400"
          :title="practitioner.name"
        >
          <span :class="[departmentIcon, 'h-4 w-4']" aria-hidden="true" />
        </span>
        <Avatar
          v-else
          :label="practitioner.avatar"
          :image="practitioner.image"
          size="sm"
          :class="
            practitioner.image
              ? 'ring-2 ring-green-400 !w-8 !h-8'
              : 'ring-2 ring-blue-400 !w-8 !h-8'
          "
        />
      </div>

      <!-- Practitioner Info -->
      <div class="text-center w-full flex-1 min-h-0">
        <h3
          class="text-xs-bold text-gray-900 truncate mb-1 leading-tight"
          :title="practitioner.name"
        >
          {{ practitioner.name }}
        </h3>
        <p
          v-if="!practitioner.is_department"
          class="text-xs-semibold text-gray-700 truncate leading-tight"
          :title="isDisabled ? 'Disabled: appointments are read only' : ''"
        >
          <span v-if="isDisabled" class="text-red-600">Disabled · </span
          >{{ practitioner.department || "General" }}
        </p>
        <!-- <p class="text-xs-semibold text-gray-700 truncate leading-tight">
          {{ practitioner.billing_item }}
        </p> -->
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from "vue";
import { Avatar, Badge } from "frappe-ui";

const props = defineProps({
  practitioner: {
    type: Object,
    required: true,
  },
});

// The Medical Department icon; the build safelists every option of the field.
const departmentIcon = computed(
  () => `lucide-${props.practitioner.icon || "stethoscope"}`
);
const isDisabled = computed(() => props.practitioner.status === "Disabled");
</script>
