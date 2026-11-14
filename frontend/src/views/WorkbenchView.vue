<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import ChainFlow from '@/components/ChainFlow.vue'
import HistoryPanel from '@/components/HistoryPanel.vue'
import LexiconPanel from '@/components/LexiconPanel.vue'
import PromptPanel from '@/components/PromptPanel.vue'
import RecallPanel from '@/components/RecallPanel.vue'
import ResultTable from '@/components/ResultTable.vue'
import SqlPanel from '@/components/SqlPanel.vue'
import StateBlock from '@/components/StateBlock.vue'
import { useDiagnosisStore } from '@/stores/diagnosis'
import { useHistoryStore } from '@/stores/history'

/**
 * 测试台 = 一次提问 + 一条链路的完整摊开。
 *
 * 这里刻意不做题库、不做批量回归、不做准确率判定：
 * 这个页面的问题是"这一次跑通了没有、模型看到了什么"，
 * 而不是"这批题对了多少"。后者属于回归流水线，混在一起会让前一个问题永远看不清。
 */
const diagnosis = useDiagnosisStore()
const history = useHistoryStore()

const draft = ref('')

const current = computed(() => diagnosis.current)
const canRun = computed(() => draft.value.trim().length >= 2 && !diagnosis.running)

const promptNote = computed(() => {
  if (!current.value) return undefined
  if (current.value.answer.path === 'deterministic') {
    return '本次命中确定性 SQL，没有调用模型，因此没有 Prompt —— 这是双路径的正常结果。'
  }
  if (current.value.prompt.total_chars === 0) {
    return '本轮没有构建出 Prompt：模型调用未发生或直接失败，先看上面的链路条与 SQL 面板。'
  }
  return undefined
})

const sqlNote = computed(() => {
  if (!current.value) return undefined
  if (current.value.answer.path === 'deterministic') return '本次走确定性复用，SQL 见候选表缓存。'
  return undefined
})

async function run(): Promise<void> {
  const text = draft.value.trim()
  if (text.length < 2) return
  await diagnosis.run(text)
  // 不弹 toast：结果卡片就在下面，再弹一个只会挡住输入框
  void history.load()
}

function clearAll(): void {
  draft.value = ''
  diagnosis.clear()
}

function rerunFromHistory(question: string): void {
  draft.value = question
  void run()
}

onMounted(() => {
  void history.load()
})
</script>

<template>
  <div class="bench">
    <section class="bench__main">
      <div class="wb-card bench__ask">
        <div class="bench__ask-row">
          <el-input
            v-model="draft"
            type="textarea"
            :rows="3"
            resize="none"
            maxlength="500"
            show-word-limit
            placeholder="直接输入中文业务问题，例如：近 30 天已付款订单的金额合计"
            @keydown.ctrl.enter="run()"
            @keydown.meta.enter="run()"
          />
          <div class="bench__ask-actions">
            <el-button type="primary" :disabled="!canRun" :loading="diagnosis.running" @click="run()">
              {{ diagnosis.running ? `运行中 ${diagnosis.elapsed}s` : '跑一次' }}
            </el-button>
            <el-button :disabled="diagnosis.running" @click="clearAll()">清空</el-button>
          </div>
        </div>
        <div class="bench__ask-meta">
          <span class="wb-muted">Ctrl / ⌘ + Enter 运行</span>
          <span class="wb-muted">每次都会真实调用模型，按一次问答计费</span>
        </div>
      </div>

      <div class="wb-card bench__flow">
        <ChainFlow
          :data="current"
          :running="diagnosis.running"
          :elapsed="diagnosis.elapsed"
        />
        <div v-if="current && current.flags.length > 0" class="bench__flags">
          <span v-for="(flag, i) in current.flags" :key="i" class="wb-pill wb-pill--warn">{{ flag }}</span>
        </div>
      </div>

      <div v-if="diagnosis.running" class="wb-card bench__panel">
        <StateBlock
          state="loading"
          :loading-text="`已等待 ${diagnosis.elapsed}s，单次 10~60 秒属正常`"
          min-height="220px"
        />
      </div>

      <StateBlock
        v-else-if="diagnosis.state === 'error'"
        class="wb-card bench__panel"
        state="error"
        :error="diagnosis.error"
        min-height="200px"
        @retry="diagnosis.rerun()"
      />

      <template v-else-if="current">
        <RecallPanel :recall="current.recall" />

        <PromptPanel :prompt="current.prompt" :empty-note="promptNote" />

        <SqlPanel :answer="current.answer" :empty-note="sqlNote" />

        <div class="wb-card bench__panel">
          <div class="wb-card__head">
            <span class="wb-card__title">
              执行结果
              <span class="wb-pill wb-pill--neutral">{{ current.answer.row_count }} 行</span>
            </span>
            <span class="wb-muted">
              列：{{ current.answer.columns.join(' · ') || '—' }}
            </span>
          </div>
          <div class="wb-card__body">
            <ResultTable :columns="current.answer.columns" :rows="current.answer.rows" />
          </div>
        </div>
      </template>

      <div v-else class="wb-card bench__panel bench__guide">
        <div class="wb-card__head">
          <span class="wb-card__title">跑一次之后会展开什么</span>
        </div>
        <div class="wb-card__body">
          <dl class="bench__guide-list">
            <dt>召回结果</dt>
            <dd>问题里的说法命中了哪些词条、取值与关系，进 Prompt 的又是哪几条。</dd>
            <dt>Prompt 注入内容</dt>
            <dd>真正发给模型的每一块文本：结构块、字段说明、取值对照、时间基准、问题。</dd>
            <dt>生成的 SQL</dt>
            <dd>模型原文，附带耗时、输入/输出 token、行数与执行错误。</dd>
            <dt>历史记录</dt>
            <dd>右下角保留每一次调用的成本，点开可看当时的 SQL 并重跑。</dd>
          </dl>
        </div>
      </div>
    </section>

    <aside class="bench__side">
      <LexiconPanel />
      <HistoryPanel @rerun="rerunFromHistory" />
    </aside>
  </div>
</template>

<style scoped>
.bench {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: var(--wb-gap);
  padding: var(--wb-gap);
  align-items: start;
}

.bench__main {
  display: flex;
  flex-direction: column;
  gap: var(--wb-gap);
  min-width: 0;
}

.bench__ask {
  padding: 12px 16px;
}

.bench__ask-row {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.bench__ask-actions {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 0 0 auto;
}

.bench__ask-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 8px;
}

.bench__flow {
  overflow: hidden;
}

.bench__flags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 8px 16px;
  border-top: 1px solid var(--wb-border);
  background: var(--wb-warn-soft);
}

.bench__panel {
  overflow: hidden;
}

.bench__guide-list {
  display: grid;
  grid-template-columns: 132px 1fr;
  gap: 8px 16px;
  margin: 0;
  font-size: 12.5px;
}

.bench__guide-list dt {
  color: var(--wb-text);
  font-weight: 500;
}

.bench__guide-list dd {
  margin: 0;
  color: var(--wb-text-secondary);
  line-height: 1.6;
}

.bench__side {
  position: sticky;
  top: var(--wb-gap);
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--wb-gap);
}

@media (max-width: 1100px) {
  .bench {
    grid-template-columns: minmax(0, 1fr);
  }

  .bench__side {
    position: static;
  }

  .bench__side :deep(.hist__list) {
    max-height: 320px;
  }
}

@media (max-width: 720px) {
  .bench__ask-row {
    flex-direction: column;
  }

  .bench__ask-actions {
    flex-direction: row;
    width: 100%;
  }

  .bench__guide-list {
    grid-template-columns: 1fr;
    gap: 2px;
  }

  .bench__guide-list dd {
    margin-bottom: 8px;
  }
}
</style>
