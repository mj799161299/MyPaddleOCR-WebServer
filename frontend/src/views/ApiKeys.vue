<template>
  <div class="api-keys-page">
    <van-nav-bar title="API keys" left-arrow @click-left="goBack" fixed placeholder />

    <div class="page-body">
      <h1 class="page-title">API keys</h1>

      <p class="page-desc">
        列表内是你的全部 API key。API key 仅在创建时可见可复制，请妥善保存。
        不要与他人共享你的 API key，或将其暴露在浏览器或其他客户端代码中。
        为了保护你的帐户安全，我们可能会自动禁用我们发现已公开泄露的 API key。
      </p>

      <div class="keys-table" v-if="keys.length > 0">
        <div class="keys-table-header">
          <div>名称</div>
          <div v-if="isAdmin">用户</div>
          <div>Key</div>
          <div>创建日期</div>
          <div>最新使用</div>
          <div>过期时间</div>
          <div></div>
        </div>
        <div v-for="k in keys" :key="k.id" class="keys-table-row" :class="{ 'row-disabled': !k.is_active }">
          <div class="cell-name">{{ k.name }}</div>
          <div v-if="isAdmin" class="cell-user">{{ k.username || '—' }}</div>
          <div class="cell-key">
            <code :title="k.key_prefix">{{ k.key_prefix }}…</code>
            <van-icon
              v-if="k.is_active"
              name="success"
              color="#07c160"
              size="14"
              style="margin-left:4px"
            />
            <van-tag v-else type="warning" size="mini" style="margin-left:4px">已禁用</van-tag>
          </div>
          <div class="cell-date">{{ formatDate(k.created_at) }}</div>
          <div class="cell-date">{{ k.last_used_at ? formatDate(k.last_used_at) : '—' }}</div>
          <div class="cell-expires">
            <template v-if="!k.expires_at">
              <span class="text-muted">永不过期</span>
            </template>
            <template v-else-if="k.is_expired">
              <van-tag type="danger" size="mini">已过期</van-tag>
              <span class="cell-date-small">{{ formatDate(k.expires_at) }}</span>
            </template>
            <template v-else>
              <span :class="{ 'text-warn': isExpiringSoon(k.expires_at) }">
                {{ formatDate(k.expires_at) }}
                <van-tag v-if="isExpiringSoon(k.expires_at)" type="warning" size="mini" style="margin-left:4px">
                  即将过期
                </van-tag>
              </span>
            </template>
          </div>
          <div class="cell-actions">
            <van-icon name="edit" @click="openEdit(k)" />
            <van-icon name="delete-o" @click="confirmDelete(k)" />
          </div>
        </div>
      </div>
      <van-empty v-else description="暂无 API key，点击下方按钮创建" />

      <div class="page-footer">
        <van-button type="default" round @click="openCreate">创建 API key</van-button>
      </div>
    </div>

    <!-- ========== 创建弹窗 ========== -->
    <van-dialog
      v-model:show="showCreate"
      title="创建 API key"
      show-cancel-button
      :before-close="onCreateClose"
      close-on-click-overlay
    >
      <div class="dialog-body">
        <van-field
          v-model="form.name"
          label="名称"
          placeholder="如: My MacBook"
          maxlength="100"
          show-word-limit
          autofocus
        />
        <van-cell title="权限">
          <template #value>
            <van-checkbox-group v-model="form.scopes" direction="horizontal">
              <van-checkbox name="ocr:read">读</van-checkbox>
              <van-checkbox name="ocr:write">写</van-checkbox>
              <van-checkbox v-if="isAdmin" name="admin">管理</van-checkbox>
            </van-checkbox-group>
          </template>
        </van-cell>
        <van-cell title="过期时间">
          <template #value>
            <van-radio-group v-model="form.expiresChoice" direction="vertical">
              <van-radio name="never">永不过期</van-radio>
              <van-radio name="7">7 天后过期</van-radio>
              <van-radio name="30">30 天后过期</van-radio>
              <van-radio name="90">90 天后过期</van-radio>
              <van-radio name="365">1 年后过期</van-radio>
              <van-radio name="custom">自定义日期</van-radio>
            </van-radio-group>
            <div v-if="form.expiresChoice === 'custom'" style="margin-top:8px">
              <van-field
                v-model="form.customDate"
                label="日期"
                placeholder="点击选择"
                readonly
                is-link
                @click="showDatePicker = true"
              />
            </div>
          </template>
        </van-cell>
      </div>
    </van-dialog>

    <!-- 日期选择器 -->
    <van-popup v-model:show="showDatePicker" position="bottom" round>
      <van-date-picker
        v-model="form.customDateParts"
        :title="'选择过期日期'"
        :min-date="minDate"
        @confirm="onDateConfirm"
        @cancel="showDatePicker = false"
      />
    </van-popup>

    <!-- ========== 创建成功：显示完整 key（仅此一次） ========== -->
    <van-dialog
      v-model:show="showNewKey"
      title="请复制你的 API key"
      :show-confirm-button="false"
      close-on-click-overlay
    >
      <div class="new-key-dialog">
        <p class="warn-text">⚠ 关闭后将无法再次查看，请立即复制</p>
        <div class="new-key-box">
          <code>{{ newKeyValue }}</code>
          <van-button type="primary" size="small" @click="copyNewKey">
            {{ copyBtnText }}
          </van-button>
        </div>
        <p class="hint-text">
          在 MCP 客户端配置里使用，例如 OpenCode（<b>记得加 "Bearer " 前缀</b>）：
        </p>
        <pre class="code-block">"headers": {
  "Authorization": "Bearer {{ newKeyValue }}"
}</pre>
        <div class="new-key-actions">
          <van-button block @click="closeNewKey">我已复制，关闭</van-button>
        </div>
      </div>
    </van-dialog>

    <!-- ========== 编辑弹窗 ========== -->
    <van-dialog
      v-model:show="showEdit"
      title="编辑 API key"
      show-cancel-button
      :before-close="onEditClose"
    >
      <div class="dialog-body">
        <van-field
          v-model="editForm.name"
          label="名称"
          maxlength="100"
          show-word-limit
        />
        <van-cell title="状态">
          <template #value>
            <van-switch v-model="editForm.is_active" />
          </template>
        </van-cell>
        <div class="edit-info">
          <div>创建：{{ editForm.created_at }}</div>
          <div>过期：{{ editForm.expires_at || '永不过期' }}</div>
        </div>
      </div>
    </van-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { showSuccessToast, showFailToast, showDialog } from 'vant'
import { useUserStore } from '../stores/user'
import api from '../api'

const router = useRouter()
const userStore = useUserStore()
const isAdmin = computed(() => userStore.userInfo?.role === 'admin')

// ---- 状态 ----
const keys = ref([])
const showCreate = ref(false)
const showNewKey = ref(false)
const showEdit = ref(false)
const showDatePicker = ref(false)

const newKeyValue = ref('')
const copyBtnText = ref('复制')

const minDate = computed(() => {
  const d = new Date()
  d.setDate(d.getDate() + 1)  // 最早明天
  return d
})

const form = reactive({
  name: '',
  scopes: ['ocr:read', 'ocr:write'],
  expiresChoice: 'never',
  customDate: '',
  customDateParts: [],
})

const editForm = reactive({
  id: null,
  name: '',
  is_active: true,
  created_at: '',
  expires_at: '',
})

// ---- 工具函数 ----
function formatDate(s) {
  if (!s) return '—'
  const d = new Date(s)
  if (isNaN(d.getTime())) return '—'
  return d.toLocaleString('zh-CN', { hour12: false })
}

function isExpiringSoon(expiresAt) {
  if (!expiresAt) return false
  const ms = new Date(expiresAt) - Date.now()
  return ms > 0 && ms < 7 * 24 * 60 * 60 * 1000  // 7 天内
}

function goBack() {
  router.push('/')
}

// ---- 加载列表 ----
async function loadKeys() {
  try {
    const res = await api.get('/api/keys')
    keys.value = res.data.keys || []
  } catch (e) {
    showFailToast('加载 API keys 失败')
  }
}

// ---- 创建 ----
function resetForm() {
  form.name = ''
  form.scopes = ['ocr:read', 'ocr:write']
  form.expiresChoice = 'never'
  form.customDate = ''
  form.customDateParts = []
}

function openCreate() {
  resetForm()
  showCreate.value = true
}

function onDateConfirm({ selectedValues }) {
  form.customDate = selectedValues.join('-')
  showDatePicker.value = false
}

function onCreateClose(action) {
  if (action === 'confirm') {
    // 校验
    if (!form.name.trim()) {
      showFailToast('请填写名称')
      return false
    }
    if (form.scopes.length === 0) {
      showFailToast('至少选择一个权限')
      return false
    }
    if (form.expiresChoice === 'custom' && !form.customDate) {
      showFailToast('请选择过期日期')
      return false
    }
    doCreate()
    return false  // 不自动关闭，等 doCreate 完成
  }
  return true
}

async function doCreate() {
  const body = {
    name: form.name.trim(),
    scopes: form.scopes,
  }
  if (form.expiresChoice === 'never') {
    // 不传 expires_*
  } else if (form.expiresChoice === 'custom') {
    body.expires_at = form.customDate + 'T23:59:59'
  } else {
    body.expires_in_days = parseInt(form.expiresChoice)
  }
  try {
    const res = await api.post('/api/keys', body)
    showCreate.value = false
    newKeyValue.value = res.data.key
    showNewKey.value = true
    loadKeys()
  } catch (e) {
    showFailToast(e.response?.data?.detail || '创建失败')
  }
}

async function copyNewKey() {
  try {
    await navigator.clipboard.writeText(newKeyValue.value)
    copyBtnText.value = '已复制 ✓'
    showSuccessToast('已复制到剪贴板')
    setTimeout(() => { copyBtnText.value = '复制' }, 2000)
  } catch (e) {
    // 降级：选中文本
    showFailToast('复制失败，请手动选择')
  }
}

function closeNewKey() {
  showNewKey.value = false
  newKeyValue.value = ''
}

// ---- 编辑 ----
function openEdit(k) {
  editForm.id = k.id
  editForm.name = k.name
  editForm.is_active = k.is_active
  editForm.created_at = formatDate(k.created_at)
  editForm.expires_at = k.expires_at ? formatDate(k.expires_at) : '永不过期'
  showEdit.value = true
}

async function doEdit() {
  if (!editForm.name.trim()) {
    showFailToast('请填写名称')
    return
  }
  try {
    await api.patch(`/api/keys/${editForm.id}`, {
      name: editForm.name.trim(),
      is_active: editForm.is_active,
    })
    showSuccessToast('已更新')
    showEdit.value = false
    loadKeys()
  } catch (e) {
    showFailToast(e.response?.data?.detail || '更新失败')
  }
}

function onEditClose(action) {
  if (action === 'confirm') {
    doEdit()
    return false  // 不自动关闭，等 doEdit 完成后手动关
  }
  return true
}

// ---- 删除 ----
function confirmDelete(k) {
  showDialog({
    title: '删除 API key',
    message: `确定要删除 "${k.name}" 吗？此操作不可恢复，使用此 key 的 MCP 客户端将立即无法连接。`,
    showCancelButton: true,
  }).then(async () => {
    try {
      await api.delete(`/api/keys/${k.id}`)
      showSuccessToast('已删除')
      loadKeys()
    } catch (e) {
      showFailToast(e.response?.data?.detail || '删除失败')
    }
  }).catch(() => {})
}

onMounted(() => {
  loadKeys()
})
</script>

<style scoped>
.api-keys-page {
  min-height: 100vh;
  background: #000;
  color: #fff;
}

.api-keys-page :deep(.van-nav-bar) {
  background: #000;
  color: #fff;
}

.api-keys-page :deep(.van-nav-bar__title),
.api-keys-page :deep(.van-nav-bar__text),
.api-keys-page :deep(.van-icon-arrow-left) {
  color: #fff;
}

.page-body {
  padding: 24px 24px 100px 24px;
  max-width: 1100px;
  margin: 0 auto;
}

.page-title {
  font-size: 36px;
  font-weight: 700;
  color: #fff;
  margin: 24px 0 16px 0;
  letter-spacing: -0.5px;
}

.page-desc {
  font-size: 14px;
  color: #b0b0b0;
  line-height: 1.7;
  margin-bottom: 32px;
  max-width: 800px;
}

.keys-table {
  background: #1a1a1a;
  border-radius: 8px;
  overflow: hidden;
  margin-bottom: 32px;
}

.keys-table-header,
.keys-table-row {
  display: grid;
  grid-template-columns: 1.2fr 1fr 1.5fr 1.2fr 1.2fr 1.5fr 80px;
  align-items: center;
  padding: 16px 20px;
  gap: 12px;
  font-size: 13px;
}

.keys-table-header {
  background: #1a1a1a;
  border-bottom: 1px solid #2a2a2a;
  color: #b0b0b0;
  font-weight: 500;
  font-size: 12px;
}

.keys-table-row {
  border-bottom: 1px solid #2a2a2a;
  color: #e0e0e0;
  transition: background 0.15s;
}

.keys-table-row:hover {
  background: #222;
}

.keys-table-row:last-child {
  border-bottom: none;
}

.keys-table-row.row-disabled {
  opacity: 0.55;
}

.cell-name {
  font-weight: 500;
  color: #fff;
}

.cell-user {
  color: #b0b0b0;
  font-size: 12px;
}

.cell-key code {
  font-family: 'SF Mono', Monaco, 'Cascadia Code', monospace;
  font-size: 12px;
  color: #e0e0e0;
  background: #0f0f0f;
  padding: 3px 8px;
  border-radius: 4px;
  border: 1px solid #2a2a2a;
}

.cell-date {
  color: #b0b0b0;
  font-size: 12px;
}

.cell-date-small {
  color: #888;
  font-size: 11px;
  margin-left: 4px;
}

.cell-expires .text-muted {
  color: #666;
  font-size: 12px;
}

.cell-expires .text-warn {
  color: #ff9500;
}

.cell-actions {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
  font-size: 16px;
  color: #b0b0b0;
}

.cell-actions .van-icon {
  cursor: pointer;
  transition: color 0.15s;
}

.cell-actions .van-icon:hover {
  color: #fff;
}

.page-footer {
  display: flex;
  justify-content: flex-start;
}

.page-footer :deep(.van-button--default) {
  background: #fff;
  color: #000;
  border-color: #fff;
  font-weight: 500;
  padding: 0 24px;
}

.page-footer :deep(.van-button--default:hover) {
  background: #e0e0e0;
}

/* 弹窗样式（深色） */
.dialog-body {
  padding: 16px 0;
  background: #1a1a1a;
  color: #fff;
}

.dialog-body :deep(.van-cell),
.dialog-body :deep(.van-field) {
  background: #1a1a1a;
  color: #fff;
}

.dialog-body :deep(.van-cell__title),
.dialog-body :deep(.van-field__label) {
  color: #b0b0b0;
}

.dialog-body :deep(.van-field__control) {
  color: #fff;
}

.dialog-body :deep(.van-field__placeholder) {
  color: #666;
}

.dialog-body :deep(.van-checkbox__label) {
  color: #fff;
}

.dialog-body :deep(.van-radio__label) {
  color: #fff;
}

.dialog-body :deep(.van-switch) {
  background: #444;
}

.dialog-body :deep(input[type='text']) {
  color: #fff !important;
}

.edit-info {
  padding: 12px 16px;
  font-size: 12px;
  color: #888;
  border-top: 1px solid #2a2a2a;
}

/* 创建成功弹窗 */
.new-key-dialog {
  padding: 24px;
  background: #1a1a1a;
  color: #fff;
}

.warn-text {
  color: #ff9500;
  font-size: 13px;
  font-weight: 500;
  margin-bottom: 12px;
  text-align: center;
}

.new-key-box {
  background: #0f0f0f;
  border: 1px solid #ff9500;
  border-radius: 8px;
  padding: 12px;
  margin-bottom: 16px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.new-key-box code {
  font-family: 'SF Mono', Monaco, monospace;
  font-size: 13px;
  color: #fff;
  flex: 1;
  word-break: break-all;
  user-select: all;
}

.hint-text {
  color: #b0b0b0;
  font-size: 12px;
  margin-bottom: 8px;
}

.code-block {
  background: #0a0a0a;
  border: 1px solid #2a2a2a;
  border-radius: 6px;
  padding: 10px 12px;
  font-family: 'SF Mono', Monaco, monospace;
  font-size: 11px;
  color: #b0b0b0;
  margin: 0 0 16px 0;
  white-space: pre-wrap;
  word-break: break-all;
}

.new-key-actions {
  display: flex;
  gap: 8px;
}

.new-key-actions :deep(.van-button) {
  background: #fff;
  color: #000;
  border-color: #fff;
}

.new-key-actions :deep(.van-button:hover) {
  background: #e0e0e0;
}

/* 通用 van-dialog 标题/背景 — 全部加 .api-keys-page 父作用域，避免污染其他页面 */
.api-keys-page :deep(.van-dialog__header) {
  background: #1a1a1a;
  color: #fff;
  border-bottom: 1px solid #2a2a2a;
}

.api-keys-page :deep(.van-dialog) {
  background: #1a1a1a;
  color: #fff;
}

.api-keys-page :deep(.van-dialog__message) {
  color: #b0b0b0;
}

.api-keys-page :deep(.van-button--large.van-button--default) {
  background: #1a1a1a;
  color: #fff;
  border-color: #2a2a2a;
}

.api-keys-page :deep(.van-popup) {
  background: #1a1a1a;
}

.api-keys-page :deep(.van-date-picker) {
  background: #1a1a1a;
}
</style>
