<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { NCard, NDataTable, NButton, NTag, useMessage } from 'naive-ui'
import { listTasks, deleteTask } from '@/api/tasks'

const message = useMessage()
const tasks = ref<any[]>([])
const loading = ref(false)
const columns = [
  { title: '任务ID', key: 'task_id', width: 200, ellipsis: { tooltip: true } },
  { title: '状态', key: 'status', width: 100, render: (row: any) => {
    const map: Record<string,any> = { completed:{type:'success'}, failed:{type:'error'}, processing:{type:'warning'}, pending:{type:'default'} }
    return h(NTag, map[row.status] || {type:'default'}, () => row.status)
  }},
  { title: '进度', key: 'progress', width: 80, render: (row: any) => row.progress + '%' },
  { title: '当前步骤', key: 'current_step', width: 150 },
  { title: '操作', key: 'actions', width: 100, render: (row: any) => h(NButton, {size:'small',onClick:()=>handleDelete(row.task_id)}, () => '删除') },
]

function h(tag: any, props: any, children: any) {
  return { tag, props, children }
}

onMounted(async () => {
  loading.value = true
  try {
    const res = await listTasks({ page: 1, page_size: 50 })
    tasks.value = res.data.items
  } catch { message.error('加载历史记录失败') }
  loading.value = false
})

async function handleDelete(taskId: string) {
  try {
    await deleteTask(taskId)
    tasks.value = tasks.value.filter((t: any) => t.task_id !== taskId)
    message.success('已删除')
  } catch { message.error('删除失败') }
}
</script>

<template>
  <div style="padding:16px">
    <h2>历史记录</h2>
    <NCard style="margin-top:16px">
      <NDataTable :columns="columns" :data="tasks" :loading="loading" />
    </NCard>
  </div>
</template>
