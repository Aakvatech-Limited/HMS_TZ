<template>
  <div class="flex flex-col items-center gap-2">
    <canvas
      ref="canvas"
      :width="width"
      :height="height"
      class="w-full max-w-full cursor-crosshair touch-none select-none rounded-6 border border-outline-gray-3 bg-white"
      aria-label="Signature pad"
      @pointerdown="start"
      @pointermove="draw"
      @pointerup="stop"
      @pointercancel="stop"
      @contextmenu.prevent
    />
    <Button
      size="sm"
      variant="ghost"
      icon-left="lucide-eraser"
      label="Clear"
      @click="clear"
    />
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from "vue";
import { Button } from "frappe-ui";

const props = defineProps({
  modelValue: { type: String, default: "" },
  width: { type: Number, default: 500 },
  height: { type: Number, default: 200 },
});
/** Emits the drawing as a PNG data URL, or "" when cleared. */
const emit = defineEmits(["update:modelValue"]);

const LINE_WIDTH = 3;
const canvas = ref(null);
let context = null;
let drawing = false;
let scale = { x: 1, y: 1, left: 0, top: 0 };

const point = (event) => ({
  x: (event.clientX - scale.left) * scale.x,
  y: (event.clientY - scale.top) * scale.y,
});

const start = (event) => {
  canvas.value.setPointerCapture(event.pointerId);
  const rect = canvas.value.getBoundingClientRect();
  scale = {
    x: canvas.value.width / rect.width,
    y: canvas.value.height / rect.height,
    left: rect.left,
    top: rect.top,
  };
  drawing = true;
  const { x, y } = point(event);
  context.beginPath();
  context.arc(x, y, LINE_WIDTH / 2, 0, Math.PI * 2);
  context.fill();
  context.beginPath();
  context.moveTo(x, y);
};

const draw = (event) => {
  if (!drawing) return;
  // Pens report more points than the frame rate; coalesced events keep fast strokes smooth
  const events = event.getCoalescedEvents?.() || [];
  let last;
  for (const each of events.length ? events : [event]) {
    last = point(each);
    context.lineTo(last.x, last.y);
  }
  context.stroke();
  context.beginPath();
  context.moveTo(last.x, last.y);
};

const stop = () => {
  if (!drawing) return;
  drawing = false;
  emit("update:modelValue", canvas.value.toDataURL("image/png"));
};

// Transparent like Frappe's Signature control: the server counts opaque pixels as ink
const wipe = () => {
  context.clearRect(0, 0, canvas.value.width, canvas.value.height);
  context.fillStyle = "#000";
};
const clear = () => {
  wipe();
  emit("update:modelValue", "");
};

// The parent resetting its form must not leave a drawing that is no longer saved
watch(
  () => props.modelValue,
  (value) => !value && context && wipe()
);

onMounted(() => {
  context = canvas.value.getContext("2d");
  context.lineCap = "round";
  context.lineJoin = "round";
  context.lineWidth = LINE_WIDTH;
  context.strokeStyle = "#000";
  clear();
});
</script>
