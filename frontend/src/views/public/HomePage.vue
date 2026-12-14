<script setup>
import { computed, watchEffect } from 'vue'
import { useI18n } from 'vue-i18n'
import LanguageSwitcher from '../../components/LanguageSwitcher.vue'
import { site } from '../../site.js'

const { t } = useI18n()
// SITE_TITLE 有設定就用它，否則依語言顯示預設名稱
const title = computed(() => site.title || t('home.title'))
watchEffect(() => {
  document.title = title.value
})
</script>

<template>
  <main class="home">
    <div class="topbar"><LanguageSwitcher /></div>
    <div class="card">
      <img src="/logo.png" alt="" class="icon" width="54" height="64" />
      <h1 data-testid="site-title">{{ title }}</h1>
    </div>
  </main>
</template>

<style scoped>
.home {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.topbar {
  position: fixed;
  top: 12px;
  right: 16px;
}
.card {
  max-width: 420px;
  width: 100%;
  text-align: center;
}
.icon {
  display: block;
  width: 54px;
  height: 64px;
  margin: 0 auto;
}
h1 {
  margin: 8px 0 0;
  overflow-wrap: anywhere;
}
</style>
