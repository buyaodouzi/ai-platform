<template>
  <div class="conversation-panel">
    <!-- 上：会话标题 -->
    <div class="panel-header">
      <span class="panel-title" :title="currentTitle">{{ currentTitle }}</span>
    </div>

    <!-- 中：会话内容展示区 -->
    <div class="message-area">
      <div v-if="store.messages.length === 0" class="empty">开始新的对话吧</div>
      <div
        v-for="m in store.messages"
        :key="m.id"
        class="message"
        :class="m.role"
      >
        <div class="bubble">
          <!-- 思考过程（可折叠） -->
          <div
            v-if="m.role === 'assistant' && m.reasoning_content"
            class="reasoning"
          >
            <div class="reasoning-header" @click="toggleReasoning(m.id)">
              <el-icon class="reasoning-arrow">
                <ArrowDown v-if="!isReasoningExpanded(m.id)" />
                <ArrowUp v-else />
              </el-icon>
              <span>{{ m.content ? '思考过程' : '思考中…' }}</span>
            </div>
            <div v-if="isReasoningExpanded(m.id) || !m.content" class="reasoning-body">
              {{ m.reasoning_content }}
            </div>
          </div>

          <!-- 工具调用过程（Agent 模式） -->
          <div
            v-if="m.role === 'assistant' && m.tool_calls?.length"
            class="tool-calls"
          >
            <div v-for="(tc, i) in m.tool_calls" :key="i" class="tool-call">
              <div class="tool-call-name">🔧 调用工具：{{ tc.name }}</div>
              <div v-if="tc.citations?.length" class="citations">
                <div v-for="c in tc.citations" :key="c.index" class="citation">
                  <div class="citation-doc">📄 {{ c.document_name }}</div>
                  <div class="citation-content">{{ c.content }}</div>
                </div>
              </div>
              <div v-else-if="tc.output" class="tool-call-output">{{ tc.output }}</div>
              <div v-else class="tool-call-output pending">执行中…</div>
            </div>
          </div>

          <!-- 最终回答：小说章节渲染为章节卡片（L1），其余为普通气泡 -->
          <div
            v-if="m.message_type === 'novel_chapter'"
            class="chapter-card"
          >
            <div class="chapter-header" @click="toggleChapter(m.id)">
              <el-icon class="reasoning-arrow">
                <ArrowDown v-if="!isChapterExpanded(m.id)" />
                <ArrowUp v-else />
              </el-icon>
              <span>📖 章节内容（{{ m.content.length }} 字）</span>
            </div>
            <div v-if="isChapterExpanded(m.id)" class="chapter-body">
              {{ m.content }}
            </div>
          </div>
          <div v-else-if="m.role === 'assistant' && !m.content && !m.reasoning_content && !m.tool_calls?.length" class="typing-indicator">
            <i></i><i></i><i></i>
          </div>
          <div v-else-if="m.content" class="bubble-content">{{ m.content }}</div>

          <!-- 用户上传的图片 -->
          <img
            v-if="m.role === 'user' && m.image_base64"
            :src="m.image_base64"
            class="message-image"
            alt="上传图片"
          />

          <!-- 用时 -->
          <div v-if="m.elapsed_ms" class="elapsed">
            ✅ 已完成，用时 {{ formatElapsed(m.elapsed_ms) }}
          </div>
        </div>
      </div>
    </div>

    <!-- 人机审批 -->
    <div v-if="store.pendingApproval" class="approval-bar">
      <span class="approval-tip">请确认上面的草稿是否通过：</span>
      <el-button size="small" type="success" @click="onApprove">批准</el-button>
      <el-button size="small" type="danger" @click="onReject">驳回</el-button>
    </div>

    <!-- 下：输入框（含工具栏） -->
    <div class="input-box">
      <input
        ref="fileInput"
        type="file"
        accept="image/*"
        class="hidden-input"
        @change="onFileChange"
      />
      <el-input
        v-model="draft"
        class="input-textarea"
        type="textarea"
        :rows="3"
        resize="none"
        placeholder="输入消息，Enter 发送，Shift+Enter 换行"
        @keydown.enter.exact.prevent="onSend"
      />
      <div v-if="imageDataUrl" class="image-preview">
        <img :src="imageDataUrl" alt="待发送图片" />
        <el-icon class="image-remove" @click="clearImage"><Close /></el-icon>
      </div>
      <div class="input-toolbar">
        <div class="toolbar-left">
          <!-- 上传图片 -->
          <el-tooltip content="上传图片" placement="top">
            <el-button class="tool-btn" text @click="onAdd">
              <el-icon><Plus /></el-icon>
            </el-button>
          </el-tooltip>

          <!-- 语音输入 -->
          <el-tooltip
            :content="recording ? '停止录音' : '语音输入'"
            placement="top"
          >
            <el-button
              class="tool-btn"
              :class="{ 'is-recording': recording }"
              text
              @click="onToggleVoice"
            >
              <el-icon><Close v-if="recording" /><Microphone v-else /></el-icon>
            </el-button>
          </el-tooltip>

          <!-- 工作区（只读显示） -->
          <span class="workspace-display">{{ currentWorkspaceName }}</span>

          <template v-if="isAgentMode">
            <!-- 智能体模式：静态显示，不可更改 -->
            <span class="agent-display">🤖 {{ store.current?.agent_name || '智能体' }}</span>
          </template>
          <template v-else-if="isOrchestrationMode">
            <span class="agent-display">🧩 {{ store.current?.orchestration_name || '多 Agent 编排' }}</span>
          </template>
          <template v-else>
            <!-- 模型选择 -->
            <div class="field-inline">
              <el-select
                v-model="modelId"
                size="small"
                placeholder="模型"
                class="tool-select"
                @change="onModelChange"
              >
                <el-option v-for="m in modelOptions" :key="m" :label="m" :value="m" />
              </el-select>
            </div>

            <!-- 思考深度选择 -->
            <div class="field-inline">
              <el-select
                v-model="reasoningLevel"
                size="small"
                placeholder="思考深度"
                class="reasoning-select"
                @change="onReasoningChange"
              >
                <el-option
                  v-for="r in REASONING_LEVELS"
                  :key="r.value"
                  :label="r.label"
                  :value="r.value"
                />
              </el-select>
            </div>
          </template>
        </div>

        <!-- 发送图标 -->
        <el-button
          class="send-btn"
          type="primary"
          circle
          :loading="sending"
          @click="onSend"
        >
          <el-icon v-if="!sending"><Promotion /></el-icon>
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ArrowDown,
  ArrowUp,
  Close,
  Microphone,
  Plus,
  Promotion,
} from '@element-plus/icons-vue'

import { listModels } from '@/api/models'
import { updateConversation } from '@/api/conversations'
import { voiceInteract } from '@/api/speech'
import { useConversationStore } from '@/stores/conversation'
import { REASONING_LEVELS } from '@/types'

const store = useConversationStore()

const draft = ref('')
const sending = ref(false)

// 图片：data URL（前端回显 + 发送时剥离前缀）
const imageDataUrl = ref('')
const fileInput = ref<HTMLInputElement | null>(null)

// 语音：MediaRecorder 状态
const recording = ref(false)
const mediaRecorder = ref<MediaRecorder | null>(null)
const audioChunks = ref<Blob[]>([])

const currentTitle = computed(() => store.current?.title || '新对话')
const currentWorkspaceName = computed(
  () => store.current?.workspace_name || '未分组',
)
const isAgentMode = computed(() => store.current?.mode === 'agent')
const isOrchestrationMode = computed(() => store.current?.mode === 'orchestration')

const modelOptions = ref<string[]>([])
const modelId = ref<string>('')
const reasoningLevel = ref<string>('medium')

watch(
  () => store.current?.model,
  (m) => {
    if (m) modelId.value = m
  },
)
watch(
  () => store.current?.reasoning_level,
  (r) => {
    if (r) reasoningLevel.value = r
  },
)

// ---- 思考过程折叠状态 ----
const expandedReasoning = ref<Set<number>>(new Set())

function toggleReasoning(id: number) {
  if (expandedReasoning.value.has(id)) {
    expandedReasoning.value.delete(id)
  } else {
    expandedReasoning.value.add(id)
  }
}

function isReasoningExpanded(id: number) {
  return expandedReasoning.value.has(id)
}

// ---- 章节卡片折叠状态（L1：小说章节正文默认折叠，点击展开） ----
const expandedChapter = ref<Set<number>>(new Set())

function toggleChapter(id: number) {
  if (expandedChapter.value.has(id)) {
    expandedChapter.value.delete(id)
  } else {
    expandedChapter.value.add(id)
  }
}

function isChapterExpanded(id: number) {
  return expandedChapter.value.has(id)
}

function formatElapsed(ms: number) {
  if (ms < 1000) return `${ms}ms`
  const s = ms / 1000
  if (s < 60) return `${s.toFixed(1)}s`
  const m = Math.floor(s / 60)
  return `${m}分${Math.round(s % 60)}秒`
}

function onAdd() {
  fileInput.value?.click()
}

function onFileChange(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  if (!file.type.startsWith('image/')) {
    ElMessage.warning('请选择图片文件')
    return
  }
  const reader = new FileReader()
  reader.onload = () => {
    imageDataUrl.value = (reader.result as string) ?? ''
  }
  reader.readAsDataURL(file)
  // 允许重复选择同一文件
  input.value = ''
}

function clearImage() {
  imageDataUrl.value = ''
}

async function onToggleVoice() {
  if (recording.value) {
    stopRecording()
  } else {
    await startRecording()
  }
}

async function startRecording() {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    ElMessage.error('当前浏览器不支持录音')
    return
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
      ? 'audio/webm;codecs=opus'
      : MediaRecorder.isTypeSupported('audio/mp4')
        ? 'audio/mp4'
        : ''
    const rec = mime
      ? new MediaRecorder(stream, { mimeType: mime })
      : new MediaRecorder(stream)
    audioChunks.value = []
    rec.ondataavailable = (ev) => {
      if (ev.data.size > 0) audioChunks.value.push(ev.data)
    }
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop())
      recording.value = false
      const blob = new Blob(audioChunks.value, {
        type: rec.mimeType || 'audio/webm',
      })
      audioChunks.value = []
      if (blob.size === 0) return
      await submitVoice(blob, rec.mimeType)
    }
    mediaRecorder.value = rec
    rec.start()
    recording.value = true
  } catch {
    ElMessage.error('无法访问麦克风，请检查浏览器权限')
  }
}

function stopRecording() {
  mediaRecorder.value?.stop()
}

async function submitVoice(blob: Blob, mime: string) {
  const ext = mime.includes('mp4') ? 'mp4' : 'webm'
  try {
    const res = await voiceInteract(blob, `recording.${ext}`)
    if (res.transcript) {
      draft.value = res.transcript
    }
    if (res.audio_base64) {
      const audio = new Audio(`data:audio/mpeg;base64,${res.audio_base64}`)
      audio.play().catch(() => {})
    }
    if (!res.reply && res.transcript) {
      ElMessage.warning('已识别语音，但生成回复失败，请重试')
    }
  } catch {
    // 后端 503 等错误已由 http 拦截器统一提示
  }
}

async function onModelChange(val: string) {
  const conv = store.current
  if (conv && conv.model !== val) {
    await updateConversation(conv.id, { model: val })
    conv.model = val
  }
}

async function onReasoningChange(val: string) {
  const conv = store.current
  if (conv && conv.reasoning_level !== val) {
    await updateConversation(conv.id, { reasoning_level: val })
    conv.reasoning_level = val
  }
}

async function onSend() {
  const content = draft.value.trim()
  const img = imageDataUrl.value || null
  if (!content && !img) return
  sending.value = true
  // 立即清空输入框与图片，避免等待整段回复结束才清空
  draft.value = ''
  imageDataUrl.value = ''
  try {
    await store.send(content, img)
  } finally {
    sending.value = false
  }
}

async function onApprove() {
  await store.approve(false)
}

async function onReject() {
  await store.approve(true)
}

onMounted(async () => {
  await store.loadAll()
  await store.loadInitialConversation()
  try {
    modelOptions.value = await listModels()
    if (!modelId.value && modelOptions.value.length) {
      modelId.value = modelOptions.value[0]
    }
  } catch {
    modelOptions.value = []
  }
})
</script>

<style scoped>
.conversation-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
}

/* 上：标题 */
.panel-header {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 48px;
  padding: 0 12px;
  border-bottom: 1px solid var(--el-border-color-light);
  box-sizing: border-box;
}
.panel-title {
  font-weight: 600;
  font-size: 14px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  margin-right: 8px;
}

/* 中：内容 */
.message-area {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px;
}
.empty {
  color: var(--el-text-color-secondary);
  text-align: center;
  margin-top: 24px;
  font-size: 13px;
}
.message {
  display: flex;
  margin-bottom: 12px;
}
.message.user {
  justify-content: flex-end;
}
.bubble {
  max-width: 85%;
  padding: 8px 12px;
  border-radius: 10px;
  font-size: 14px;
  word-break: break-word;
}
.message.user .bubble {
  background: var(--el-color-primary);
  color: #fff;
}
.message.assistant .bubble {
  background: var(--el-fill-color);
}
.bubble-content {
  white-space: pre-wrap;
}
/* 正在回复的动态点 */
.typing-indicator {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 4px;
}
.typing-indicator i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--el-text-color-secondary);
  animation: typing-bounce 1.2s infinite ease-in-out;
}
.typing-indicator i:nth-child(2) {
  animation-delay: 0.15s;
}
.typing-indicator i:nth-child(3) {
  animation-delay: 0.3s;
}
@keyframes typing-bounce {
  0%,
  60%,
  100% {
    transform: translateY(0);
    opacity: 0.4;
  }
  30% {
    transform: translateY(-4px);
    opacity: 1;
  }
}
.message-image {
  display: block;
  max-width: 220px;
  max-height: 220px;
  border-radius: 6px;
  margin-top: 6px;
}

/* 工具调用 */
.tool-calls {
  margin-bottom: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.tool-call {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  padding: 4px 8px;
  background: var(--el-bg-color);
  font-size: 12px;
}
.tool-call-name {
  color: var(--el-color-primary);
  font-weight: 500;
}
.tool-call-output {
  margin-top: 2px;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  word-break: break-all;
}
.tool-call-output.pending {
  color: var(--el-text-color-placeholder);
}
.citations {
  margin-top: 4px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.citation {
  border-left: 3px solid var(--el-color-primary);
  padding: 6px 10px;
  background: var(--el-bg-color);
  border-radius: 4px;
}
.citation-doc {
  font-size: 12px;
  font-weight: 500;
  color: var(--el-color-primary);
  margin-bottom: 2px;
}
.citation-content {
  font-size: 12px;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  word-break: break-all;
}

/* 思考过程 */
.reasoning {
  margin-bottom: 8px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  overflow: hidden;
}
.reasoning-header {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  user-select: none;
}
.reasoning-header:hover {
  background: var(--el-fill-color-light);
}
.reasoning-arrow {
  font-size: 12px;
}
.reasoning-body {
  padding: 6px 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: pre-wrap;
  border-top: 1px solid var(--el-border-color-lighter);
  max-height: 240px;
  overflow-y: auto;
}

.elapsed {
  margin-top: 4px;
  font-size: 11px;
  color: var(--el-text-color-placeholder);
}

/* L1 章节卡片 */
.chapter-card {
  border: 1px solid var(--el-color-primary-light-7);
  border-left: 3px solid var(--el-color-primary);
  border-radius: 6px;
  overflow: hidden;
  background: var(--el-bg-color);
}
.chapter-header {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 10px;
  font-size: 13px;
  font-weight: 500;
  color: var(--el-color-primary);
  cursor: pointer;
  user-select: none;
}
.chapter-header:hover {
  background: var(--el-color-primary-light-9);
}
.chapter-body {
  padding: 8px 12px;
  font-size: 14px;
  line-height: 1.8;
  color: var(--el-text-color-primary);
  white-space: pre-wrap;
  word-break: break-word;
  border-top: 1px solid var(--el-border-color-lighter);
  max-height: 480px;
  overflow-y: auto;
}

/* 下：输入框 */
.input-box {
  flex-shrink: 0;
  margin: 0 12px 12px;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  background: var(--el-bg-color);
  padding: 8px;
  transition: border-color 0.2s;
}
.input-box:focus-within {
  border-color: var(--el-color-primary);
}
.input-textarea :deep(.el-textarea__inner) {
  border: none;
  box-shadow: none;
  padding: 2px 4px;
  background: transparent;
  resize: none;
}
.input-textarea :deep(.el-textarea__inner:focus) {
  box-shadow: none;
}
.input-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 6px;
  gap: 8px;
}
.toolbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}
.tool-btn {
  padding: 4px;
  font-size: 18px;
}
.tool-btn.is-recording {
  color: var(--el-color-danger);
}
.hidden-input {
  display: none;
}
.image-preview {
  position: relative;
  display: inline-block;
  margin-top: 6px;
}
.image-preview img {
  display: block;
  max-width: 160px;
  max-height: 120px;
  border-radius: 6px;
  border: 1px solid var(--el-border-color);
}
.image-remove {
  position: absolute;
  top: -8px;
  right: -8px;
  background: var(--el-color-danger);
  color: #fff;
  border-radius: 50%;
  padding: 2px;
  font-size: 12px;
  cursor: pointer;
}
.workspace-display {
  font-size: 13px;
  color: var(--el-text-color-regular);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 84px;
}
.agent-display {
  font-size: 13px;
  color: var(--el-color-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 180px;
}
.tool-select,
.reasoning-select {
  width: 130px;
}
.send-btn {
  width: 36px;
  height: 36px;
  flex-shrink: 0;
}
.approval-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 12px 8px;
  padding: 8px 12px;
  border: 1px solid var(--el-color-warning-light-5);
  background: var(--el-color-warning-light-9);
  border-radius: 8px;
}
.approval-tip {
  font-size: 13px;
  color: var(--el-color-warning);
  margin-right: 4px;
}
</style>
