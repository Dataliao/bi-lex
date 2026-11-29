<script setup lang="ts">
import { computed, onMounted } from 'vue'

import { useReviewStore } from '@/modules/review/store'
import StateBlock from '@/shared/components/StateBlock.vue'
import type { ChangeOp, ReviewChange } from '@/shared/api/types'

/**
 * 审核台：投喂 → 挖出来什么 → 通过/驳回 → 上线。
 *
 * 布局是**三栏并排**，不是"列表 + 弹窗"：
 * 审核员要判断的是"这条知识是否真能从那条 SQL 里读出来"，
 * 判断依据必须和结论同屏 —— 弹窗一开一关，人就会开始凭印象点。
 *
 * 另一条纪律：**默认勾选只包含"补空缺"的改动**。覆盖已有内容的改动是未勾选的，
 * 因为机器不该替人换掉已经审过的口径（后端就是这么设默认值的，前端不额外放宽）。
 */
const review = useReviewStore()

const OP_LABEL: Record<ChangeOp, string> = {
  create_entry: '新建条目',
  update_desc: '改描述',
  set_rule: '加口径',
  add_alias: '加别名',
}

const KIND_LABEL: Record<string, string> = {
  term: '术语',
  synonym: '同义词',
  rule: '口径',
}

const changes = computed(() => review.detail?.changes ?? [])

const source = computed(() => review.detail?.source ?? {})

const statusPill = computed(() => {
  const status = review.detail?.status
  if (status === 'signed') return { cls: 'wb-pill--ok', text: '已上线' }
  if (status === 'discarded') return { cls: 'wb-pill--neutral', text: '已作废' }
  return { cls: 'wb-pill--warn', text: '待审' }
})

const isDraft = computed(() => review.detail?.status === 'draft')

function changeTitle(change: ReviewChange): string {
  return OP_LABEL[change.op] ?? change.op
}

function failedCount(): number {
  return review.detail?.dropped.length ?? 0
}

onMounted(() => {
  void review.refresh()
})
</script>

<template>
  <div class="review">
    <section class="wb-card review__mine">
      <header class="wb-card__head">
        <h2 class="wb-card__title">投喂一条正确的问答对</h2>
        <span class="wb-muted">模型只看到这条 SQL，看不到别的题 —— 挖出来的知识都标着出处</span>
      </header>
      <div class="wb-card__body review__form">
        <label class="review__field">
          <span class="review__label">业务问题</span>
          <el-input
            v-model="review.question"
            type="textarea"
            :rows="2"
            maxlength="500"
            show-word-limit
            placeholder="例如：订单数量最少的 3 个销售渠道，分别是多少笔订单？"
          />
        </label>
        <label class="review__field">
          <span class="review__label">对应的正确 SQL</span>
          <el-input
            v-model="review.sql"
            type="textarea"
            :rows="4"
            maxlength="8000"
            placeholder="SELECT channel, COUNT(*) FROM orders GROUP BY channel ORDER BY 2 LIMIT 3"
          />
        </label>
        <div class="review__actions">
          <el-button type="primary" :loading="review.mining" @click="review.mine()">
            {{ review.mining ? '挖掘中（真实调模型，十几秒）' : '开始挖掘' }}
          </el-button>
          <span class="wb-muted">
            只读校验先跑一遍：`DELETE` / `DROP` 这类语句会被挡在模型之前
          </span>
        </div>
      </div>
    </section>

    <div v-if="review.banner" class="review__banner" :class="`review__banner--${review.banner.kind}`">
      <span>{{ review.banner.text }}</span>
      <button class="review__close" type="button" @click="review.clearBanner()">×</button>
    </div>

    <div class="review__cols">
      <aside class="wb-card review__list">
        <header class="wb-card__head">
          <h2 class="wb-card__title">待审批次</h2>
          <span class="wb-pill wb-pill--neutral">{{ review.pending.length }}</span>
        </header>
        <StateBlock
          :state="review.state"
          :error="review.error"
          :empty="review.pending.length === 0"
          empty-text="没有待审批次：投喂一条问答对，或全部都审完了"
          loading-text="读取待审列表…"
          min-height="160px"
          @retry="review.refresh()"
        >
          <ul class="review__items">
            <li v-for="item in review.pending" :key="item.changeset_id">
              <button
                type="button"
                class="review__item"
                :class="{ 'review__item--on': item.changeset_id === review.selectedId }"
                @click="review.load(item.changeset_id)"
              >
                <span class="review__item-title">{{ item.question || item.title }}</span>
                <span class="review__item-meta">
                  <span class="wb-muted">#{{ item.changeset_id }}</span>
                  <span class="wb-muted">{{ item.change_count }} 条改动</span>
                  <span class="wb-muted">{{ (item.created_at || '').replace('T', ' ').slice(5, 16) }}</span>
                </span>
              </button>
            </li>
          </ul>
        </StateBlock>
      </aside>

      <section class="wb-card review__changes">
        <header class="wb-card__head">
          <h2 class="wb-card__title">
            逐条审核
            <span v-if="review.detail" class="wb-pill" :class="statusPill.cls">{{ statusPill.text }}</span>
          </h2>
          <span v-if="review.detail" class="wb-muted">
            已勾选 {{ review.acceptedCount }} / {{ review.changeCount }}
          </span>
        </header>

        <StateBlock
          :state="review.detailState"
          :error="review.detailError"
          :empty="!review.detail"
          empty-text="左侧选一个批次"
          loading-text="读取批次详情…"
          min-height="220px"
          @retry="review.selectedId != null && review.load(review.selectedId)"
        >
          <div v-if="review.detail" class="review__body">
            <p v-if="review.detail.conflict_count > 0" class="review__warn">
              有 {{ review.detail.conflict_count }} 条与库里现值不一致（提交挖掘后被人改过），
              上线时这些条目会被跳过，不会覆盖别人的改动。
            </p>

            <ul class="review__changes-list">
              <li v-for="(change, idx) in changes" :key="idx" class="review__change">
                <label class="review__check">
                  <el-checkbox
                    :model-value="review.accepted.has(idx)"
                    :disabled="!isDraft"
                    @update:model-value="(v: string | number | boolean) => review.toggle(idx, Boolean(v))"
                  />
                </label>
                <div class="review__change-body">
                  <div class="review__change-head">
                    <span class="review__op">{{ changeTitle(change) }}</span>
                    <span class="review__target wb-mono">{{ change.name }}</span>
                    <span v-if="change.kind" class="wb-pill wb-pill--neutral">
                      {{ KIND_LABEL[change.kind] ?? change.kind }}
                    </span>
                    <span v-if="change.needs_review" class="wb-pill wb-pill--warn">覆盖已有内容</span>
                    <span v-if="change.conflict" class="wb-pill wb-pill--bad">已被改动</span>
                    <span class="review__conf wb-muted">置信 {{ change.confidence }}</span>
                  </div>

                  <div class="review__diff">
                    <div class="review__diff-col">
                      <span class="review__diff-label">改前</span>
                      <p class="review__diff-text review__diff-text--old">
                        {{ change.before || '（空）' }}
                      </p>
                    </div>
                    <div class="review__diff-col">
                      <span class="review__diff-label">改后</span>
                      <p class="review__diff-text review__diff-text--new">{{ change.after || '（空）' }}</p>
                    </div>
                  </div>

                  <p v-if="change.reason" class="review__reason wb-muted">
                    模型依据：{{ change.reason }}
                  </p>
                </div>
              </li>
            </ul>

            <p v-if="changes.length === 0" class="wb-muted">
              这批没有可上线的改动（挖出来的都和现状一致）。可以作废。
            </p>

            <details v-if="failedCount() > 0" class="review__dropped">
              <summary class="wb-muted">被校验挡下的 {{ failedCount() }} 条（看看模型怎么想错的）</summary>
              <ul>
                <li v-for="(item, i) in review.detail.dropped" :key="i">
                  <span class="wb-bad">{{ item.reason }}</span>
                  <span class="wb-mono"> {{ item.raw }}</span>
                </li>
              </ul>
            </details>

            <div v-if="isDraft" class="review__footer">
              <el-button type="primary" :disabled="!review.canApprove" :loading="review.approving" @click="review.approve()">
                {{ review.approving ? '上线中…' : `通过并上线（${review.acceptedCount} 条）` }}
              </el-button>
              <el-button :loading="review.discarding" @click="review.discard()">整批作废</el-button>
              <span class="wb-muted">上线会重建一份发布快照并切换当前指针，下一问立即生效</span>
            </div>
            <div v-else class="review__footer">
              <span class="wb-muted">
                已由 {{ review.detail.signed_by || review.detail.reviewed_by || '—' }} 于
                {{ (review.detail.signed_at || review.detail.reviewed_at || '').replace('T', ' ').slice(5, 19) }}
                处理，关联发布 #{{ review.detail.release_id ?? '—' }}
              </span>
            </div>
          </div>
        </StateBlock>
      </section>

      <aside class="wb-card review__source">
        <header class="wb-card__head">
          <h2 class="wb-card__title">原始输入</h2>
        </header>
        <div class="wb-card__body">
          <div v-if="review.detail">
            <p class="review__label">问题</p>
            <p class="review__source-text">{{ source.question || '—' }}</p>
            <p class="review__label">SQL</p>
            <pre class="review__sql wb-code">{{ source.sql || '—' }}</pre>
            <p class="review__label">出处</p>
            <ul class="review__facts">
              <li><span class="wb-muted">模型</span><span class="wb-mono">{{ source.model || '—' }}</span></li>
              <li><span class="wb-muted">涉及表</span><span class="wb-mono">{{ (source.tables || []).join(' · ') || '—' }}</span></li>
              <li><span class="wb-muted">耗时 token</span><span class="wb-mono">{{ source.token_in ?? '—' }} + {{ source.token_out ?? '—' }}</span></li>
              <li><span class="wb-muted">提交人 / 时间</span><span class="wb-mono">{{ source.mined_by || '—' }} · {{ (source.mined_at || '').replace('T', ' ').slice(5, 19) }}</span></li>
            </ul>
            <p class="review__hint wb-muted">
              判断标准只有一句：这条知识，能不能从上面这条 SQL 里读出来。
              读不出来就不该进词典 —— 猜错的口径会让一整类题都答错。
            </p>
          </div>
          <p v-else class="wb-muted">左侧选一个批次后显示它的出处</p>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.review {
  display: flex;
  flex-direction: column;
  gap: var(--wb-gap);
  padding: 16px 20px 24px;
  max-width: 1680px;
  margin: 0 auto;
}

.review__form {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.review__field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.review__label {
  font-size: 12px;
  font-weight: 500;
  color: var(--wb-text-secondary);
}

.review__actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.review__banner {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  font-size: 12.5px;
  border-radius: var(--wb-radius);
  border: 1px solid var(--wb-border);
}

.review__banner--ok {
  color: var(--wb-ok);
  background: var(--wb-ok-soft);
}

.review__banner--warn {
  color: var(--wb-warn);
  background: var(--wb-warn-soft);
}

.review__banner--bad {
  color: var(--wb-bad);
  background: var(--wb-bad-soft);
}

.review__close {
  margin-left: auto;
  border: none;
  background: none;
  font-size: 16px;
  line-height: 1;
  color: inherit;
  cursor: pointer;
}

.review__cols {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr) 340px;
  gap: var(--wb-gap);
  align-items: start;
}

.review__items {
  list-style: none;
  margin: 0;
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 70vh;
  overflow: auto;
}

.review__item {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 8px 10px;
  text-align: left;
  border: 1px solid transparent;
  border-radius: var(--wb-radius-sm);
  background: none;
  cursor: pointer;
  color: var(--wb-text);
}

.review__item:hover {
  background: var(--wb-surface-hover);
}

.review__item--on {
  background: var(--wb-accent-soft);
  border-color: var(--wb-accent);
}

.review__item-title {
  font-size: 12.5px;
  line-height: 1.45;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.review__item-meta {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.review__body {
  padding: 12px 16px 16px;
}

.review__warn {
  margin-bottom: 10px;
  padding: 8px 10px;
  font-size: 12.5px;
  color: var(--wb-warn);
  background: var(--wb-warn-soft);
  border-radius: var(--wb-radius-sm);
}

.review__changes-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.review__change {
  display: flex;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--wb-border);
  border-radius: var(--wb-radius);
  background: var(--wb-surface-sunken);
}

.review__check {
  padding-top: 2px;
}

.review__change-body {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.review__change-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.review__op {
  font-size: 12.5px;
  font-weight: 500;
}

.review__target {
  font-size: 12px;
  color: var(--wb-text-secondary);
}

.review__conf {
  margin-left: auto;
}

.review__diff {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.review__diff-col {
  min-width: 0;
}

.review__diff-label {
  font-size: 11px;
  color: var(--wb-text-muted);
}

.review__diff-text {
  margin: 0;
  padding: 6px 8px;
  font-size: 12.5px;
  line-height: 1.55;
  border-radius: var(--wb-radius-sm);
  word-break: break-word;
}

.review__diff-text--old {
  color: var(--wb-text-secondary);
  background: var(--wb-neutral-soft);
  text-decoration: line-through;
  text-decoration-color: var(--wb-text-muted);
}

.review__diff-text--new {
  color: var(--wb-text);
  background: var(--wb-accent-soft);
}

.review__reason {
  margin: 0;
}

.review__dropped {
  margin-top: 12px;
  font-size: 12px;
}

.review__dropped ul {
  margin: 6px 0 0;
  padding-left: 18px;
  line-height: 1.7;
}

.review__footer {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--wb-border);
}

.review__source-text {
  margin: 4px 0 12px;
  font-size: 12.5px;
  line-height: 1.6;
}

.review__sql {
  margin: 4px 0 12px;
  padding: 8px 10px;
  max-height: 220px;
  overflow: auto;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--wb-text-secondary);
  background: var(--wb-surface-sunken);
  border: 1px solid var(--wb-border);
  border-radius: var(--wb-radius-sm);
}

.review__facts {
  list-style: none;
  margin: 0 0 12px;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
}

.review__facts li {
  display: flex;
  justify-content: space-between;
  gap: 10px;
}

.review__hint {
  padding-top: 10px;
  border-top: 1px solid var(--wb-border);
  line-height: 1.65;
}

@media (max-width: 1280px) {
  .review__cols {
    grid-template-columns: 220px minmax(0, 1fr);
  }

  .review__source {
    grid-column: 1 / -1;
  }
}

@media (max-width: 820px) {
  .review__cols {
    grid-template-columns: minmax(0, 1fr);
  }

  .review__diff {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
