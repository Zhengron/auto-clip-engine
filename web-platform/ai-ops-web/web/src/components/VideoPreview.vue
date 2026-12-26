<script setup lang="ts">
import { NCard, NButton, NSpace } from 'naive-ui'

const props = defineProps<{ videoUrl: string; subtitleUrl: string }>()
</script>

<template>
  <NCard title="视频预览" style="margin:16px">
    <video v-if="videoUrl" :src="videoUrl" controls style="width:100%;max-width:720px;border-radius:8px"></video>
    <NSpace style="margin-top:12px">
      <NButton type="primary">导出成片</NButton>
      <NButton>导出字幕SRT</NButton>
      <NButton>重新生成</NButton>
    </NSpace>
  </NCard>
</template>
