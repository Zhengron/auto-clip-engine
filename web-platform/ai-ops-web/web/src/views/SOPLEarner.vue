<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { NCard, NButton, NUpload, NInput, NTag, NSpace, NDataTable, NModal, NSpin, NPopconfirm, useMessage } from 'naive-ui'
import apiClient from '@/api/client'

const message = useMessage()
const templates = ref<any[]>([])
const loading = ref(false)
const showDetail = ref(false)
const detailTemplate = ref<any>(null)
const createMode = ref(false)
const sopFile = ref<File | null>(null)
const sopText = ref('')
const sopName = ref('')
const sopLearning = ref(false)

const columns = [
  { title: '模板名称', key: 'name', width: 200 },
  { title: '品类', key: 'category', width: 80, render: (row: any) => h('span', {}, row.category || '通用') },
  { title: '摘要', key: 'summary', ellipsis: { tooltip: true } },
  { title: '使用次数', key: 'usage_count', width: 80 },
  { title: '来源', key: 'source', width: 140 },
  { title: '操作', key: 'actions', width: 160, render: (row: any) => [
    h('a', { onClick: () => viewTemplate(row.id), style: 'color:#1a7f6e;cursor:pointer;margin-right:8px' }, '查看'),
    h('a', { onClick: () => applyAndUse(row.id), style: 'color:#f09837;cursor:pointer;margin-right:8px' }, '应用'),
    h('a', { onClick: () => deleteTpl(row.id), style: 'color:#e8715c;cursor:pointer' }, '删除'),
  ]},
]

function h(tag: string, props: any, children: any) { return { render: () => null } }

onMounted(fetchTemplates)

async function fetchTemplates() {
  loading.value = true
  try { const res = await apiClient.get('/sop/templates'); templates.value = res.data } catch {}
  loading.value = false
}

async function viewTemplate(id: number) {
  try {
    const res = await apiClient.get(`/sop/templates/${id}`)
    detailTemplate.value = res.data
    showDetail.value = true
  } catch { message.error('加载失败') }
}

async function applyAndUse(id: number) {
  try {
    await apiClient.post(`/sop/templates/${id}/apply`)
    message.success('已应用为当前规则')
    fetchTemplates()
  } catch { message.error('应用失败') }
}

async function deleteTpl(id: number) {
  try {
    await apiClient.delete(`/sop/templates/${id}`)
    message.success('已删除')
    fetchTemplates()
  } catch { message.error('删除失败，可能需要管理员权限') }
}

async function createAndLearn() {
  if (!sopFile.value && !sopText.value.trim()) { message.warning('请上传文档或粘贴文本'); return }
  sopLearning.value = true
  try {
    const form = new FormData()
    if (sopFile.value) form.append('file', sopFile.value)
    if (sopText.value.trim()) form.append('text', sopText.value)
    if (sopName.value.trim()) form.append('template_name', sopName.value)
    const res = await apiClient.post('/sop/extract', form)
    message.success('学习完成！模板已保存')
    createMode.value = false
    sopFile.value = null; sopText.value = ''; sopName.value = ''
    fetchTemplates()
  } catch { message.error('学习失败') }
  sopLearning.value = false
}

const categoryLabels: Record<string, string> = {
  clip: '剪辑规范', subtitle: '字幕样式', audio: '音频设置', output: '输出规格'
}
</script>

<template>
  <div style="max-width:960px;margin:0 auto;padding:24px">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
      <div>
        <h2>📚 SOP知识库</h2>
        <p style="color:#666;font-size:14px">每次上传SOP文档，AI学习后自动沉淀为可复用模板。选一个模板即可一键应用到新项目。</p>
      </div>
      <NButton type="primary" @click="createMode = !createMode">{{ createMode ? '取消' : '+ 新增SOP' }}</NButton>
    </div>

    <!-- Create new SOP -->
    <NCard v-if="createMode" title="新增SOP模板" style="margin-bottom:20px">
      <NInput v-model:value="sopName" placeholder="模板名称（可选，如'XX品牌美食规范'）" style="margin-bottom:12px" />
      <NUpload accept=".pdf,.doc,.docx,.txt" :max="1" @change="(data:any)=>{sopFile=data.fileList[0]?.file||null}">
        <NButton size="small">📎 选择SOP文档</NButton>
      </NUpload>
      <div style="margin:12px 0;text-align:center;color:#999">— 或 —</div>
      <NInput type="textarea" v-model:value="sopText" placeholder="直接粘贴品牌规范文本..." :rows="5" />
      <NButton type="primary" :loading="sopLearning" @click="createAndLearn" style="margin-top:12px">
        🧠 AI学习 & 保存到知识库
      </NButton>
    </NCard>

    <!-- Template library -->
    <NCard :title="`已沉淀SOP模板 (${templates.length})`">
      <NDataTable :columns="columns" :data="templates" :loading="loading" :bordered="false" size="small"
        empty-text="还没有沉淀的SOP模板，点击「新增SOP」上传第一个文档" />
    </NCard>

    <!-- Detail modal -->
    <NModal v-model:show="showDetail" title="SOP模板详情" style="width:700px">
      <NCard v-if="detailTemplate">
        <p><strong>名称：</strong>{{ detailTemplate.name }}</p>
        <p><strong>品类：</strong>{{ detailTemplate.category }}</p>
        <p><strong>摘要：</strong>{{ detailTemplate.summary }}</p>
        <p><strong>来源：</strong>{{ detailTemplate.source }}</p>
        <div v-for="(rules, cat) in detailTemplate.rules" :key="cat" style="margin-top:12px">
          <h4>{{ categoryLabels[cat] || cat }}</h4>
          <NSpace v-for="r in rules" :key="r.rule_key">
            <NTag size="small">{{ r.rule_key }}</NTag>
            <span>{{ r.rule_value }}</span>
            <span style="color:#999;font-size:13px">{{ r.description }}</span>
          </NSpace>
        </div>
      </NCard>
    </NModal>
  </div>
</template>
