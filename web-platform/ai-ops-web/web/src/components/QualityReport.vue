<script setup lang="ts">
import { NModal, NCard, NTag } from 'naive-ui'

const props = defineProps<{ show: boolean; segments: any[] }>()
const emit = defineEmits<{ 'update:show': [boolean] }>()
</script>

<template>
  <NModal :show="show" @update:show="emit('update:show', $event)">
    <NCard title="素材质量报告" style="width:600px">
      <div v-for="seg in segments" :key="seg.id" style="margin:8px 0">
        <NTag>{{ seg.id }}</NTag> 质量分: {{ seg.quality_score?.toFixed(2) }}
      </div>
    </NCard>
  </NModal>
</template>
