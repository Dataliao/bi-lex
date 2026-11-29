<script setup lang="ts">
import { computed, onMounted } from 'vue'

import { useHealthStore } from '@/modules/health/store'
import { useLexiconStore } from '@/modules/lexicon/store'

/**
 * 词典卡：告诉使用者"检索层到底有没有东西"，并给一个按钮把词典建起来。
 *
 * 为什么放在测试台里：空词典的现场表现是"模型答得像瞎猜"，
 * 而召回面板只会显示 0 条命中 —— 不知道的人会去调 prompt，其实是词典没建。
 */
const lexicon = useLexiconStore()
const health = useHealthStore()

/** 构建会换快照号，顶栏那个"快照 #N"必须跟着变，否则会以为没生效。 */
async function build(): Promise<void> {
  await lexicon.build()
  if (!lexicon.buildError) void health.refresh()
}

const snapshotLabel = computed(() => {
  const id = lexicon.status?.snapshot_id
  return id == null ? '未构建' : `快照 #${id}`
})

const statusClass = computed(() => {
  if (lexicon.state === 'error') return 'wb-pill--bad'
  if (lexicon.ready) return 'wb-pill--ok'
  return 'wb-pill--warn'
})

const statusText = computed(() => {
  if (lexicon.state === 'error') return '不可读'
  if (lexicon.ready) return snapshotLabel.value
  return '空词典'
})

const builtAt = computed(() => {
  const raw = lexicon.status?.built_at
  if (!raw) return '—'
  return raw.replace('T', ' ').slice(5, 19)
})

const hint = computed(() => {
  if (lexicon.state === 'error') return lexicon.error ?? '读不到词典状态'
  if (lexicon.ready) return `候选 ${lexicon.candidateCount} 条待审核；重建会补齐画像里新出现的列`
  if (lexicon.builtButNotPromoted) {
    return '已构建但全部是 candidate（不可检索）：勾选"同时放行"后重建，或走人工审核'
  }
  return '检索为空，生成的 SQL 只能靠 schema 硬猜 —— 点下方「构建词典」建一次'
})

onMounted(() => {
  void lexicon.refresh()
})
</script>

<template>
  <div class="wb-card lexicon">
    <div class="wb-card__head">
      <span class="wb-card__title">
        词典
        <span class="wb-pill" :class="statusClass">{{ statusText }}</span>
      </span>
      <button class="lexicon__refresh" type="button" title="重新读取状态" @click="lexicon.refresh()">
        刷新
      </button>
    </div>

    <div class="wb-card__body lexicon__body">
      <dl class="lexicon__grid">
        <div>
          <dt>条目</dt>
          <dd>{{ lexicon.status?.entity_count ?? 0 }}</dd>
        </div>
        <div>
          <dt>别名</dt>
          <dd>{{ lexicon.status?.alias_count ?? 0 }}</dd>
        </div>
        <div>
          <dt>候选</dt>
          <dd :class="{ 'wb-warn': lexicon.candidateCount > 0 }">{{ lexicon.candidateCount }}</dd>
        </div>
      </dl>
      <p class="wb-muted lexicon__built">构建于 {{ builtAt }}</p>

      <p class="lexicon__hint" :class="{ 'wb-warn': !lexicon.ready }">{{ hint }}</p>

      <div class="lexicon__actions">
        <el-button
          type="primary"
          size="small"
          :loading="lexicon.building"
          @click="build()"
        >
          {{ lexicon.building ? '构建中…' : lexicon.ready ? '重建词典' : '构建词典' }}
        </el-button>
        <el-checkbox v-model="lexicon.promote" size="small" :disabled="lexicon.building">
          同时放行候选
        </el-checkbox>
      </div>
      <p class="wb-muted lexicon__note">
        放行 = 开发期直通（candidate → active）。生产环境取消勾选，放行走人工审核。
      </p>

      <div v-if="lexicon.lastBuild" class="lexicon__result">
        <span class="wb-ok">
          快照 #{{ lexicon.lastBuild.snapshot_id }} · {{ lexicon.lastBuild.entity_count }} 条
        </span>
        <span class="wb-muted">
          新建 {{ lexicon.lastBuild.created }} / 放行 {{ lexicon.lastBuild.promoted }} / 别名 +{{
            lexicon.lastBuild.aliases_added
          }}
          · {{ (lexicon.lastBuild.duration_ms / 1000).toFixed(1) }}s
        </span>
      </div>

      <el-alert
        v-if="lexicon.buildError"
        class="lexicon__error"
        type="error"
        :closable="false"
        show-icon
        :title="lexicon.buildError"
      />
    </div>
  </div>
</template>

<style scoped>
.lexicon__refresh {
  border: none;
  background: none;
  padding: 0;
  color: var(--wb-text-muted);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
}

.lexicon__refresh:hover {
  color: var(--wb-accent);
}

.lexicon__body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 16px 14px;
}

.lexicon__grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin: 0;
}

.lexicon__built {
  margin: -4px 0 0;
}

.lexicon__grid dt {
  font-size: 11px;
  color: var(--wb-text-muted);
}

.lexicon__grid dd {
  margin: 2px 0 0;
  font-size: 15px;
  font-family: var(--wb-mono);
  color: var(--wb-text);
}

.lexicon__hint {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--wb-text-secondary);
}

.lexicon__actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.lexicon__note {
  margin: 0;
  line-height: 1.4;
}

.lexicon__result {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border-radius: var(--wb-radius-sm);
  background: var(--wb-ok-soft);
  font-size: 12px;
}

.lexicon__error {
  margin-top: 2px;
}
</style>
