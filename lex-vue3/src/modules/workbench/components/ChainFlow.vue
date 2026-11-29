<script setup lang="ts">
import { computed } from 'vue'

import type { QueryResult } from '@/modules/workbench/api'
import { formatLatency } from '@/shared/utils/format'

/**
 * 全链路状态条。
 *
 * 存在的理由：这个页面要回答的是"链路通没通"，不是"答得准不准"。
 * 六环摆成一行，任何一环异常就地变色，比让人在四张卡片里拼线索快得多。
 *
 * 数值全部来自后端真实返回，不做估算 —— 拿不到就显示 `—`。
 * 「结构注入」那一环被删掉了：后端不再返回裁剪统计（那个模块随精简下线），
 * 留一个靠前端推算的数字比不显示更糟。
 */
type Tone = 'ok' | 'warn' | 'bad' | 'idle'

interface Step {
  key: string
  title: string
  value: string
  sub: string
  tone: Tone
}

const props = defineProps<{
  data: QueryResult | null
  running: boolean
  elapsed: number
}>()

const IDLE: Step[] = [
  { key: 'normalize', title: '归一化', value: '待运行', sub: '时间 / 量词 / 指纹', tone: 'idle' },
  { key: 'recall', title: '召回', value: '待运行', sub: '词典命中', tone: 'idle' },
  { key: 'prompt', title: 'Prompt', value: '待运行', sub: '拼装体量', tone: 'idle' },
  { key: 'generate', title: '生成', value: '待运行', sub: '模型 / 确定性', tone: 'idle' },
  { key: 'guard', title: '守卫', value: '待运行', sub: '只读与越权', tone: 'idle' },
  { key: 'execute', title: '执行', value: '待运行', sub: '行数与耗时', tone: 'idle' },
]

const steps = computed<Step[]>(() => {
  const data = props.data
  if (!data) return IDLE

  const a = data.answer
  const d = data.detail
  const tokens = a.token_in + a.token_out

  const recall = d?.recall
  const prompt = d?.prompt

  return [
    {
      key: 'normalize',
      title: '归一化',
      value: d ? (d.normalize.time_range?.label ?? '无相对时间') : '—',
      sub: `指纹 ${a.normalized_hash.slice(0, 8) || '—'}`,
      tone: 'ok',
    },
    {
      key: 'recall',
      title: '召回',
      value: recall ? `${recall.hit_count} 条` : `${a.hits.length} 条`,
      sub: recall
        ? `术语 ${recall.counts.terms} · 取值 ${recall.counts.values} · 关系 ${recall.counts.relations}`
        : '只拿到条目名',
      tone: (recall?.hit_count ?? a.hits.length) === 0 ? 'warn' : 'ok',
    },
    {
      key: 'prompt',
      title: 'Prompt',
      value: prompt ? `${prompt.total_chars} 字符` : `${a.prompt_chars} 字符`,
      sub: prompt ? `系统 ${prompt.system_chars} + ${prompt.blocks.length} 块` : '未取明细',
      tone: a.path === 'deterministic' ? 'idle' : a.prompt_chars > 0 ? 'ok' : 'warn',
    },
    {
      key: 'generate',
      title: '生成',
      value: a.path === 'deterministic' ? '确定性复用' : '模型生成',
      sub: `修复 ${a.repair_count} 次 · ${tokens.toLocaleString()} token`,
      tone: a.path === 'deterministic' ? 'warn' : a.repair_count > 0 ? 'warn' : 'ok',
    },
    {
      key: 'guard',
      title: '守卫',
      value: d ? (d.guard.ok ? '通过' : '拦截') : '—',
      sub: d?.guard.error ? String(d.guard.error).slice(0, 22) : '只读 / 白名单 / 超时',
      tone: d ? (d.guard.ok ? 'ok' : 'bad') : 'idle',
    },
    {
      key: 'execute',
      title: '执行',
      value: a.exec_ok ? `${a.row_count} 行` : (a.error_type ?? '失败'),
      sub: `${formatLatency(a.latency_ms)}`,
      tone: a.exec_ok ? 'ok' : 'bad',
    },
  ]
})
</script>

<template>
  <ol class="flow" :class="{ 'flow--running': running }">
    <li v-for="s in steps" :key="s.key" class="flow__step" :class="`flow__step--${s.tone}`">
      <div class="flow__head">
        <span class="flow__dot" aria-hidden="true" />
        <span class="flow__title">{{ s.title }}</span>
      </div>
      <span class="flow__value">{{ s.value }}</span>
      <span class="flow__sub">{{ s.sub }}</span>
    </li>
    <li v-if="running" class="flow__step flow__step--idle flow__step--live">
      <div class="flow__head">
        <span class="flow__dot" aria-hidden="true" />
        <span class="flow__title">运行中</span>
      </div>
      <span class="flow__value">{{ elapsed }}s</span>
      <span class="flow__sub">单次 10~60 秒</span>
    </li>
  </ol>
</template>

<style scoped>
.flow {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 0;
  margin: 0;
  padding: 0;
  list-style: none;
}

.flow--running {
  grid-template-columns: repeat(7, minmax(0, 1fr));
}

.flow__step {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px 12px;
  border-left: 1px solid var(--wb-border);
  min-width: 0;
}

.flow__step:first-child {
  border-left: 0;
}

.flow__head {
  display: flex;
  align-items: center;
  gap: 6px;
}

.flow__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex: 0 0 auto;
  background: var(--wb-text-muted);
}

.flow__title {
  font-size: 11.5px;
  color: var(--wb-text-muted);
  white-space: nowrap;
}

.flow__value {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--wb-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.flow__sub {
  font-size: 11px;
  color: var(--wb-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.flow__step--ok .flow__dot {
  background: var(--wb-ok);
}

.flow__step--warn .flow__dot {
  background: var(--wb-warn);
}

.flow__step--bad .flow__dot {
  background: var(--wb-bad);
}

.flow__step--bad .flow__value {
  color: var(--wb-bad);
}

.flow__step--live .flow__dot {
  background: var(--wb-accent);
  animation: pulse 1.2s ease-in-out infinite;
}

@keyframes pulse {
  0%,
  100% {
    opacity: 0.35;
  }
  50% {
    opacity: 1;
  }
}

@media (max-width: 1100px) {
  .flow,
  .flow--running {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

  .flow__step {
    border-top: 1px solid var(--wb-border);
  }

  .flow__step:nth-child(-n + 4) {
    border-top: 0;
  }

  .flow__step:nth-child(4n + 1) {
    border-left: 0;
  }
}

@media (max-width: 560px) {
  .flow,
  .flow--running {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .flow__step {
    border-top: 1px solid var(--wb-border);
  }

  .flow__step:nth-child(-n + 2) {
    border-top: 0;
  }

  .flow__step:nth-child(2n + 1) {
    border-left: 0;
  }
}
</style>
