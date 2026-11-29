/**
 * 与后端契约一一对应（`api/schemas.py`）。
 *
 * 约定：这里只描述**后端真实返回**，不写"希望后端有"的字段。
 * 缺字段就去补后端，不在前端造。
 */

export interface HealthPayload {
  status: string
  version: string
  env: string
  db: Record<string, string>
  db_identity: string
  llm_configured: boolean
  snapshot_id: number | null
}

export interface RecallHit {
  entity_id: number
  score: number
  source: string
  name: string
  entity_type: string
  table: string | null
  column: string | null
  business_name: string | null
}

export interface RecallCandidate {
  table: string | null
  column: string | null
  value: string | null
  similarity: number | null
  freq: number | null
}

export interface RecallBlock {
  vector_used: boolean
  vector_note: string
  hit_count: number
  counts: { terms: number; values: number; relations: number }
  hits: RecallHit[]
  candidates: RecallCandidate[]
}

/**
 * Prompt 分块。
 *
 * `content` 是**真正送进模型的那段文本**，不是前端按字段重拼的 ——
 * 修复重试那一轮会多一段"上一轮的错误反馈"，重拼就会对不上。
 */
export interface PromptBlock {
  label: string
  chars: number
  content: string
}

export interface PromptSection {
  total_chars: number
  system_chars: number
  /** 系统规则的**原文**（固定文本，但体检时要能确认它没被改胖）。 */
  system_text: string
  blocks: PromptBlock[]
}

export interface RepairAction {
  attempt: number
  error_type: string
  action: string
  detail?: Record<string, unknown> | null
}

export interface AnswerPayload {
  trace_id: string
  question: string
  sql: string
  columns: string[]
  rows: unknown[][]
  row_count: number
  exec_ok: boolean
  error_type: string | null
  error_message: string | null
  latency_ms: number
  token_in: number
  token_out: number
  snapshot_id: number | null
  schema_id: number | null
  hits: string[]
  repair_count: number
  repairs: RepairAction[]
  path: string
  insufficient: boolean
  normalized_hash: string
  prompt_chars: number
}

/**
 * 一次问答的完整结果（`POST /api/query`，`include_detail=true`）。
 *
 * `answer` 是主结果，`detail` 是链路中间结果：
 * 召回明细、Prompt 原文、守卫判定。后者只有测试台要，脚本调用不带。
 */
export interface QueryResult {
  answer: AnswerPayload
  detail: QueryDetail | null
}

export interface QueryDetail {
  normalize: {
    hash: string
    time_range: { label: string; readable: string } | null
    unit_hints: string[]
  }
  recall: RecallBlock
  prompt: PromptSection
  guard: { ok: boolean; error: string | null }
}

/**
 * 词典现状（`GET /api/lexicon/status`）。
 *
 * `ready=false` 是**空词典**：检索拿不到任何条目，生成只能靠 schema 硬猜。
 * 这时页面必须把「构建词典」亮出来，而不是等用户提问失败后再猜原因。
 */
export interface LexiconStatus {
  snapshot_id: number | null
  ready: boolean
  /** 快照内的条目数（不是库里的行数：快照是冻结的） */
  entity_count: number
  alias_count: number
  built_at: string | null
  total_entities: number
  total_aliases: number
  /** candidate 多、active 为 0 = 构建过但没放行，条目仍不可检索 */
  by_status: Record<string, number>
  schema_snapshot_id: number | null
}

/** `POST /api/lexicon/build` 的返回：一次构建动了什么，全部可核对。 */
export interface LexiconBuildResult {
  schema_snapshot_id: number
  snapshot_id: number
  entity_count: number
  created: number
  promoted: number
  aliases_added: number
  alias_fixed: number
  duration_ms: number
  promote_requested: boolean
}

/* ---------------- 痕迹（api/routers/trace.py） ---------------- */

/**
 * 一条问答痕迹。
 *
 * `channel` 必须带上：不区分的话，回归脚本跑一轮就把页面上"人刚问的那条"冲掉了。
 * `insufficient=true` 表示模型主动认输 —— 它不是错误，是设计里允许的结局。
 */
export interface TraceItem {
  trace_id: string
  question: string
  path: string
  channel: string
  qid: string | null
  exec_ok: boolean
  error_type: string | null
  insufficient: boolean
  row_count: number | null
  latency_ms: number | null
  token_in: number | null
  token_out: number | null
  repair_count: number
  snapshot_id: number | null
  created_at: string | null
  /** 详情接口才有 */
  sql?: string | null
  error_message?: string | null
  hit_entity_ids?: number[]
  repairs?: RepairAction[]
  prompt_chars?: number | null
}

/* ---------------- 挖掘与审核（api/routers/mining.py） ---------------- */

export type ChangeOp = 'create_entry' | 'update_desc' | 'set_rule' | 'add_alias'

/**
 * 一条待审改动。
 *
 * `before` 是**提交挖掘那一刻**库里的值，`current` 是打开审核页这一刻的值 ——
 * 两者不同说明中间被人改过（`conflict=true`），这时不该覆盖。
 * `accepted=false` 且 `needs_review=true` 表示"覆盖已有内容"，默认不采纳：
 * 机器不该替人换掉已经审过的口径。
 */
export interface ReviewChange {
  op: ChangeOp
  entity_type: string
  name: string
  table?: string | null
  column?: string | null
  kind?: 'term' | 'synonym' | 'rule'
  alias?: string | null
  before: string | null
  after: string | null
  reason?: string | null
  confidence: number
  accepted: boolean
  needs_review?: boolean
  conflict?: boolean
  current?: {
    id: number
    biz_desc: string
    usage_rule: string
    status: string
    aliases: string[]
  } | null
}

/** 待审列表项（不含改动明细，列表不该拖 20 条正文）。 */
export interface ChangesetSummary {
  changeset_id: number
  title: string
  status: string
  created_at: string | null
  change_count: number
  accepted_count: number
  question: string | null
  model: string | null
  tables: string[]
}

/** 一次挖掘的出处 —— 审核判断"这条知识是否真能从那条 SQL 读出来"的唯一依据。 */
export interface MineSource {
  question?: string
  sql?: string
  model?: string
  tables?: string[]
  mined_at?: string
  mined_by?: string
  token_in?: number
  token_out?: number
  prompt_chars?: number
}

export interface DroppedItem {
  raw: string
  reason: string
}

export interface ChangesetDetail {
  changeset_id: number
  title: string
  origin: string
  status: string
  created_at: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  signed_by: string | null
  signed_at: string | null
  release_id: number | null
  note: string | null
  source: MineSource
  changes: ReviewChange[]
  dropped: DroppedItem[]
  conflict_count: number
}

/** `POST /api/mine`：挖掘结果。`change_count=0` 是正常结果，不是失败。 */
export interface MineResult {
  changeset_id: number
  change_count: number
  counts: { term: number; synonym: number; rule: number }
  changes: ReviewChange[]
  dropped: DroppedItem[]
  source: MineSource
  model: string
}

/** `POST /api/review/item/{id}/approve`：上线结果。 */
export interface ApproveResult {
  changeset_id: number
  status: string
  applied: number
  skipped: { name: string; reason: string }[]
  release_id: number
  entry_count: number
  seconds: number
}

export interface DecideResult {
  changeset_id: number
  accepted: number
  rejected: number
}
