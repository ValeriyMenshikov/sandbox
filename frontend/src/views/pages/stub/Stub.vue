<template>
  <div class="stub">
    <h2>Раздел недоступен в учебной среде</h2>
    <p>Песочница эмулирует только аккаунт, форум и профиль пользователя.</p>
  </div>
</template>

<script lang="ts">
import { Component, Vue } from 'vue-property-decorator';

@Component
export default class Stub extends Vue {}
</script>

<style scoped lang="stylus">
.stub
  padding 2em 0
</style>
