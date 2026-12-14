import { createApp } from 'vue'
import App from './App.vue'
import router from './router.js'
import i18n from './i18n/index.js'
import { loadSiteConfig } from './site.js'
import './styles.css'

// 先取得網站標題（SITE_TITLE）再掛載，避免標題閃爍
loadSiteConfig().finally(() => {
  createApp(App).use(router).use(i18n).mount('#app')
})
