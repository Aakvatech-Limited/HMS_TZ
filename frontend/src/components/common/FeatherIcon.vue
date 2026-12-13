<template>
  <svg
    v-bind="iconAttributes"
    :stroke-width="strokeWidth"
    aria-hidden="true"
    v-html="icon.contents"
  />
</template>

<script setup>
import feather from "feather-icons";
import { computed } from "vue";

// frappe-ui v1 dropped FeatherIcon; pages move to lucide-* classes in their own tasks.
const props = defineProps({
  name: { type: String, required: true },
  strokeWidth: { type: [Number, String], default: 1.5 },
});

const icon = computed(() => feather.icons[props.name] || feather.icons.circle);
const iconAttributes = computed(() => {
  const { class: _class, ...attributes } = icon.value.attrs;
  return attributes;
});
</script>
