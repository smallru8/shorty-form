<script setup>
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ROLE_LABELS, adminApi, auth } from '../../api.js'
import { site } from '../../site.js'

const router = useRouter()

// 角色可能已被管理員變更，進入後台時以伺服器為準
onMounted(() => {
  adminApi.me().catch(() => {})
})

function logout() {
  adminApi.logout()
  router.replace('/admin/login')
}
</script>

<template>
  <div class="admin">
    <header class="topbar">
      <RouterLink to="/admin" class="brand" :title="site.title || '問卷後台'">
        <img src="/logo.png" alt="" class="brand-logo" width="27" height="32" />
        <span class="brand-text">{{ site.title || '問卷後台' }}</span>
      </RouterLink>
      <nav class="nav">
        <RouterLink to="/admin" class="nav-link" :class="{ active: !$route.path.startsWith('/admin/users') && !$route.path.startsWith('/admin/account') }">問卷</RouterLink>
        <RouterLink v-if="auth.isAdmin" to="/admin/users" class="nav-link" active-class="active" data-testid="nav-users">帳號管理</RouterLink>
      </nav>
      <span class="spacer"></span>
      <RouterLink to="/admin/account" class="user small" title="我的帳號" data-testid="nav-account">
        {{ auth.username }}<span class="role">{{ ROLE_LABELS[auth.role] || auth.role }}</span>
      </RouterLink>
      <button class="btn btn-sm" @click="logout">登出</button>
    </header>
    <main class="content">
      <RouterView />
    </main>
  </div>
</template>

<style scoped>
.topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 20px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}
.brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  max-width: 40vw;
  white-space: nowrap;
  font-weight: 700;
  font-size: 17px;
  color: var(--text);
  text-decoration: none;
}
.brand-logo {
  flex-shrink: 0;
  width: 27px;
  height: 32px;
}
.brand-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
.spacer {
  flex: 1;
}
.nav {
  display: flex;
  gap: 4px;
  margin-left: 8px;
}
.nav-link {
  padding: 6px 10px;
  border-radius: 6px;
  color: var(--muted);
  text-decoration: none;
  font-size: 14px;
}
.nav-link:hover {
  background: var(--primary-soft);
  color: var(--primary);
}
.nav-link.active {
  color: var(--primary);
  font-weight: 600;
  background: var(--primary-soft);
}
.role {
  margin-left: 6px;
  padding: 1px 6px;
  border-radius: 999px;
  border: 1px solid var(--border);
  font-size: 12px;
}
.user {
  color: var(--muted);
  text-decoration: none;
}
.content {
  max-width: 1100px;
  margin: 0 auto;
  padding: 24px 20px 64px;
}
@media (max-width: 640px) {
  .topbar {
    padding: 8px 12px;
    gap: 6px;
  }
  .nav {
    margin-left: 0;
  }
  .role {
    display: none;
  }
  .content {
    padding: 16px 12px 48px;
  }
}
</style>
