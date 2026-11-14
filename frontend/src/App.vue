<script setup lang="ts">
import { onMounted } from 'vue'
import { RouterView } from 'vue-router'

import { useHealthStore } from '@/stores/health'
import { useSettingsStore } from '@/stores/settings'

const health = useHealthStore()
const settings = useSettingsStore()

onMounted(() => {
  void health.refresh()
})
</script>

<template>
  <div class="shell">
    <header class="shell__head">
      <div class="shell__brand">
        <span class="shell__logo">bi-lex</span>
        <span class="shell__sub">SQL 生成测试台</span>
      </div>

      <div class="shell__right">
        <label class="shell__toggle">
          <el-switch v-model="settings.useVector" size="small" />
          <span>向量召回</span>
        </label>

        <button
          class="shell__health"
          type="button"
          :title="
            health.state === 'success' && health.data
              ? `${health.data.version} · 快照 ${health.data.snapshot_id ?? '无'} · 点击刷新`
              : '点击重试连接'
          "
          :aria-label="health.state === 'success' ? '服务正常，点击刷新' : '服务未连接，点击重试'"
          @click="health.refresh()"
        >
          <span class="dot" :class="`dot--${health.state === 'success' ? 'ok' : health.state === 'error' ? 'bad' : 'idle'}`" />
          <span class="shell__health-text">
            <template v-if="health.state === 'success' && health.data">
              {{ health.data.version }} · 快照 {{ health.data.snapshot_id ?? '无' }}
            </template>
            <template v-else-if="health.state === 'loading'">连接中…</template>
            <template v-else>服务未连接</template>
          </span>
          <!-- 窄屏只剩状态点会变成一个没有含义的圆圈，补一个最短标签 -->
          <span class="shell__health-short">
            {{ health.state === 'success' ? '在线' : health.state === 'loading' ? '…' : '离线' }}
          </span>
        </button>
      </div>
    </header>

    <div v-if="health.state === 'error'" class="shell__banner">
      <strong>后端不可达</strong>
      <span>{{ health.error }}</span>
      <span class="wb-mono shell__banner-cmd">./.venv/Scripts/python.exe -m uvicorn api.main:app --port 5055</span>
    </div>
    <div v-else-if="health.llmMissing" class="shell__banner shell__banner--warn">
      <strong>模型未配置</strong>
      <span>LLM_API_KEY / LLM_MODEL 为空，只能走确定性复用路径，生成会失败。</span>
    </div>

    <main class="shell__body">
      <RouterView />
    </main>
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.shell__head {
  display: flex;
  align-items: center;
  gap: var(--wb-gap-lg);
  padding: 0 20px;
  height: 52px;
  flex: 0 0 auto;
  background: var(--wb-surface);
  border-bottom: 1px solid var(--wb-border);
}

.shell__brand {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.shell__logo {
  font-size: 15px;
  font-weight: 500;
  letter-spacing: 0.2px;
}

.shell__sub {
  font-size: 12px;
  color: var(--wb-text-muted);
}

.shell__right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: var(--wb-gap);
}

.shell__toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--wb-text-secondary);
  cursor: pointer;
  white-space: nowrap;
}

.shell__health {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid var(--wb-border);
  border-radius: 999px;
  background: var(--wb-surface-sunken);
  color: var(--wb-text-secondary);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
}

.shell__health:hover {
  border-color: var(--wb-border-strong);
}

/* 短标签只在窄屏出现，宽屏用完整版本与快照号 */
.shell__health-short {
  display: none;
  white-space: nowrap;
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--wb-text-muted);
}

.dot--ok {
  background: var(--wb-ok);
}

.dot--bad {
  background: var(--wb-bad);
}

.shell__banner {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 20px;
  font-size: 12.5px;
  color: var(--wb-bad);
  background: var(--wb-bad-soft);
  border-bottom: 1px solid var(--wb-border);
}

.shell__banner--warn {
  color: var(--wb-warn);
  background: var(--wb-warn-soft);
}

.shell__banner-cmd {
  margin-left: auto;
  padding: 2px 8px;
  background: var(--wb-surface);
  border-radius: var(--wb-radius-sm);
  color: var(--wb-text-secondary);
}

.shell__body {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
}

/* 窄屏：顶栏只保留能认出来的信息，长文本一律收起 —— 挤成竖排比隐藏更糟 */
@media (max-width: 720px) {
  .shell__head {
    gap: 10px;
    padding: 0 12px;
  }

  .shell__sub {
    display: none;
  }

  .shell__toggle span {
    display: none;
  }

  .shell__health {
    padding: 6px 8px;
  }

  .shell__health-text {
    display: none;
  }

  .shell__health-short {
    display: inline;
  }
}
</style>
