<template>
  <div>
    <fora />
  </div>
</template>

<script lang="ts">
import { Component, Vue } from 'vue-property-decorator';

import Fora from './menu/Fora.vue';

// The sandbox has no games: their menu blocks are gone, the routes show a stub
@Component({
  components: {
    Fora,
  },
})
export default class GeneralMenu extends Vue {}
</script>
