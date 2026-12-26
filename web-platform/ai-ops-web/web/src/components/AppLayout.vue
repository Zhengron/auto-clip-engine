<script setup lang="ts">
import { h, ref, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { NLayout, NLayoutHeader, NLayoutContent, NMenu, NButton, NSpace } from 'naive-ui'
import { useAuthStore } from '@/stores/auth'
import type { MenuOption } from 'naive-ui'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const menuOptions = computed<MenuOption[]>(() => {
  const items: MenuOption[] = [
    { label: '新建项目', key: '/create' },
    { label: 'SOP管理', key: '/sop' },
    { label: '历史项目', key: '/history' },
    { label: '数据看板', key: '/dashboard' },
  ]
  if (auth.isAdmin) {
    items.push({ label: '管理后台', key: '/admin' })
  }
  return items
})

const activeKey = ref(route.path)

function handleMenuUpdate(key: string) {
  router.push(key)
}
</script>

<template>
  <NLayout style="min-height:100vh">
    <NLayoutHeader bordered style="padding:0 24px;display:flex;align-items:center;justify-content:space-between;height:56px">
      <div style="font-size:18px;font-weight:700;display:flex;align-items:center;gap:8px">
        <span style="font-size:22px">🎬</span> 抖音视频制作
      </div>
      <NSpace align="center">
        <span style="color:#999;font-size:13px">{{ auth.username }}</span>
        <NButton size="small" @click="auth.logout()">退出</NButton>
      </NSpace>
    </NLayoutHeader>
    <NLayout has-sider>
      <NMenu :value="activeKey" :options="menuOptions" @update:value="handleMenuUpdate" style="width:180px" />
      <NLayoutContent style="padding:0">
        <router-view />
      </NLayoutContent>
    </NLayout>
  </NLayout>
</template>
