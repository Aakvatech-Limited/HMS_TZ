<template>
  <Button
    label="Download codes"
    icon-left="lucide-download"
    @click="download"
  />
  <FileUploader
    :file-types="['.xlsx']"
    private
    @success="importFile"
    @failure="(error) => showError(serverErrorText(error))"
  >
    <template #default="{ openFileSelector, uploading }">
      <Button
        label="Import codes"
        icon-left="lucide-upload"
        :loading="uploading || importing"
        :disabled="disabled"
        @click="openFileSelector()"
      />
    </template>
  </FileUploader>
  <Dialog v-model:open="isOpen" title="Import codes" size="2xl">
    <p class="text-base text-gray-900">Codes updated: {{ result.updated }}</p>
    <ul
      v-if="errorRows.length"
      class="mt-3 max-h-96 space-y-1 overflow-auto text-sm text-gray-700"
    >
      <li v-for="error in errorRows" :key="error.row">
        Row {{ error.row }}: {{ error.message }}
      </li>
    </ul>
  </Dialog>
</template>

<script setup>
import { serverErrorText, useToast } from "@/composables/useToast";
import { getCodesDownloadUrl, getImportErrorRows } from "@/data/setupRecords";
import { Dialog, FileUploader, call } from "frappe-ui";
import { computed, ref } from "vue";

/** The company's insurer codes as a file: downloaded, filled in and imported again. */
const props = defineProps({
  company: { type: String, required: true },
  disabled: Boolean,
});
const emit = defineEmits(["imported"]);

const { showError } = useToast();
const isOpen = ref(false);
const importing = ref(false);
const result = ref({ updated: 0, errors: {} });
const errorRows = computed(() => getImportErrorRows(result.value.errors));

function download() {
  window.open(getCodesDownloadUrl(props.company), "_blank");
}

async function importFile(file) {
  importing.value = true;
  try {
    result.value = await call("hms_tz.api.insurer_codes.import_codes", {
      company: props.company,
      file_url: file.file_url,
    });
    isOpen.value = true;
    emit("imported");
  } catch (error) {
    showError(serverErrorText(error));
  } finally {
    importing.value = false;
  }
}
</script>
