<template>
  <div>
    <donate />
  </div>
</template>

<script lang="ts">
import { Component, Vue } from 'vue-property-decorator';

import Donate from '@/views/layout/sidebar/Donate.vue';

// No polls and no games in the sandbox
@Component({
  components: {
    Donate,
  },
})
export default class GeneralSidebar extends Vue {}
</script>
