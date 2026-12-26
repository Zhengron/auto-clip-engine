<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { NCard, NGrid, NGi, NStatistic, NDataTable, NTag, NSpace, NButton, useMessage } from 'naive-ui'
import apiClient from '@/api/client'

const message = useMessage()
const sopTemplates = ref<any[]>([])
const sopSummary = ref<any>({})
const loading = ref(false)

onMounted(async () => {
  loading.value = true
  try {
    const [tplRes, summaryRes] = await Promise.all([
      apiClient.get('/sop/templates'),
      apiClient.get('/sop/summary'),
    ])
    sopTemplates.value = tplRes.data
    sopSummary.value = summaryRes.data
  } catch {}
  loading.value = false
})

async function deleteTemplate(id: number) {
  try {
    await apiClient.delete(`/sop/templates/${id}`)
    sopTemplates.value = sopTemplates.value.filter((t: any) => t.id !== id)
    message.success('已删除')
  } catch { message.error('删除失败') }
}

const categoryLabels: Record<string, string> = {
  clip: '剪辑', subtitle: '字幕', audio: '音频', output: '输出'
}
</script>

<template>
  <div style="padding:24px;max-width:1100px;margin:0 auto">
    <h2 style="margin-bottom:8px">管理后台 — 沉淀知识库</h2>
    <p style="color:#666;margin-bottom:24px">这里可以看到所有沉淀下来的SOP模板和工作流规则。用户端看不到这些细节，但管理者可以复用和管理。</p>

    <NGrid :cols="4" :x-gap="12" style="margin-bottom:24px">
      <NGi><NCard><NStatistic label="沉淀SOP模板" :value="sopTemplates.length" /></NCard></NGi>
      <NGi><NCard><NStatistic label="当前生效规则数" :value="sopSummary.total_rules || 0" /></NCard></NGi>
      <NGi><NCard><NStatistic label="总品类覆盖" :value="Object.keys(sopSummary.categories || {}).length" /></NCard></NGi>
      <NGi><NCard><NStatistic label="模板总使用次数" :value="sopTemplates.reduce((s:number,t:any)=>s+(t.usage_count||0),0)" /></NCard></NGi>
    </NGrid>

    <NCard title="📚 沉淀的SOP知识库" style="margin-bottom:20px">
      <div v-if="sopTemplates.length === 0" style="text-align:center;color:#999;padding:40px">
        还没有沉淀的SOP模板。每次用户在「新建项目」或「SOP管理」中上传文档，AI提取的规则会自动保存到这里。
      </div>
      <div v-for="tpl in sopTemplates" :key="tpl.id" style="padding:12px 0;border-bottom:1px solid #f0f0f0">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <div>
            <strong>{{ tpl.name }}</strong>
            <NTag size="small" style="margin-left:8px">{{ tpl.category || '通用' }}</NTag>
            <span style="color:#999;font-size:13px;margin-left:8px">使用 {{ tpl.usage_count || 0 }} 次</span>
          </div>
          <NButton size="tiny" type="error" @click="deleteTemplate(tpl.id)">删除</NButton>
        </div>
        <div style="color:#666;font-size:13px;margin-top:4px">{{ tpl.summary }}</div>
        <div style="color:#999;font-size:12px;margin-top:2px">来源：{{ tpl.source }} · {{ tpl.created_at?.substring(0,10) }}</div>
      </div>
    </NCard>

    <NCard title="📊 当前生效的SOP规则">
      <div v-if="Object.keys(sopSummary.categories || {}).length === 0" style="text-align:center;color:#999;padding:24px">未设置SOP规则</div>
      <div v-for="(rules, cat) in sopSummary.categories" :key="cat" style="margin-bottom:12px">
        <h4 style="color:#1a7f6e">{{ categoryLabels[cat] || cat }}</h4>
        <NSpace>
          <NTag v-for="r in rules" :key="r.key" size="small">{{ r.key }}: {{ r.value }}</NTag>
        </NSpace>
      </div>
    </NCard>
  </div>
</template>
