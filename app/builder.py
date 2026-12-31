"""Command builders + result parsers shared by the runner and the preview API."""
import json
import re

_PROMPTS_GEN = r'''#!/usr/bin/env python3
"""Generate prompts for evalscope perf --dataset custom.

Optional shared prefix: each line is `prefix + head + suffix`. The shared prefix
must sit at the START of the line: vLLM only reuses KV cache for identical
leading token blocks, a shared tail would never hit. Suffixes are unique per
global sample index, so different concurrency levels share the prefix but never
repeat a full line (otherwise the whole line gets cached and the hit rate is
inflated).

argv: n chars seed [prefix_chars] [prefix_count] [level_offset] [prefix_file]
"""
import sys

n = int(sys.argv[1])
chars = int(sys.argv[2])
seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1234
prefix_chars = int(sys.argv[4]) if len(sys.argv) > 4 else 0
prefix_count = max(1, int(sys.argv[5]) if len(sys.argv) > 5 else 1)
offset = int(sys.argv[6]) if len(sys.argv) > 6 else 0
prefix_file = sys.argv[7] if len(sys.argv) > 7 else ""

CN = (
    "分布式推理服务在大规模并发场景下需要同时兼顾吞吐与尾延迟。前缀缓存命中率越高，首字时延越稳定。"
    "压测时应先完成预热，再逐档提升并发，观察平均与P95指标的变化趋势，并在边界点重复多次取最小值。"
    "服务端的调度策略、批处理大小、显存水位都会影响单位时间内的输出吞吐与单位成本。"
    "运维同学需要结合网关超时、连接复用和限流策略综合判断容量瓶颈所在。"
)
EN = (
    "The quick brown fox jumps over the lazy dog. Benchmarking a serving stack requires steady-state "
    "warmup, a fixed output length, and an identical prompt distribution across concurrency levels. "
    "Tail latency matters more than the mean once the offered load approaches the saturation point. "
)
CODE = (
    "def summarize(records): total = sum(r['tokens'] for r in records); "
    "avg = total / max(1, len(records)); return {'total': total, 'avg': round(avg, 2)}; "
    "print(summarize([{'tokens': 3}, {'tokens': 5}])); "
)


def fill(base, size):
    if size <= 0:
        return ""
    k = size // max(1, len(base)) + 1
    return (base * k)[:size]


def fill_mix(size):
    """CN / EN / CODE rotated so the token density matches the calibrated 2.7 chars/token."""
    out = []
    while sum(len(x) for x in out) < size:
        for b in (CN, EN, CODE):
            out.append(b)
    return "".join(out)[:size]


def make_prefix(idx):
    tag = "【共享前缀%02d】" % (idx + 1)
    return tag + fill_mix(max(1, prefix_chars - len(tag)))


prefixes = [make_prefix(i) for i in range(prefix_count)] if prefix_chars > 0 else []

if prefix_file and prefixes:
    with open(prefix_file, "w", encoding="utf-8") as f:
        for p in prefixes:
            f.write(p + " 请复述上面的内容。\n")

for i in range(n):
    g = offset + i
    pre = prefixes[g % len(prefixes)] if prefixes else ""
    head = "【样本%05d】请阅读以下材料，并用三句话总结要点：" % (g + 1)
    room = max(16, chars - len(pre) - len(head))
    suffix = fill_mix(room)
    # shared prefix must sit at the START: vLLM only reuses KV for identical leading blocks
    sys.stdout.write(pre + head + suffix + "\n")
'''


def prompts_gen_py():
    return _PROMPTS_GEN


def _f(v, default):
    try:
        if v is None or v == "":
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def _i(v, default):
    try:
        if v is None or v == "":
            return default
        return int(float(v))
    except (TypeError, ValueError):
        return default


_TOKEN_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([kKmM]?)\s*$")


def parse_tokens(v):
    """'128k' -> 131072, '1m' -> 1048576, '131072' -> 131072 (1K = 1024)."""
    if v is None or v == "":
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    m = _TOKEN_RE.match(str(v).strip().replace("_", ""))
    if not m:
        return 0
    mult = {"": 1, "K": 1024, "M": 1024 * 1024}[m.group(2).upper()]
    return int(float(m.group(1)) * mult)


def _int_list(v):
    if v is None:
        return []
    items = list(v) if isinstance(v, (list, tuple)) else [p for p in re.split(r"[,\s;]+", str(v).strip()) if p]
    out = []
    for x in items:
        x2 = parse_tokens(x) if isinstance(x, str) and x.strip().lower().endswith(("k", "m")) else _i(x, 0)
        if x2 > 0:
            out.append(x2)
    return out


SLA_METRICS = ("avg", "p50", "p90", "p95", "p99")
SLA_METRIC_LABEL = {"avg": "avg", "p50": "P50", "p90": "P90", "p95": "P95", "p99": "P99"}


def _metric(v, default="p90"):
    v = str(v or "").strip().lower()
    return v if v in SLA_METRICS else default


def _b(v, default=False):
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    return str(v).strip().lower() in ("1", "true", "yes", "on", "y", "t")


def norm_perf(params):
    parallels = sorted(set(max(1, p) for p in (_int_list(params.get("parallels")) or [_i(params.get("parallel"), 4)])))
    numbers = _int_list(params.get("numbers"))
    _warn = []
    if len(numbers) != len(parallels):
        if numbers:
            _warn.append(f"numbers 长度({len(numbers)})与并发档({len(parallels)})不一致，已重置为并发×4")
        numbers = [p * 4 for p in parallels]
    warmups = _int_list(params.get("warmups"))
    if len(warmups) == len(parallels):
        warmups = [max(w, p) for w, p in zip(warmups, parallels)]
    else:
        if warmups:
            _warn.append(f"warmups 长度({len(warmups)})与并发档({len(parallels)})不一致，已重置为各档并发数")
        warmups = list(parallels)

    input_mode = (params.get("input_mode") or "chars").strip()
    chars_per_token = _f(params.get("chars_per_token"), 2.7) or 2.7
    target_tokens = parse_tokens(params.get("input_tokens")) if input_mode == "tokens" else 0
    if input_mode == "tokens" and target_tokens > 0:
        input_chars = max(256, int(round(target_tokens * chars_per_token)))
    else:
        input_chars = _i(params.get("input_chars"), 4200)

    prefix_enabled = bool(params.get("prefix_enabled", False))
    prefix_ratio = min(0.98, max(0.0, (_f(params.get("prefix_ratio"), 90) / 100.0)))
    prefix_count = max(1, _i(params.get("prefix_count"), 1))
    peak_enabled = _b(params.get("peak_enabled"), True)
    out = {
        "parallels": parallels,
        "numbers": numbers,
        "warmups": warmups,
        "param_warnings": _warn,
        "peak_mode": (params.get("peak_mode") or "stop_on_fail").strip(),
        "peak_enabled": peak_enabled,
        "max_tokens": _i(params.get("max_tokens"), 256),
        "input_mode": input_mode,
        "input_tokens": target_tokens,
        "chars_per_token": chars_per_token,
        "input_chars": input_chars,
        "thinking": bool(params.get("thinking", False)),
        "read_timeout": _i(params.get("read_timeout"), 3600),
        "seed": _i(params.get("seed"), 1234),
        "dataset": (params.get("dataset") or "custom").strip(),
        "dataset_path": (params.get("dataset_path") or "").strip(),
        "tokenizer_path": (params.get("tokenizer_path") or "").strip(),
        "prefix_len": _i(params.get("prefix_len"), 0),
        "prompt_len": _i(params.get("prompt_len"), 1024),
        "prompt_len_max": _i(params.get("prompt_len_max"), 0),
        "prefix_enabled": prefix_enabled,
        "prefix_ratio": prefix_ratio,
        "prefix_count": prefix_count,
        "prefix_chars": int(input_chars * prefix_ratio) if prefix_enabled else 0,
        "prefix_warmup": bool(params.get("prefix_warmup", True)),
        "sla_enabled": _b(params.get("sla_enabled"), (_f(params.get("sla_ttft_ms"), 0) or 0) > 0 or (_f(params.get("sla_tpot_ms"), 0) or 0) > 0),
        "sla_ttft_metric": _metric(params.get("sla_ttft_metric"), "p90"),
        "sla_tpot_metric": _metric(params.get("sla_tpot_metric"), "p90"),
        "sla_ttft_ms": _f(params.get("sla_ttft_ms"), 0),
        "sla_tpot_ms": _f(params.get("sla_tpot_ms"), 0),
    }
    # 摸高关闭：跑完全部档位，且 SLA 判定不可用（只按成功率判定达标）
    if not peak_enabled:
        out["peak_mode"] = "all"
        out["sla_enabled"] = False
    return out


def extra_args(d):
    return json.dumps(
        {"ignore_eos": True, "chat_template_kwargs": {"thinking": bool(d["thinking"])}},
        ensure_ascii=False,
    )


def perf_argv(d, model, url, dataset_path, outputs_dir, parallel=None, number=None,
              warmup=None, max_tokens=None, api_key_expr='$(cat .api_key)', seed=None):
    parallel = d["parallels"][0] if parallel is None else parallel
    number = parallel * 4 if number is None else number
    warmup = parallel if warmup is None else warmup
    max_tokens = d["max_tokens"] if max_tokens is None else max_tokens
    argv = [
        "{EVALSCOPE}", "perf",
        "--model", model,
        "--url", url,
        "--api-key", api_key_expr,
        "--api", "openai",
        "--no-test-connection",
        "--apply-chat-template",
    ]
    if d["dataset"] == "random":
        # random samples a fresh length per request from [min,max); to pin a
        # FIXED input length set prompt_len_max == prompt_len (else keep the
        # legacy prompt_len+2048 headroom for variable-length tests).
        _pmax = d.get("prompt_len_max") or (d["prefix_len"] + d["prompt_len"] + 2048)
        argv += [
            "--dataset", "random",
            "--tokenizer-path", d["tokenizer_path"] or "{TOKENIZER}",
            "--prefix-length", str(d["prefix_len"]),
            "--prefix-count", str(d["prefix_count"]),
            "--min-prompt-length", str(max(16, d["prompt_len"])),
            "--max-prompt-length", str(_pmax),
        ]
    else:
        argv += [
            "--dataset", "custom",
            "--dataset-path", dataset_path,
            "--min-prompt-length", "0",
            "--max-prompt-length", str(max(2_000_000, d["input_chars"] * 4)),
        ]
    argv += ["--seed", str(d["seed"] if seed is None else seed), "--max-tokens", str(max_tokens), "--parallel", str(parallel)]
    if warmup and warmup > 0:
        argv += ["--warmup-num", str(warmup)]
    argv += [
        "--number", str(number),
        "--read-timeout", str(d["read_timeout"]),
        "--extra-args", extra_args(d),
        "--outputs-dir", outputs_dir,
    ]
    return argv


def case_steps(d, model, url, rundir, seed_base=0):
    """Ordered steps for a perf case: optional prefix warm-up, then one step per level.

    For the `random` dataset each level gets a DISTINCT seed (seed + seed_base +
    level index): a fixed seed regenerates identical prompts, so the server's
    prefix cache would serve a later level / a later run from cache and inflate
    the hit rate and throughput (invalidating a "cache hit = 0" target)."""
    steps = []
    if d["dataset"] == "custom" and d["prefix_enabled"] and d["prefix_warmup"]:
        w_par = d["prefix_count"] * 16
        steps.append({
            "name": "prefix_warmup", "kind": "warmup", "index": -1,
            "label": "前缀预热 (并发 %d × %d 请求, max_tokens=1)" % (w_par, w_par * 5),
            "dataset_path": f"{rundir}/prefix_warmup.txt",
            "outputs_dir": f"{rundir}/out_warmup",
            "argv": perf_argv(d, model, url, f"{rundir}/prefix_warmup.txt", f"{rundir}/out_warmup",
                              parallel=w_par, number=w_par * 5, warmup=0, max_tokens=1),
            "parallel": w_par, "number": w_par * 5,
        })
    for i, p in enumerate(d["parallels"]):
        ds = (f"{rundir}/prompts_p{p}.txt"
              if d["dataset"] == "custom" and d["prefix_enabled"] else f"{rundir}/prompts.txt")
        steps.append({
            "name": "p%d" % p, "kind": "level", "index": i,
            "label": "并发 %d · 请求数 %d · 预热 %d" % (p, d["numbers"][i], d["warmups"][i]),
            "dataset_path": ds,
            "outputs_dir": f"{rundir}/out_p%d" % p,
            "argv": perf_argv(d, model, url, ds, f"{rundir}/out_p%d" % p,
                              parallel=p, number=d["numbers"][i], warmup=d["warmups"][i],
                              seed=((d["seed"] + seed_base + i) if d.get("dataset") == "random" else None)),
            "parallel": p, "number": d["numbers"][i], "warmup": d["warmups"][i],
        })
    return steps


# ---------------- A5 hixl warm-up case ----------------

def norm_warmup(params):
    """A5 hixl 预热：固定并发 512 / 1024 请求 / 输入 1k / 输出 1k / 不加 warmup-num。"""
    input_mode = (params.get("input_mode") or "tokens").strip()
    chars_per_token = _f(params.get("chars_per_token"), 2.7) or 2.7
    target_tokens = parse_tokens(params.get("input_tokens")) if input_mode == "tokens" else 0
    if input_mode == "tokens" and target_tokens > 0:
        input_chars = max(256, int(round(target_tokens * chars_per_token)))
    else:
        input_chars = _i(params.get("input_chars"), 2800)
    parallel = max(1, _i(params.get("parallel"), 512))
    number = max(1, _i(params.get("number"), 1024))
    return {
        "kind": params.get("warmup_kind") or "hixl",
        "parallels": [parallel], "numbers": [number], "warmups": [0],
        "peak_mode": "all",
        "parallel": parallel, "number": number,
        "max_tokens": _i(params.get("max_tokens"), 1024),
        "input_mode": input_mode, "input_tokens": target_tokens,
        "chars_per_token": chars_per_token, "input_chars": input_chars,
        "thinking": bool(params.get("thinking", False)),
        "read_timeout": _i(params.get("read_timeout"), 3600),
        "seed": _i(params.get("seed"), 1234),
        "dataset": "custom", "dataset_path": "", "tokenizer_path": "",
        "prefix_len": 0, "prompt_len": 1024,
        "prefix_enabled": False, "prefix_ratio": 0, "prefix_count": 1,
        "prefix_chars": 0, "prefix_warmup": False,
        "sla_ttft_ms": 0, "sla_tpot_ms": 0,
    }


def warmup_steps(d, model, url, rundir):
    ds = f"{rundir}/prompts.txt"
    return [{
        "name": "hixl", "kind": "warmup", "index": 0,
        "label": "hixl 预热 并发 %d × %d 请求" % (d["parallel"], d["number"]),
        "dataset_path": ds, "outputs_dir": f"{rundir}/out",
        "argv": perf_argv(d, model, url, ds, f"{rundir}/out",
                          parallel=d["parallel"], number=d["number"], warmup=0),
        "parallel": d["parallel"], "number": d["number"],
    }]


def promote(d, levels, warmup_metrics=None, stopped=None):
    """Aggregate per-level metrics into one case-level result object."""
    passing = [lv for lv in levels if (lv.get("metrics") or {}).get("sla", {}).get("pass")
               and (lv.get("metrics") or {}).get("success_rate", 0) >= 99.99]
    valid = [lv for lv in levels if lv.get("metrics")]
    # With no qualified level, report the last level that produced metrics —
    # never the failing/errored tail — and flag it so callers don't read it as a pass.
    peak = passing[-1] if passing else (valid[-1] if valid else None)
    out = {
        "kind": "perf",
        "levels": levels,
        "warmup": warmup_metrics,
        "peak_parallel": peak["parallel"] if peak else None,
        "peak_pass": bool(passing),
        "peak_level_status": "pass" if passing else ("measured_unqualified" if valid else "none"),
        "stopped_reason": stopped,
        "target_input_tokens": d.get("input_tokens") or None,
        "input_chars": d.get("input_chars"),
        "prefix_enabled": d.get("prefix_enabled", False),
        "prefix_ratio": round((d.get("prefix_ratio") or 0) * 100, 1),
        "prefix_count": d.get("prefix_count", 1),
    }
    if peak:
        for k in ("concurrency", "total", "success", "failed", "success_rate", "ttft_avg_ms",
                  "ttft_p90_ms", "ttft_p95_ms", "tpot_avg_ms", "tpot_p90_ms", "tpot_p95_ms",
                  "itl_avg_ms", "latency_avg_s", "output_tput", "total_tput",
                  "output_tput_per_card", "total_tput_per_card", "input_tokens_avg",
                  "output_tokens_avg", "kv_hit_rate", "accept_rate", "sla", "duration_s", "cards", "p_cards", "d_cards", "deploy_mode", "output_per_card_div", "peak_enabled"):
            out[k] = (peak["metrics"] or {}).get(k)
    return out


def _gen_num(params, key, gen, minv=None):
    """Optional numeric generation param: empty/None means don't send (server default)."""
    raw = params.get(key)
    if raw is None or str(raw).strip() == "":
        return
    v = _f(raw, None)
    if v is None or (minv is not None and v < minv):
        return
    gen[key] = int(v) if float(v).is_integer() else v


def norm_accuracy(params):
    ds = params.get("datasets") or ["gsm8k"]
    if isinstance(ds, str):
        ds = [s for s in ds.replace(",", " ").split() if s]
    gen = {
        "max_tokens": _i(params.get("max_tokens"), 131072),
        "stream": True,
        "timeout": _i(params.get("timeout"), 3600),
    }
    # every sampling knob below is OPTIONAL: left empty -> not sent -> the served model's
    # own default applies, which is what keeps the run identical to the upstream recipe.
    for k in ("temperature", "top_p", "top_k", "repetition_penalty", "frequency_penalty", "presence_penalty"):
        _gen_num(params, k, gen)
    for k in ("n", "seed"):
        _gen_num(params, k, gen, minv=0)
    raw = params.get("do_sample")
    if raw is not None and str(raw).strip() in ("true", "false"):
        gen["do_sample"] = str(raw).strip() == "true"
    raw = params.get("stop_seqs")
    if raw is not None and str(raw).strip():
        gen["stop_seqs"] = [s for s in re.split(r"[,，]", str(raw)) if s.strip()]
    # thinking control: empty = server default; 'false'/'true' -> chat_template_kwargs (vLLM)
    raw = params.get("thinking")
    if raw is not None and str(raw).strip() in ("false", "true"):
        gen["chat_template_kwargs"] = {"thinking": str(raw).strip() == "true"}
    raw = params.get("reasoning_effort")
    if str(params.get("thinking") or "").strip() == "false":
        pass  # thinking off → reasoning_effort meaningless, never send it
    elif raw is not None and str(raw).strip() in ("low", "medium", "high", "minimal"):
        gen["reasoning_effort"] = str(raw).strip()
    greedy = str(params.get("do_sample") or "").strip() == "false"
    if greedy:  # greedy decoding → sampling knobs have no effect, don't send them
        for k in ("temperature", "top_p", "top_k", "n"):
            gen.pop(k, None)
    # dataset args: advanced JSON + per-dataset few-shot shorthand "gsm8k=4 mmlu=5"
    dargs = {}
    raw = params.get("dataset_args")
    if raw and str(raw).strip():
        try:
            dargs = json.loads(raw)
            if not isinstance(dargs, dict):
                dargs = {}
        except (ValueError, TypeError):
            dargs = {}
    raw = params.get("few_shot")
    if raw is not None and str(raw).strip():
        for m in re.finditer(r"([A-Za-z0-9_]+)\s*[=:]\s*(\d+)", str(raw)):
            dargs.setdefault(m.group(1), {})["few_shot_num"] = int(m.group(2))
    return {
        "datasets": ds,
        "limit": _i(params.get("limit"), 0),
        "eval_batch_size": _i(params.get("eval_batch_size"), 8),
        "rounds": max(1, _i(params.get("rounds"), 1)),
        "generation_config": params.get("generation_config") or json.dumps(gen, ensure_ascii=False),
        "judge": (params.get("judge") or "").strip(),
        "dataset_args": json.dumps(dargs, ensure_ascii=False) if dargs else "",
        "ignore_errors": bool(params.get("ignore_errors", True)),
        "judge_concurrency": _i(params.get("judge_concurrency"), 0),
    }


def accuracy_argv(a, model, url, work_dir, api_key_expr='$(cat .api_key)'):
    argv = [
        "{EVALSCOPE}", "eval",
        "--model", model, "--model-id", model,
        "--eval-type", "openai_api",
        "--api-url", url,
        "--api-key", api_key_expr,
        "--datasets", *a["datasets"],
        "--generation-config", a["generation_config"],
        "--eval-batch-size", str(a["eval_batch_size"]),
        "--work-dir", work_dir,
        "--no-timestamp",
    ]
    if a["limit"] > 0:
        argv += ["--limit", str(a["limit"])]
    if a["judge"]:
        argv += ["--judge", a["judge"]]
    if a["dataset_args"]:
        argv += ["--dataset-args", a["dataset_args"]]
    if a["ignore_errors"]:
        argv += ["--ignore-errors"]
    return argv


def render_script(argv, run_dir, evalscope_bin, status_name="run.status", env=None):
    """Turn an argv list (with placeholders) into a bash script body.

    Elements that intentionally contain a shell substitution (``$(cat .api_key)``)
    are emitted verbatim; everything else is POSIX single-quoted so JSON args
    survive unchanged. ``env`` is an optional mapping exported before the command
    (e.g. ``JUDGE_CONCURRENCY`` for the evalscope judge-concurrency patch).
    """
    argv = [evalscope_bin if a == "{EVALSCOPE}" else a for a in argv]
    # The api key travels as a PLACEHOLDER: every other element is single-quoted
    # (closing the "$("-injection surface), and the real key is substituted only
    # at exec time — so the echoed command line and the log stream never contain it.
    quoted = ["__API_KEY__" if a == "$(cat .api_key)" else shq(a) for a in argv]
    lines = ["#!/bin/bash", "set -o pipefail"]
    for _k, _v in (env or {}).items():
        lines.append("export %s=%s" % (_k, shq(str(_v))))
    lines += [
        "cd %s || exit 90" % shq(run_dir),
        "ulimit -n 65535 2>/dev/null || true",
        "echo \"[llmtest] start $(date '+%F %T') host=$(hostname)\"",
        "KEY=$(cat .api_key 2>/dev/null)",
        "CMD=(" + " ".join(quoted) + ")",
        "printf '[llmtest] exec:'; printf ' %s' \"${CMD[@]}\"; echo",
        "\"${CMD[@]/__API_KEY__/$KEY}\"",
        "RC=$?",
        "echo \"[llmtest] finished $(date '+%F %T') rc=$RC\"",
        "echo \"EXITCODE=$RC\" > %s" % shq(status_name),
        "exit $RC",
    ]
    return "\n".join(lines) + "\n"


def shq(s):
    return "'" + str(s).replace("'", "'\"'\"'") + "'"


# ---------------- result parsers ----------------

def _num(x, default=None):
    try:
        v = float(x)
        if v != v or v in (float("inf"), float("-inf")):
            return default
        return v
    except (TypeError, ValueError):
        return default


def clean_nan(obj):
    """Replace NaN/Inf (not JSON compliant) with None, recursively."""
    if isinstance(obj, dict):
        return {k: clean_nan(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean_nan(v) for v in obj]
    if isinstance(obj, float) and (obj != obj or obj in (float("inf"), float("-inf"))):
        return None
    return obj


def parse_perf(summary, percentile, cards=1, sla=None, d_cards=None, deploy_mode=None, peak_enabled=True):
    s = summary or {}
    pct = {str(r.get("Percentiles")): r for r in (percentile or []) if isinstance(r, dict)}
    p50 = pct.get("50%", {})
    p90 = pct.get("90%", {})
    p95 = pct.get("95%", {})
    p99 = pct.get("99%", {})
    total = int(_num(s.get("Total Requests"), 0) or 0)
    success = int(_num(s.get("Success Requests"), 0) or 0)
    failed = int(_num(s.get("Failed Requests"), 0) or 0)
    rate = (success / total * 100.0) if total else 0.0
    cards = max(1, int(cards or 1))
    deploy_mode = "mixed" if str(deploy_mode or "").lower() == "mixed" else "pd"
    # PD 分离: 输出吞吐由 D 卡产生 → 单卡输出 ÷ D 卡数；混部: ÷ 总卡数。总吞吐始终 ÷ 总卡数。
    d_cards = int(d_cards or 0)
    out_div = d_cards if (deploy_mode == "pd" and d_cards > 0) else cards
    out_tput = _num(s.get("Output Throughput (tok/s)"))
    tot_tput = _num(s.get("Total Throughput (tok/s)"))
    m = {
        "kind": "perf",
        "concurrency": _num(s.get("Concurrency")),
        "total": total,
        "success": success,
        "failed": failed,
        "success_rate": round(rate, 2),
        "duration_s": _num(s.get("Test Duration (s)")),
        "req_tput": _num(s.get("Req Throughput (req/s)")),
        "ttft_avg_ms": _num(s.get("Avg TTFT (ms)")),
        "ttft_p50_ms": _num(p50.get("TTFT (ms)")),
        "ttft_p90_ms": _num(p90.get("TTFT (ms)")),
        "ttft_p95_ms": _num(p95.get("TTFT (ms)")),
        "ttft_p99_ms": _num(p99.get("TTFT (ms)")),
        "tpot_avg_ms": _num(s.get("Avg TPOT (ms)")),
        "tpot_p50_ms": _num(p50.get("TPOT (ms)")),
        "tpot_p90_ms": _num(p90.get("TPOT (ms)")),
        "tpot_p95_ms": _num(p95.get("TPOT (ms)")),
        "tpot_p99_ms": _num(p99.get("TPOT (ms)")),
        "itl_avg_ms": _num(s.get("Avg ITL (ms)")),
        "latency_avg_s": _num(s.get("Avg Latency (s)")),
        "output_tput": out_tput,
        "total_tput": tot_tput,
        "output_tput_per_card": round(out_tput / out_div, 2) if out_tput is not None else None,
        "total_tput_per_card": round(tot_tput / cards, 2) if tot_tput is not None else None,
        "output_per_card_div": out_div,
        "input_tokens_avg": _num(s.get("Avg Input Tokens")),
        "output_tokens_avg": _num(s.get("Avg Output Tokens")),
        "kv_hit_rate": _num(s.get("KV Cache Hit Rate (%)")),
        "accept_rate": _num(s.get("Spec. Accept Rate")),
        "cards": cards,
        "p_cards": int((deploy_mode == "pd" and d_cards) and (cards - d_cards) or 0),
        "d_cards": d_cards,
        "deploy_mode": deploy_mode,
        "peak_enabled": bool(peak_enabled),
        "raw_summary": s,
    }
    # SLA verdict
    sla = sla or {}
    enabled = sla.get("enabled")
    if enabled is None:
        enabled = (_num(sla.get("ttft_ms"), 0) or 0) > 0 or (_num(sla.get("tpot_ms"), 0) or 0) > 0
    t_ttft = (_num(sla.get("ttft_ms"), 0) or 0) if enabled else 0
    t_tpot = (_num(sla.get("tpot_ms"), 0) or 0) if enabled else 0
    m_ttft = _metric(sla.get("ttft_metric"), "p90")
    m_tpot = _metric(sla.get("tpot_metric"), "p90")
    reasons = []
    fallbacks = []
    if t_ttft > 0:
        v, fb = _sla_value(m, "ttft", m_ttft)
        if fb:
            fallbacks.append("TTFT")
        if v is not None and v > t_ttft:
            reasons.append("%s TTFT %.0fms > %.0fms%s" % (SLA_METRIC_LABEL[m_ttft], v, t_ttft, "（回退avg）" if fb else ""))
    if t_tpot > 0:
        v, fb = _sla_value(m, "tpot", m_tpot)
        if fb:
            fallbacks.append("TPOT")
        if v is not None and v > t_tpot:
            reasons.append("%s TPOT %.1fms > %.1fms%s" % (SLA_METRIC_LABEL[m_tpot], v, t_tpot, "（回退avg）" if fb else ""))
    if rate < 99.99:
        reasons.append("成功率 %.1f%% < 100%%" % rate)
    if enabled or total:
        m["sla"] = {"enabled": bool(enabled),
                    "ttft_ms": t_ttft, "ttft_metric": m_ttft,
                    "tpot_ms": t_tpot, "tpot_metric": m_tpot,
                    "fallback": fallbacks,
                    "pass": len(reasons) == 0, "reasons": reasons}
    return clean_nan(m)


def _sla_value(m, kind, metric):
    """Pick the value used for SLA judgement: avg, p50, p90, p95 or p99.

    Returns (value, fell_back_to_avg): a missing percentile silently falls back
    to avg, and the caller must be able to say so in the verdict text."""
    if metric == "avg":
        return m.get("%s_avg_ms" % kind), False
    v = m.get("%s_%s_ms" % (kind, metric))
    if v is not None:
        return v, False
    return m.get("%s_avg_ms" % kind), True


def parse_accuracy(report_files, log_tail=""):
    """report_files: list of (path, json_obj). Returns a summary dict.

    evalscope >=1.15 report layout: {"dataset_name": "gsm8k", "num": 20,
    "metrics": [{"identity": {"name": "accuracy"}, "score": 0.95, "num": 20,
                 "num_correct": 19, "semantics": {"display_multiplier": 100, "display_unit": "%"}}]}
    older layout: {"name": ..., "score": ..., "metrics": [{"name": "Accuracy", "value": ...}]}
    """
    results = []
    for path, obj in report_files:
        if not isinstance(obj, dict):
            continue
        ds = obj.get("dataset_name") or obj.get("dataset") or obj.get("name") or path
        metrics = obj.get("metrics") or []
        found = False
        if isinstance(metrics, list):
            for mm in metrics:
                if not isinstance(mm, dict):
                    continue
                name = (mm.get("identity") or {}).get("name") or mm.get("name") or "score"
                score = mm.get("score")
                if score is None:
                    score = mm.get("value")
                if score is None:
                    continue
                sem = mm.get("semantics") or {}
                mult = sem.get("display_multiplier") or 1
                unit = sem.get("display_unit") or ""
                results.append({
                    "dataset": f"{ds}/{name}" if name != "accuracy" else ds,
                    "score": round(float(score) * mult, 4),
                    "score_raw": score,
                    "unit": unit,
                    "num": mm.get("num") or obj.get("num"),
                    "num_correct": mm.get("num_correct"),
                    "path": path,
                })
                found = True
        if not found:
            score = obj.get("score")
            if score is None:
                score = obj.get("accuracy")
            results.append({"dataset": ds, "score": score, "num": obj.get("num") or obj.get("num_samples"),
                            "num_correct": obj.get("num_correct"), "unit": "", "path": path})
    avg = None
    vals = [r["score"] for r in results if isinstance(r["score"], (int, float))]
    if vals:
        avg = round(sum(vals) / len(vals), 4)
    return {"kind": "accuracy", "results": results, "avg_score": avg}


def aggregate_rounds(round_metrics):
    """round_metrics: list of parse_accuracy() outputs, one per round (in order).

    Single round -> returned as-is (with rounds=1). Multiple rounds -> per-dataset
    mean / sample std / min / max across rounds (the AIME-style mean±std reporting).
    """
    if len(round_metrics) <= 1:
        out = dict(round_metrics[0]) if round_metrics else {"kind": "accuracy", "results": [], "avg_score": None}
        out["rounds"] = 1
        return out
    by_ds = {}
    for m in round_metrics:
        for r in m.get("results") or []:
            if isinstance(r.get("score"), (int, float)):
                e = by_ds.setdefault(r["dataset"], {"unit": r.get("unit"), "num": r.get("num"),
                                                "num_correct": [], "scores": []})
                if isinstance(r.get("num_correct"), (int, float)):
                    e["num_correct"].append(r["num_correct"])
                e["scores"].append(r["score"])
    results = []
    for ds, e in by_ds.items():
        xs = e["scores"]
        mean = sum(xs) / len(xs)
        std = (sum((x - mean) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5 if len(xs) > 1 else 0.0
        entry = {"dataset": ds, "score": round(mean, 4), "unit": e.get("unit") or "",
                 "num": e.get("num"),
                 "num_correct": (round(sum(e["num_correct"]) / len(e["num_correct"])) if e.get("num_correct") else None),
                 "rounds": len(xs), "scores": [round(x, 4) for x in xs],
                 "std": round(std, 4), "min": round(min(xs), 4), "max": round(max(xs), 4)}
        if len(xs) < len(round_metrics):
            entry["incomplete_rounds"] = True
        results.append(entry)
    vals = [r["score"] for r in results]
    return {"kind": "accuracy", "results": results,
            "avg_score": round(sum(vals) / len(vals), 4) if vals else None,
            "rounds": len(round_metrics)}
