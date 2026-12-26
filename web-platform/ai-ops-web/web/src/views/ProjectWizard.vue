<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { NCard, NButton, NInput, NUpload, NUploadDragger, NSteps, NStep, NProgress, NTag, NSpace, NRadio, NCheckbox, NTabs, NTab, useMessage } from 'naive-ui'
import { createTask } from '@/api/tasks'
import { useTaskStore } from '@/stores/task'
import apiClient from '@/api/client'

const message = useMessage()
const router = useRouter()
const taskStore = useTaskStore()

// ── Wizard state ──
const currentStep = ref(1)
const submitting = ref(false)
const showResult = ref(false)
let eventSource: EventSource | null = null

// Step 1: SOP — choose existing OR upload new
const savedTemplates = ref<any[]>([])
const selectedTemplateId = ref<number | null>(null)
const sopFile = ref<File | null>(null)
const sopText = ref('')
const sopLearning = ref(false)
const sopLearned = ref<any>(null)

onMounted(async () => {
  try {
    const res = await apiClient.get('/sop/templates')
    savedTemplates.value = res.data
  } catch {}
  loadNasConfig()
  loadLocalScanConfig()
})

async function learnNewSOP() {
  if (!sopFile.value && !sopText.value.trim()) {
    message.warning('请上传SOP文档或粘贴文本')
    return
  }
  sopLearning.value = true
  try {
    const form = new FormData()
    if (sopFile.value) form.append('file', sopFile.value)
    if (sopText.value.trim()) form.append('text', sopText.value)
    const res = await apiClient.post('/sop/extract', form)
    sopLearned.value = res.data
    selectedTemplateId.value = res.data.template_id
    message.success('SOP学习完成！已保存到知识库')
  } catch { message.error('学习失败') }
  sopLearning.value = false
}

async function applyTemplate(id: number) {
  try {
    await apiClient.post(`/sop/templates/${id}/apply`)
    message.success('已应用SOP规则')
  } catch {}
}

// Step 2: Materials
const materialChecklist = ref([
  { label: '原始视频素材 (.mp4)', checked: false, required: true },
  { label: '口播脚本文案', checked: false, required: true },
  { label: '参考样片 (1-3条)', checked: false, required: false },
  { label: '品牌Logo图 (.png)', checked: false, required: false },
  { label: '品牌色号 + 字体偏好', checked: false, required: false },
  { label: 'BGM背景音乐文件', checked: false, required: false },
])
const materialFiles = ref<File[]>([])
const materialPaths = ref<string[]>([])
const uploadingMaterials = ref(false)

function handleMaterialChange(data: { fileList: any[] }) {
  materialFiles.value = data.fileList.map((f: any) => f.file).filter(Boolean)
  materialPaths.value = materialFiles.value.map((f: File) => f.name)
}

async function uploadMaterials(): Promise<string[]> {
  if (!materialFiles.value.length) return []
  uploadingMaterials.value = true
  try {
    const form = new FormData()
    for (const f of materialFiles.value) form.append('files', f)
    const res = await apiClient.post('/materials/upload', form)
    materialPaths.value = res.data.files.map((f: any) => f.path)
    message.success(`已上传 ${res.data.count} 个文件`)
    return materialPaths.value
  } catch {
    message.error('素材上传失败')
    return []
  } finally {
    uploadingMaterials.value = false
  }
}

// ── NAS 选择 ──
const materialSource = ref<'local' | 'nas' | 'localDir'>('local')
const nasConfig = ref<{ nas_path: string; accessible: boolean }>({ nas_path: '', accessible: false })
const nasPathInput = ref('')
const showNasConfig = ref(false)
const nasBrowse = ref<{ current: string; parent: string | null; dirs: any[]; videos: any[] }>({ current: '', parent: null, dirs: [], videos: [] })
const nasSelected = ref<string[]>([])

async function loadNasConfig() {
  try {
    const res = await apiClient.get('/materials/nas/config')
    nasConfig.value = res.data
    nasPathInput.value = res.data.nas_path || ''
    if (res.data.accessible) browseNas()
  } catch {}
}

async function saveNasConfig() {
  if (!nasPathInput.value.trim()) { message.warning('请输入NAS路径'); return }
  try {
    const res = await apiClient.post('/materials/nas/config', { nas_path: nasPathInput.value, label: '' })
    nasConfig.value = res.data
    showNasConfig.value = false
    if (res.data.warning) { message.warning(res.data.warning) }
    else { message.success('NAS已连接'); browseNas() }
  } catch { message.error('保存失败') }
}

async function browseNas(path?: string) {
  try {
    const res = await apiClient.get('/materials/nas/browse', { params: path ? { path } : {} })
    if (res.data.error) { message.error(res.data.error); return }
    nasBrowse.value = res.data
  } catch { message.error('浏览失败') }
}

function toggleNasVideo(path: string, checked: boolean) {
  if (checked) {
    if (!nasSelected.value.includes(path)) nasSelected.value.push(path)
  } else {
    nasSelected.value = nasSelected.value.filter(p => p !== path)
  }
  // NAS文件已在服务器，直接作为最终路径，无需上传
  materialPaths.value = [...nasSelected.value]
}

// ── 本地目录扫描 ──
const localScanPath = ref('')
const localScanLabel = ref('')
const localScanResult = ref<any>(null)
const localScanning = ref(false)
const localScanError = ref('')
const referenceVideos = ref<string[]>([])       // 样片：可多选，第一个用于OCR提取样式
const localSelectedVideos = ref<string[]>([])  // 素材：可多选
const localSelectedTexts = ref<string[]>([])
const localTextPreview = ref<{ path: string; name: string; content: string } | null>(null)

async function loadLocalScanConfig() {
  try {
    const res = await apiClient.get('/materials/local-config')
    localScanPath.value = res.data.scan_path || ''
    if (res.data.accessible) await scanLocalDir()
  } catch {}
}

async function saveLocalScanConfig() {
  if (!localScanPath.value.trim()) { message.warning('请输入本地目录路径'); return }
  try {
    await apiClient.post('/materials/local-config', { scan_path: localScanPath.value, label: localScanLabel.value })
    message.success('路径已保存')
    await scanLocalDir()
  } catch { message.error('保存失败') }
}

async function scanLocalDir(path?: string) {
  localScanning.value = true
  localScanError.value = ''
  localTextPreview.value = null
  try {
    const res = await apiClient.post('/materials/scan-local', { path: path || localScanPath.value || undefined })
    if (res.data.error) { localScanError.value = res.data.error; localScanResult.value = null }
    else {
      localScanResult.value = res.data
      // 自动加载第一个文本文件的内容到脚本区
      await autoLoadTextContent()
    }
  } catch (e: any) {
    localScanError.value = e?.response?.data?.error || '扫描失败'
  }
  localScanning.value = false
}

async function autoLoadTextContent() {
  const textFiles = localScanResult.value?.categories?.text_materials?.files
  if (!textFiles?.length) {
    console.log('[autoLoad] 扫描结果中没有文本文件')
    return
  }
  // 优先 .txt（清洗版），其次 .doc/.docx
  const docFile = textFiles.find((f: any) => f.name.endsWith('.txt'))
                  || textFiles.find((f: any) => f.name.endsWith('.docx'))
                  || textFiles.find((f: any) => f.name.endsWith('.doc'))
                  || textFiles[0]
  console.log('[autoLoad] 找到文本文件:', docFile?.name, '当前脚本长度:', scriptText.value.length)
  if (!docFile) return
  // 如果已有内容，提示用户是否覆盖
  if (scriptText.value.trim()) {
    console.log('[autoLoad] 脚本区已有内容，跳过自动加载')
    return
  }
  try {
    const res = await apiClient.get('/materials/read-text', { params: { path: docFile.path } })
    const raw = res.data?.content || ''
    console.log('[autoLoad] 读取到', raw.length, '字符')
    if (raw) {
      // 清洗文案
      const lines = raw.split(/[\n\r]+/).map((l: string) =>
        l.replace(/^[\d]+[\.\、\)）\s]+/, '').trim()
      ).filter((l: string) =>
        l.length >= 3 &&  // 最少3个字
        !/^(第|转|[一二三四五六七八九十]|默认|正文|标题|段落|样式|Summary|Document|Word|Root|WPS|KSO|Data)/.test(l)
      )
      const unique = [...new Set(lines)]
      if (unique.length > 0) {
        scriptText.value = unique.join('\n')
        message.success(`已自动加载文案：${docFile.name}（${unique.length} 行）`)
      } else {
        message.warning(`文案文件 ${docFile.name} 解析后无有效内容`)
      }
    }
  } catch (e: any) {
    console.error('[autoLoad] 加载失败:', e)
  }
}

function toggleReferenceVideo(path: string, checked: boolean) {
  if (checked) {
    if (!referenceVideos.value.includes(path)) referenceVideos.value.push(path)
  } else {
    referenceVideos.value = referenceVideos.value.filter(p => p !== path)
  }
}

function toggleScanVideo(path: string, checked: boolean) {
  if (checked) {
    if (!localSelectedVideos.value.includes(path)) localSelectedVideos.value.push(path)
  } else {
    localSelectedVideos.value = localSelectedVideos.value.filter(p => p !== path)
  }
  materialPaths.value = [...nasSelected.value, ...localSelectedVideos.value]
}

function updateMaterialPaths() {
  materialPaths.value = [...nasSelected.value, ...localSelectedVideos.value]
}

async function previewTextFile(path: string) {
  try {
    const res = await apiClient.get('/materials/read-text', { params: { path } })
    if (res.data.error) { message.error(res.data.error); return }
    localTextPreview.value = { path: res.data.path, name: res.data.name, content: res.data.content }
  } catch { message.error('读取失败') }
}

// Step 3: Script
const scriptText = ref('')

// Step 4: Generate
async function handleGenerate() {
  if (!scriptText.value.trim()) { message.warning('请输入口播脚本'); return }

  // 本地上传模式：先上传拿服务器路径；NAS/本地目录模式：路径已就绪无需上传
  if (materialSource.value === 'local' && materialFiles.value.length) {
    const paths = await uploadMaterials()
    if (!paths.length) return
  }
  if (!materialPaths.value.length) { message.warning('请先选择素材'); return }
  submitting.value = true
  taskStore.reset()
  currentStep.value = 4

  try {
    // Apply selected SOP if coming from existing template
    if (selectedTemplateId.value && !sopLearned.value) {
      await applyTemplate(selectedTemplateId.value)
    }
    const res = await createTask({
      material_paths: materialPaths.value,
      script_text: scriptText.value,
      template_id: 'default',
      reference_video: referenceVideos.value[0] || '',
    })
    taskStore.current.taskId = res.data.task_id
    taskStore.current.status = 'processing'
    startSSE(res.data.task_id)
  } catch {
    message.error('生成失败')
    submitting.value = false
  }
}

function startSSE(taskId: string) {
  eventSource = new EventSource(`/api/tasks/${taskId}/stream`)
  eventSource.onmessage = (event) => {
    const data = JSON.parse(event.data)
    taskStore.current.progress = data.progress || 0
    taskStore.current.currentStep = data.current_step || ''
    taskStore.current.status = data.status
    if (data.status === 'completed') {
      taskStore.current.videoUrl = data.result?.video_url || ''
      showResult.value = true; submitting.value = false; eventSource?.close()
    }
    if (data.status === 'failed') {
      taskStore.current.error = data.error || '未知错误'
      message.error('生成失败'); submitting.value = false; eventSource?.close()
    }
  }
}

onUnmounted(() => { eventSource?.close() })
</script>

<template>
  <div style="max-width:860px;margin:0 auto;padding:24px">
    <h2 style="margin-bottom:24px">新建剪辑项目</h2>
    <NSteps :current="currentStep" style="margin-bottom:32px">
      <NStep title="选择SOP" description="品牌规范" />
      <NStep title="上传素材" description="视频+资源" />
      <NStep title="粘贴脚本" description="口播/字幕文案" />
      <NStep title="生成视频" description="AI自动剪辑" />
    </NSteps>

    <!-- Step 1: SOP -->
    <NCard v-if="currentStep === 1" title="第一步：选择或上传品牌SOP规范">
      <!-- Existing templates -->
      <div v-if="savedTemplates.length > 0" style="margin-bottom:20px">
        <p style="color:#666;margin-bottom:8px">📚 已有SOP模板（点击即可复用）：</p>
        <NRadio.Group v-model:value="selectedTemplateId">
          <NSpace vertical>
            <NRadio v-for="t in savedTemplates" :key="t.id" :value="t.id">
              <strong>{{ t.name }}</strong>
              <NTag size="small" style="margin-left:8px">{{ t.category }}</NTag>
              <span style="color:#999;font-size:13px"> — {{ t.summary?.substring(0, 60) }}...</span>
            </NRadio>
          </NSpace>
        </NRadio.Group>
      </div>

      <!-- Upload new -->
      <div style="border-top:1px solid #eee;padding-top:16px;margin-top:8px">
        <p style="color:#666;margin-bottom:8px">🆕 或者上传新SOP文档（AI自动学习）：</p>
        <NUpload accept=".pdf,.doc,.docx,.txt" :max="1" @change="(data:any)=>{sopFile=data.fileList[0]?.file||null}">
          <NButton size="small">选择文档</NButton>
        </NUpload>
        <NInput type="textarea" v-model:value="sopText" placeholder="或直接粘贴SOP文本..." :rows="3" style="margin-top:8px" />
        <NButton type="primary" :loading="sopLearning" @click="learnNewSOP" size="small" style="margin-top:8px">AI学习</NButton>
        <div v-if="sopLearned" style="margin-top:8px;padding:8px 12px;background:#f0f9eb;border-radius:6px;font-size:14px">
          ✅ 已学习：{{ sopLearned.summary }}
        </div>
      </div>

      <div style="margin-top:20px;display:flex;gap:12px">
        <NButton type="primary" :disabled="!selectedTemplateId && !sopLearned" @click="currentStep=2">下一步</NButton>
        <NButton @click="currentStep=2">跳过（使用默认规则）</NButton>
      </div>
    </NCard>

    <!-- Step 2: Materials -->
    <NCard v-if="currentStep === 2" title="第二步：素材准备清单 & 上传">
      <div style="margin-bottom:16px;padding:12px;background:#fff7ee;border-radius:8px">
        <strong style="color:#f09837">📋 素材准备清单：</strong>
        <div v-for="item in materialChecklist" :key="item.label" style="margin:4px 0;font-size:14px">
          <NCheckbox v-model:checked="item.checked">
            {{ item.required ? '🔴' : '🟡' }} {{ item.label }}{{ item.required ? ' (必交)' : ' (选交)' }}
          </NCheckbox>
        </div>
      </div>

      <NTabs v-model:value="materialSource" type="segment" style="margin-bottom:12px">
        <NTab name="local">💻 本地上传</NTab>
        <NTab name="nas">🗄️ NAS选择</NTab>
        <NTab name="localDir">📂 本地目录</NTab>
      </NTabs>

      <!-- 本地上传 -->
      <div v-if="materialSource === 'local'">
        <NUpload multiple directory-dnd @change="handleMaterialChange">
          <NUploadDragger>
            <div style="padding:24px;text-align:center;color:#999">
              📁 点击选择，或将视频文件拖拽到这里（可多选）
            </div>
          </NUploadDragger>
        </NUpload>
      </div>

      <!-- NAS 选择 -->
      <div v-else-if="materialSource === 'nas'">
        <div v-if="!nasConfig.accessible" style="padding:12px;background:#fff1f0;border-radius:8px;margin-bottom:8px">
          <p style="color:#cf1322;font-size:14px;margin-bottom:8px">⚠️ NAS未配置或不可访问</p>
          <NInput v-model:value="nasPathInput" placeholder="输入NAS挂载路径，如 /mnt/nas/raw 或 D:\\素材" style="margin-bottom:8px" />
          <NButton size="small" @click="saveNasConfig">保存并连接</NButton>
        </div>
        <div v-else>
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;font-size:13px;color:#666">
            <span>📂 {{ nasBrowse.current }}</span>
            <NButton v-if="nasBrowse.parent" size="tiny" @click="browseNas(nasBrowse.parent)">← 上级</NButton>
            <NButton size="tiny" @click="showNasConfig = !showNasConfig">⚙️ 改路径</NButton>
          </div>
          <div v-if="showNasConfig" style="margin-bottom:8px">
            <NInput v-model:value="nasPathInput" placeholder="NAS路径" size="small" style="margin-bottom:4px" />
            <NButton size="tiny" @click="saveNasConfig">保存</NButton>
          </div>
          <div style="max-height:280px;overflow-y:auto;border:1px solid #eee;border-radius:8px;padding:8px">
            <div v-for="d in nasBrowse.dirs" :key="d.path" @click="browseNas(d.path)"
                 style="padding:6px 8px;cursor:pointer;border-radius:4px" class="nas-item">
              📁 {{ d.name }}
            </div>
            <div v-for="v in nasBrowse.videos" :key="v.path" style="padding:6px 8px;border-radius:4px">
              <NCheckbox :checked="nasSelected.includes(v.path)" @update:checked="(c:boolean) => toggleNasVideo(v.path, c)">
                🎬 {{ v.name }} <span style="color:#999;font-size:12px">({{ (v.size/1024/1024).toFixed(1) }}MB)</span>
              </NCheckbox>
            </div>
            <div v-if="!nasBrowse.dirs.length && !nasBrowse.videos.length" style="text-align:center;color:#999;padding:16px">
              此目录为空
            </div>
          </div>
        </div>
      </div>

      <!-- 本地目录扫描 -->
      <div v-else-if="materialSource === 'localDir'">
        <!-- Path config -->
        <div style="display:flex;gap:8px;margin-bottom:12px;align-items:center">
          <NInput v-model:value="localScanPath" placeholder="输入本地目录路径，如 D:\素材\项目A" style="flex:1" size="small" />
          <NButton size="small" type="primary" :loading="localScanning" @click="scanLocalDir()">🔍 扫描</NButton>
          <NButton size="small" @click="saveLocalScanConfig">💾 保存路径</NButton>
        </div>
        <div v-if="localScanError" style="padding:8px 12px;background:#fff1f0;border-radius:6px;color:#cf1322;font-size:13px;margin-bottom:8px">
          {{ localScanError }}
        </div>

        <!-- Scan results -->
        <div v-if="localScanResult" style="max-height:420px;overflow-y:auto;border:1px solid #eee;border-radius:8px;padding:12px">
          <div style="font-size:13px;color:#666;margin-bottom:8px">
            📂 {{ localScanResult.scan_root }} —
            {{ localScanResult.total_files }} 个文件，{{ localScanResult.total_size_mb }} MB
          </div>

          <!-- Category: 参考样片（多选） -->
          <div v-if="localScanResult.categories.sample_videos?.count" style="margin-bottom:12px;padding:12px;background:#fff7ee;border-radius:8px;border:2px solid #f09837">
            <div style="font-weight:600;font-size:14px;margin-bottom:6px;color:#e68a2e">
              🎬 参考样片（多选 — 提取字幕样式/剪辑节奏，不会用于成片）
            </div>
            <div style="font-size:12px;color:#999;margin-bottom:8px">已选 {{ referenceVideos.length }} 个样片。第一个将被用于OCR提取字幕样式。</div>
            <div v-for="v in localScanResult.categories.sample_videos.files" :key="'ref-'+v.path"
                 style="padding:4px 8px;border-radius:4px;font-size:13px">
              <NCheckbox :checked="referenceVideos.includes(v.path)" @update:checked="(c:boolean) => toggleReferenceVideo(v.path, c)">
                {{ v.name }}
                <span style="color:#999;font-size:11px">({{ (v.size/1024/1024).toFixed(1) }}MB)</span>
              </NCheckbox>
            </div>
          </div>

          <!-- Category: 素材视频（多选） -->
          <div v-if="localScanResult.categories.sample_videos?.count" style="margin-bottom:12px;padding:12px;background:#f0f9ff;border-radius:8px;border:1px solid #1890ff">
            <div style="font-weight:600;font-size:14px;margin-bottom:6px;color:#1890ff">
              📦 素材视频（多选 — 这些文件将用于剪辑成片）
            </div>
            <div style="font-size:12px;color:#999;margin-bottom:8px">已选 {{ localSelectedVideos.length }} 个素材</div>
            <div v-for="v in localScanResult.categories.sample_videos.files" :key="'mat-'+v.path"
                 style="padding:4px 8px;border-radius:4px;font-size:13px">
              <NCheckbox :checked="localSelectedVideos.includes(v.path)" @update:checked="(c:boolean) => toggleScanVideo(v.path, c)">
                {{ v.name }}
                <span style="color:#999;font-size:11px">({{ (v.size/1024/1024).toFixed(1) }}MB)</span>
              </NCheckbox>
            </div>
          </div>

          <!-- Category: text_materials -->
          <div v-if="localScanResult.categories.text_materials?.count" style="margin-bottom:12px">
            <div style="font-weight:600;font-size:14px;margin-bottom:4px;color:#1890ff">
              📝 {{ localScanResult.categories.text_materials.label }} ({{ localScanResult.categories.text_materials.count }})
            </div>
            <div v-for="t in localScanResult.categories.text_materials.files" :key="t.path"
                 style="padding:4px 8px;border-radius:4px;font-size:13px;display:flex;align-items:center;gap:8px">
              <span style="flex:1">📄 {{ t.relative_path || t.name }} <span style="color:#999;font-size:11px">({{ (t.size/1024).toFixed(1) }}KB)</span></span>
              <NButton size="tiny" @click="previewTextFile(t.path)">👁 预览</NButton>
            </div>
          </div>

          <!-- Category: image_materials -->
          <div v-if="localScanResult.categories.image_materials?.count" style="margin-bottom:12px">
            <div style="font-weight:600;font-size:14px;margin-bottom:4px;color:#52c41a">
              🖼️ {{ localScanResult.categories.image_materials.label }} ({{ localScanResult.categories.image_materials.count }})
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:4px">
              <NTag v-for="img in localScanResult.categories.image_materials.files" :key="img.path" size="small">
                {{ img.name }}
              </NTag>
            </div>
          </div>

          <!-- Category: audio_materials -->
          <div v-if="localScanResult.categories.audio_materials?.count" style="margin-bottom:12px">
            <div style="font-weight:600;font-size:14px;margin-bottom:4px;color:#722ed1">
              🎵 {{ localScanResult.categories.audio_materials.label }} ({{ localScanResult.categories.audio_materials.count }})
            </div>
            <div v-for="a in localScanResult.categories.audio_materials.files" :key="a.path"
                 style="padding:4px 8px;border-radius:4px;font-size:13px">
              🎧 {{ a.relative_path || a.name }}
            </div>
          </div>

          <!-- No results -->
          <div v-if="!localScanResult.total_files" style="text-align:center;color:#999;padding:16px">
            此目录为空或无可识别文件
          </div>
        </div>

        <!-- Text file preview -->
        <div v-if="localTextPreview" style="margin-top:8px;padding:12px;background:#f6ffed;border:1px solid #b7eb8f;border-radius:8px">
          <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px">
            <strong style="font-size:14px">📄 {{ localTextPreview.name }}</strong>
            <NSpace>
              <NButton size="tiny" type="primary" @click="scriptText = localTextPreview.content; currentStep = 3; localTextPreview = null">📋 用作脚本</NButton>
              <NButton size="tiny" @click="localTextPreview = null">✕ 关闭</NButton>
            </NSpace>
          </div>
          <pre style="max-height:200px;overflow-y:auto;white-space:pre-wrap;font-size:13px;line-height:1.6;margin:0">{{ localTextPreview.content }}</pre>
        </div>
      </div>

      <NSpace v-if="materialPaths.length" style="margin-top:12px">
        <NTag v-for="(f, i) in materialPaths" :key="i" type="info">{{ f.split(/[\\/]/).pop() }}</NTag>
      </NSpace>
      <div style="margin-top:16px;display:flex;gap:12px">
        <NButton type="primary" :disabled="!materialPaths.length && !materialFiles.length" @click="currentStep=3">下一步</NButton>
        <NButton @click="currentStep=1">← 返回</NButton>
      </div>
    </NCard>

    <!-- Step 3: Script -->
    <NCard v-if="currentStep === 3" title="第三步：脚本文案">
      <p style="color:#666;margin-bottom:12px">粘贴口播脚本或字幕文案，每行一句，AI自动拆分镜头。</p>
      <NInput type="textarea" v-model:value="scriptText" placeholder="口播脚本或字幕文案，每句一行..." :rows="12" />
      <div style="display:flex;gap:12px;margin-top:12px">
        <NButton type="primary" :disabled="!scriptText.trim()" @click="handleGenerate" size="large">🎬 开始生成视频</NButton>
        <NButton @click="currentStep=2">← 返回</NButton>
      </div>
    </NCard>

    <!-- Step 4: Processing -->
    <NCard v-if="currentStep===4 && !showResult" title="AI正在剪辑...">
      <NProgress :percentage="taskStore.current.progress" :status="taskStore.current.status==='failed'?'error':'success'" />
      <div style="margin-top:8px;color:#666;text-align:center">{{ taskStore.current.currentStep || '准备中...' }}</div>
      <div v-if="taskStore.current.status==='failed'" style="margin-top:12px">
        <NTag type="error">{{ taskStore.current.error }}</NTag>
        <NButton @click="currentStep=3" style="margin-left:8px">← 返回修改</NButton>
      </div>
    </NCard>

    <!-- Result -->
    <NCard v-if="showResult" title="✅ 生成完成">
      <video v-if="taskStore.current.videoUrl" :src="taskStore.current.videoUrl" controls style="width:100%;max-width:480px;border-radius:8px"></video>
      <div v-else style="padding:40px;text-align:center;color:#999">视频已生成，请在历史记录中查看</div>
      <NSpace style="margin-top:16px">
        <NButton type="primary" @click="router.push('/history')">查看历史</NButton>
        <NButton @click="taskStore.reset();currentStep=1;showResult=false;sopLearned=null;materialPaths=[];scriptText=''">新建项目</NButton>
      </NSpace>
    </NCard>
  </div>
</template>
