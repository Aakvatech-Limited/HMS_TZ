<template>
  <!-- Opens beside the avatar, so releasing the click never lands on an item. -->
  <Dropdown :options="options" side="right" align="end" :offset="8">
    <template #default>
      <button
        type="button"
        class="flex items-center gap-2 rounded-6 px-1.5 py-1 hover:bg-surface-gray-2"
        :title="user.doc?.full_name || session.user"
      >
        <Avatar
          :label="user.doc?.full_name || session.user"
          :image="user.doc?.user_image"
          size="2xl"
        />
        <span class="max-w-40 truncate text-sm-medium text-ink-gray-8">
          {{ user.doc?.full_name || session.user }}
        </span>
      </button>
    </template>
  </Dropdown>
</template>

<script setup>
import { computed } from "vue";
import { Avatar, Dropdown, useDoc } from "frappe-ui";
import { session } from "@/data/session";

const user = useDoc({ doctype: "User", name: session.user });

const options = computed(() => [
  {
    group: user.doc?.full_name || session.user || "",
    options: [
      { label: session.user || "", icon: "lucide-mail", disabled: true },
      {
        label: "Switch to Desk",
        icon: "lucide-app-window",
        onClick: () => (window.location.href = "/app"),
      },
      {
        label: "Logout",
        icon: "lucide-log-out",
        onClick: () => session.logout.submit(),
      },
    ],
  },
]);
</script>
