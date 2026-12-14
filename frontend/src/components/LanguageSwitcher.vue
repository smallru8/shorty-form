<script setup>
import { useI18n } from 'vue-i18n'
import i18n, { LOCALES, setLocale } from '../i18n/index.js'

const { t, locale } = useI18n()
</script>

<template>
  <label class="lang">
    <span class="globe" aria-hidden="true">🌐</span>
    <span class="sr-only">{{ t('common.language') }}</span>
    <select
      :value="locale"
      :aria-label="t('common.language')"
      data-testid="language-switcher"
      @change="setLocale(i18n, $event.target.value)"
    >
      <option v-for="l in LOCALES" :key="l.code" :value="l.code" :lang="l.code">{{ l.label }}</option>
    </select>
  </label>
</template>

<style scoped>
.lang {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 4px 0 10px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 999px;
}
.globe {
  font-size: 15px;
}
select {
  width: auto;
  min-height: 36px;
  padding: 4px 8px 4px 0;
  border: none;
  background: transparent;
  font-size: 15px;
  cursor: pointer;
}
select:focus {
  box-shadow: none;
}
.lang:focus-within {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px var(--primary-ring);
}
</style>
