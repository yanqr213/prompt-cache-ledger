# prompt-cache-ledger

离线 LLM prompt cache 账本：面向 AI / cost / prompt ops / 开发者工具场景，读取 JSONL 或 CSV 日志，分析 prompt cache 命中率、prefix 复用、重复请求、成本节省、延迟影响、缓存污染和 TTL 失效风险，并输出 Markdown、JSON 或 JUnit 报告，供本地排查和 CI 预算门禁使用。

项目只使用 Python 标准库，兼容 Python 3.9+，没有外部运行时依赖。

## 适用场景

- 评估 LLM prompt cache 是否真正省钱、降延迟。
- 找出完全重复的请求，给调用侧幂等缓存或批处理优化提供证据。
- 观察 prefix cache 复用：系统提示词、工具定义、长上下文前缀是否稳定。
- 检查 timestamp、trace id、session id 等动态字段是否进入稳定 prefix，造成缓存污染。
- 用 CI 阈值阻止成本、重复率、staleness 或延迟回归。
- 在不上传日志、不依赖外网的情况下，对开发、测试、压测日志做本地分析。

## 安装

```bash
python -m pip install -e .
```

安装后可使用两个命令：

```bash
prompt-cache-ledger --version
pcl --version
```

也可以直接用模块入口：

```bash
python -m prompt_cache_ledger --version
```

## CLI

生成 Markdown 报告：

```bash
prompt-cache-ledger analyze examples/logs.jsonl \
  --config examples/ledger-config.json \
  --format markdown \
  --output reports/cache-report.md
```

生成 JSON 报告：

```bash
prompt-cache-ledger analyze examples/logs.csv \
  --config examples/ledger-config.json \
  --format json
```

生成 JUnit 并用于 CI：

```bash
prompt-cache-ledger analyze examples/logs.jsonl \
  --config examples/ledger-config.json \
  --format junit \
  --output reports/prompt-cache-ledger.xml \
  --fail-on-budget
```

校验配置：

```bash
prompt-cache-ledger validate-config examples/ledger-config.json
```

退出码：

- `0`: 分析成功，或预算门禁通过。
- `1`: 输入、配置或参数错误。
- `2`: 使用 `--fail-on-budget` 且预算门禁失败。

## Python API

```python
from prompt_cache_ledger import analyze_records, load_config, read_records, render_report

config = load_config("examples/ledger-config.json")
records = list(read_records("examples/logs.jsonl"))
result = analyze_records(records, config)
markdown = render_report(result, "markdown")

print(result.cache_hit_rate)
print(result.cost.saved_usd)
```

## 输入格式

支持 `.jsonl` 和 `.csv`。每条记录至少需要 prompt 字段之一：

| 字段 | 说明 |
| --- | --- |
| `request_id` / `id` | 请求 ID；缺失时使用行号 |
| `timestamp` / `created_at` | ISO-8601 时间戳，支持 `Z` |
| `model` | 模型名，用于匹配价格配置 |
| `prompt` / `input` / `messages` / `request` | prompt 内容；对象会序列化为 JSON |
| `response` / `output` / `completion` | 模型输出 |
| `input_tokens` / `prompt_tokens` | 输入 token 数；缺失时使用离线粗略估算 |
| `output_tokens` / `completion_tokens` | 输出 token 数；缺失时使用离线粗略估算 |
| `cached_input_tokens` / `cache_read_input_tokens` / `prompt_cache_hit_tokens` | provider 返回的缓存命中 token |
| `latency_ms` / `duration_ms` / `response_ms` | 请求延迟 |
| `status` | 调用状态 |

未知字段会进入 `metadata`，不会丢失。

## 缓存模型

prompt-cache-ledger 是离线推断工具，不调用 provider，也不声称复刻任意厂商的内部缓存实现。它使用以下可解释模型：

- `prompt_fingerprint`: 对规范化后的完整 prompt 做 SHA-256 指纹，用于发现完全重复请求。
- `prefix_fingerprint`: 截取配置的前 `prefix_tokens` 个 token-ish 片段做指纹，用于观察 prefix cache 复用。
- `hit`: provider 报告 `cached_input_tokens >= input_tokens`，或此前出现过完全相同 prompt 且未超过 TTL。
- `partial_hit`: provider 报告部分 cached tokens，或此前出现过相同 prefix 且公共前缀 token 数大于 0。
- `miss`: 未发现完整或 prefix 复用。
- `stale_miss`: prefix 可复用但超过 `ttl_seconds`。

缓存污染提示会标记两类常见风险：

- `large_unique_prompt`: 大 prompt 首次出现且 prefix 未复用，可能占用缓存空间但无法复用。
- `dynamic_prefix`: prompt 中出现 `timestamp`、`trace_id`、`session_id`、`request_id`、`nonce`、`uuid` 等动态字段。

## 成本配置

价格单位是 USD / 1M tokens：

```json
{
  "prefix_tokens": 18,
  "ttl_seconds": 3600,
  "pollution_token_threshold": 180,
  "pollution_unique_prefix_threshold": 10,
  "prices": {
    "default": {
      "input_per_mtok": 3.0,
      "output_per_mtok": 15.0,
      "cached_input_per_mtok": 0.3
    },
    "example-pro": {
      "input_per_mtok": 3.0,
      "output_per_mtok": 12.0,
      "cached_input_per_mtok": 0.3
    }
  }
}
```

实际成本估算：

```text
fresh_input_tokens * input_per_mtok / 1_000_000
+ cached_input_tokens * cached_input_per_mtok / 1_000_000
+ output_tokens * output_per_mtok / 1_000_000
```

无缓存成本使用全部 input tokens 按 `input_per_mtok` 计算。节省金额为无缓存成本减实际成本，最小为 0。

## CI 集成

配置预算门禁：

```json
{
  "budgets": {
    "max_actual_usd": 0.01,
    "min_cache_hit_rate": 0.35,
    "max_duplicate_rate": 0.35,
    "max_stale_rate": 0.20,
    "max_p95_latency_ms": 2000
  }
}
```

GitHub Actions 示例已包含在 `.github/workflows/ci.yml`：

```yaml
- name: Run unittest
  run: python -m unittest discover -s tests
- name: Smoke CLI
  run: prompt-cache-ledger analyze examples/logs.jsonl --config examples/ledger-config.json --format json --output /tmp/pcl-report.json
```

若想让预算失败阻断流水线：

```bash
prompt-cache-ledger analyze examples/logs.jsonl \
  --config examples/ledger-config.json \
  --format junit \
  --output reports/prompt-cache-ledger.xml \
  --fail-on-budget
```

## 输出格式

- `markdown`: 给人读的报告，包含摘要、缓存状态、模型分布、重复请求、失效与污染建议、CI 门禁结果。
- `json`: 完整结构化结果，适合脚本、仪表盘或进一步分析。
- `junit`: 将预算门禁结果转换为测试套件，方便 CI 平台展示失败项。

## 限制

- token 估算使用标准库实现的近似分词；生产环境应优先在日志中提供 provider token usage。
- prefix cache 推断基于可解释启发式，不等同于任意模型供应商的真实缓存状态。
- 成本估算依赖用户维护价格配置；本项目不联网拉取最新价格。
- TTL 只能基于日志时间戳分析，无法判断 provider 侧实际 eviction。
- 延迟节省是按 cached/uncached 均值差估算，不能替代严格 A/B 实验。

## 开发指南

```bash
python -m pip install -e .
python -m unittest discover -s tests
prompt-cache-ledger analyze examples/logs.jsonl --config examples/ledger-config.json
```

项目结构：

```text
src/prompt_cache_ledger/
  analysis.py      # 缓存、重复、成本、延迟和预算分析
  cli.py           # argparse CLI
  config.py        # JSON 配置校验
  fingerprint.py   # prompt/prefix fingerprint
  io.py            # JSONL/CSV 读取
  report.py        # Markdown/JSON/JUnit 输出
tests/             # 标准库 unittest
examples/          # 示例日志与配置
```

贡献建议：

- 保持 Python 3.9+ 和零运行时依赖。
- 新增行为请补充 unittest。
- 不要提交真实 token、客户 prompt、个人信息或 provider 凭据。
- 对价格、缓存规则等易变化内容使用配置，不写死在分析逻辑里。

---

# English

prompt-cache-ledger is an offline ledger for LLM prompt cache operations. It reads JSONL or CSV request logs, explains prompt cache hit rate, prefix reuse, duplicate requests, estimated cost savings, latency impact, cache pollution, TTL staleness, and CI budget gates.

It uses only the Python standard library, supports Python 3.9+, and has no external runtime dependencies.

## Use Cases

- Measure whether prompt caching is reducing cost and latency.
- Detect repeated requests and estimate wasted spend.
- Understand whether stable system prompts, tool definitions, and long context prefixes are reused.
- Find dynamic fields such as timestamps, trace IDs, session IDs, or request IDs that pollute cacheable prefixes.
- Add CI gates for cost, duplicate rate, staleness, cache hit rate, and latency regressions.
- Analyze local development, test, or load-test logs without uploading data.

## Installation

```bash
python -m pip install -e .
```

Commands:

```bash
prompt-cache-ledger --version
pcl --version
python -m prompt_cache_ledger --version
```

## CLI

```bash
prompt-cache-ledger analyze examples/logs.jsonl \
  --config examples/ledger-config.json \
  --format markdown \
  --output reports/cache-report.md
```

Formats:

- `markdown`: human-readable report.
- `json`: structured result for automation.
- `junit`: CI-friendly budget gate report.

Exit codes:

- `0`: success, or budget gates passed.
- `1`: input/config/argument error.
- `2`: budget gates failed when `--fail-on-budget` is used.

Validate config:

```bash
prompt-cache-ledger validate-config examples/ledger-config.json
```

## Python API

```python
from prompt_cache_ledger import analyze_records, load_config, read_records, render_report

config = load_config("examples/ledger-config.json")
records = list(read_records("examples/logs.jsonl"))
result = analyze_records(records, config)

print(result.cache_hit_rate)
print(render_report(result, "json"))
```

## Input Format

JSONL and CSV are supported. A record needs one prompt-like field:

| Field | Meaning |
| --- | --- |
| `request_id` / `id` | Request identifier |
| `timestamp` / `created_at` | ISO-8601 timestamp |
| `model` | Model name for price lookup |
| `prompt` / `input` / `messages` / `request` | Prompt payload |
| `response` / `output` / `completion` | Model response |
| `input_tokens` / `prompt_tokens` | Input token count |
| `output_tokens` / `completion_tokens` | Output token count |
| `cached_input_tokens` / `cache_read_input_tokens` / `prompt_cache_hit_tokens` | Provider-reported cached input tokens |
| `latency_ms` / `duration_ms` / `response_ms` | Request latency |

Unknown fields are preserved as metadata.

## Cache Model

This project is an offline inference tool. It does not call any provider and does not claim to reproduce provider-internal cache behavior exactly.

- `prompt_fingerprint`: SHA-256 hash of the normalized full prompt.
- `prefix_fingerprint`: SHA-256 hash of the first configured `prefix_tokens`.
- `hit`: provider reports all input tokens cached, or the exact prompt appeared before within TTL.
- `partial_hit`: provider reports partial cached tokens, or a previous request shares the configured prefix.
- `miss`: no full or prefix reuse inferred.
- `stale_miss`: prefix reuse exists but exceeds `ttl_seconds`.

## Cost Configuration

Prices are USD per one million tokens:

```json
{
  "prices": {
    "default": {
      "input_per_mtok": 3.0,
      "output_per_mtok": 15.0,
      "cached_input_per_mtok": 0.3
    }
  }
}
```

Actual cost is estimated from fresh input tokens, cached input tokens, and output tokens. Uncached cost treats all input tokens as fresh. Savings are capped at zero.

## CI Integration

Budget gates:

```json
{
  "budgets": {
    "max_actual_usd": 0.01,
    "min_cache_hit_rate": 0.35,
    "max_duplicate_rate": 0.35,
    "max_stale_rate": 0.20,
    "max_p95_latency_ms": 2000
  }
}
```

Run with:

```bash
prompt-cache-ledger analyze examples/logs.jsonl \
  --config examples/ledger-config.json \
  --format junit \
  --output reports/prompt-cache-ledger.xml \
  --fail-on-budget
```

A GitHub Actions workflow is included in `.github/workflows/ci.yml`.

## Limitations

- Built-in token estimation is approximate. Prefer provider token usage fields in logs.
- Prefix reuse is heuristic and explainable, not provider-authoritative.
- Prices are user-maintained and never fetched from the network.
- TTL analysis depends on log timestamps and cannot observe provider eviction directly.
- Latency savings are estimated from cached vs uncached mean latency, not from a controlled experiment.

## Development

```bash
python -m pip install -e .
python -m unittest discover -s tests
prompt-cache-ledger analyze examples/logs.jsonl --config examples/ledger-config.json
```

Please keep the project dependency-free at runtime, compatible with Python 3.9+, and covered by unittest tests.
