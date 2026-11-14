/**
 * 与后端契约一一对应（`api/schemas.py` + `engine/diagnosis.py`）。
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

/** 结构块（Schema 注入）的真实体量：注入前 / 注入后 / 被裁掉的表。 */
export interface SchemaBlock {
  full_chars: number
  injected_chars: number
  prune_min_chars: number
  pruned: boolean
  injected_tables: string[]
  dropped_tables: string[]
  total_tables: number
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

export interface Diagnosis {
  question: string
  snapshot_id: number | null
  flags: string[]
  normalize: {
    hash: string
    time_range: { label: string; readable: string } | null
    unit_hints: string[]
  }
  recall: RecallBlock
  schema_block: SchemaBlock
  pollution: { hit: boolean; words: string[] }
  prompt: PromptSection
  answer: AnswerPayload
  guard: { ok: boolean; error: string | null }
}

export interface TraceItem {
  trace_id: string
  question: string
  path: string
  sql: string | null
  exec_ok: boolean
  error_type: string | null
  row_count: number | null
  latency_ms: number | null
  /** 输入 / 输出 token。历史记录靠它判断"贵不贵"，与耗时同一组成本指标。 */
  token_in: number | null
  token_out: number | null
  snapshot_id: number | null
  /** api（自由提问）/ eval（测试台）/ replay（离线回放）/ cli / test */
  channel: string
  qid: string | null
  created_at: string | null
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
