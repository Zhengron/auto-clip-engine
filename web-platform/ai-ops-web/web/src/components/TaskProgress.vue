<script setup lang="ts">
import { computed } from 'vue'
import { NProgress, NSpace, NTag } from 'naive-ui'
import { useTaskStore } from '@/stores/task'

const taskStore = useTaskStore()
const statusColor = computed(() => {
  const map: Record<string, string> = { completed: 'success', failed: 'error', processing: 'warning', pending: 'default' }
  return map[taskStore.current.status] || 'default'
})
</script>

<template>
  <NSpace vertical>
    <NProgress :percentage="taskStore.current.progress" :status="statusColor" />
    <div style="display:flex;justify-content:space-between;font-size:13px;color:#999">
      <span>{{ taskStore.current.currentStep || '等待中...' }}</span>
      <NTag :type="statusColor">{{ taskStore.current.status }}</NTag>
    </div>
  </NSpace>
</template>
