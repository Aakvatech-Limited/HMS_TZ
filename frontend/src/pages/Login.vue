<template>
  <div class="m-3 flex flex-row items-center justify-center">
    <div
      class="mt-4 w-full max-w-md rounded-8 border border-outline-gray-1 bg-white p-6 shadow"
    >
      <h2 class="mb-4 text-center text-xl-semibold text-ink-gray-9">
        Login to HMS TZ
      </h2>
      <form class="flex w-full flex-col space-y-2" @submit.prevent="submit">
        <FormControl
          v-model="email"
          required
          type="text"
          placeholder="johndoe@email.com"
          label="User ID"
        />
        <FormControl
          v-model="password"
          required
          type="password"
          placeholder="••••••"
          label="Password"
        />
        <Button type="submit" :loading="session.login.loading" variant="solid">
          Login
        </Button>
      </form>
    </div>
  </div>
</template>

<script lang="ts" setup>
import { ref } from "vue";
import { session } from "../data/session";

const email = ref("");
const password = ref("");

function submit() {
  session.login.submit({
    email: email.value,
    password: password.value,
  });
}
</script>
