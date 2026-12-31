"""LLMTest console – FastAPI application."""
import json
import os
import threading
import time
from typing import Any

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import builder, db, sshutil
from .runner import runner

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


@asynccontextmanager
async def lifespan(_app):
    db.init()
    # runs that were in flight when the process last exited cannot be resumed
    with db.conn() as c:
        c.execute("UPDATE runs SET status='failed', finished_at=?, error=? WHERE status IN ('running','queued')",
                  (time.strftime("%Y-%m-%d %H:%M:%S"), "控制器重启，运行中断"))
        c.execute("UPDATE run_cases SET status='skipped' WHERE status IN ('pending','running')")
        c.commit()
    # best-effort, off the startup path: kill evalscope processes the previous
    # process left on registered machines (they would keep load-testing alone)
    def _sweep_orphans():
        for m in db.list_entities("machine"):
            if m.get("kind") == "local" or not m.get("host"):
                continue
            ok, msg = runner.clean_machine(m)
            print(f"[llmtest] startup orphan sweep {m['name']}: ok={ok} {msg}", flush=True)
    threading.Thread(target=_sweep_orphans, daemon=True).start()
    yield


app = FastAPI(title="LLMTest Console", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def no_cache_static(request, call_next):
    # static assets carry no Cache-Control by default; browsers then apply heuristic caching and
    # keep serving a stale app.js after an upgrade. Force revalidation (ETag/304) on every load.
    resp = await call_next(request)
    p = request.url.path
    if p == "/" or p.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

FINAL = {"success", "failed", "cancelled"}


# ---------------- helpers ----------------

def mask(s):
    if not s:
        return ""
    return (s[:4] + "…" + s[-4:]) if len(s) > 12 else "••••"


def public(kind, row):
    if not row:
        return row
    r = dict(row)
    if kind == "service":
        r["api_key_masked"] = mask(r.pop("api_key", "") or "")
        r["has_key"] = bool(row.get("api_key"))
    if kind == "machine":
        r["password_masked"] = mask(r.pop("password", "") or "")
        r["has_password"] = bool(row.get("password"))
    if kind == "case":
        try:
            r["params"] = json.loads(r.get("params") or "{}")
        except Exception:  # noqa: BLE001
            r["params"] = {}
    if kind == "project":
        try:
            r["case_ids"] = json.loads(r.get("case_ids") or "[]")
        except Exception:  # noqa: BLE001
            r["case_ids"] = []
    return r


def machine_target(m):
    return sshutil.SSHTarget(m["host"], m["port"], m["username"], m.get("password") or "")


def run_on_machine(machine, cmd, timeout=60):
    """Run cmd on a machine (ssh or local). Returns (rc, out)."""
    if machine.get("kind") == "local":
        import subprocess
        p = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    sess = machine_target(machine).open_session()
    try:
        return sess.run(cmd, timeout)
    finally:
        sess.close()


def curl_check_cmd(service, path="/models"):
    url = service["base_url"].rstrip("/")
    # derive a models endpoint from the chat/completions URL when possible
    base = url
    for suffix in ("/chat/completions", "/completions", "/responses"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    models_url = base + path
    key = service.get("api_key") or ""
    cmd = (
        f"curl -s -m 20 -o /tmp/llmtest_body -w '%{{http_code}} %{{time_total}}' "
        f"-H {sshutil.shq('Authorization: Bearer ' + key)} {sshutil.shq(models_url)}"
    )
    return cmd, models_url


# ---------------- root ----------------

@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


# ---------------- generic CRUD (registered per entity so `/api/runs` etc. are never shadowed) ----------------

def _register_crud(kind: str):
    @app.get(f"/api/{kind}s", tags=[kind])
    def list_items():
        return [public(kind, r) for r in db.list_entities(kind)]

    @app.post(f"/api/{kind}s", tags=[kind])
    def create_item(body: dict = None):
        try:
            eid = db.create_entity(kind, body or {})
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, str(e))
        return public(kind, db.get_entity(kind, eid))

    @app.put(f"/api/{kind}s/{{eid}}", tags=[kind])
    def update_item(eid: int, body: dict = None):
        if not db.get_entity(kind, eid):
            raise HTTPException(404, "not found")
        db.update_entity(kind, eid, body or {})
        return public(kind, db.get_entity(kind, eid))

    @app.delete(f"/api/{kind}s/{{eid}}", tags=[kind])
    def delete_item(eid: int):
        if not db.get_entity(kind, eid):
            raise HTTPException(404, "not found")
        db.delete_entity(kind, eid)
        return {"ok": True}


for _kind in ("service", "machine", "case", "project"):
    _register_crud(_kind)


# ---------------- checks ----------------

@app.post("/api/machines/{mid}/check")
def check_machine(mid: int):
    m = db.get_entity("machine", mid)
    if not m:
        raise HTTPException(404)
    info = {}
    try:
        if m.get("kind") == "local":
            cmd = "hostname; uname -m; nproc; echo mem=$(free -g | awk 'NR==2{print $2}')G; " \
                  f"{m.get('evalscope_bin') or 'evalscope'} --version 2>&1 | tail -1"
            rc, out = run_on_machine(m, cmd, timeout=40)
        else:
            cmd = ("hostname; uname -m; nproc; echo mem=$(free -g | awk 'NR==2{print $2}')G; "
                   f"{m.get('evalscope_bin') or 'evalscope'} --version 2>&1 | tail -1; "
                   f"{m.get('python_bin') or 'python3'} --version 2>&1")
            rc, out = run_on_machine(m, cmd, timeout=40)
        lines = [l for l in out.strip().splitlines() if l.strip()]
        info = {"ok": rc == 0 and bool(lines), "hostname": lines[0] if lines else "",
                "arch": lines[1] if len(lines) > 1 else "", "cpus": lines[2] if len(lines) > 2 else "",
                "mem": lines[3] if len(lines) > 3 else "",
                "evalscope": lines[4] if len(lines) > 4 else "", "raw": out[-600:]}
        status = "online" if info["ok"] else "error"
    except Exception as e:  # noqa: BLE001
        info = {"ok": False, "raw": f"{type(e).__name__}: {e}"}
        status = "offline"
    db.update_entity("machine", mid, {"status": status, "checked_at": time.strftime("%Y-%m-%d %H:%M:%S")})
    return info


@app.post("/api/machines/{mid}/clean-orphans")
def clean_machine_orphans(mid: int):
    """Kill leftover test processes (previous controller's setsid steps) on a machine."""
    m = db.get_entity("machine", mid)
    if not m:
        raise HTTPException(404)
    ok, msg = runner.clean_machine(m)
    return {"ok": ok, "message": msg}


@app.post("/api/services/{sid}/check")
def check_service(sid: int, machine_id: int = 0):
    s = db.get_entity("service", sid)
    if not s:
        raise HTTPException(404)
    cmd, models_url = curl_check_cmd(s)
    result = {"url": models_url, "from": "controller"}
    try:
        if machine_id:
            m = db.get_entity("machine", machine_id)
            if not m:
                raise HTTPException(404, "machine not found")
            result["from"] = m["name"]
            rc, out = run_on_machine(m, cmd + "; echo; head -c 400 /tmp/llmtest_body", timeout=40)
            lines = out.strip().splitlines()
            code_time = lines[0] if lines else ""
            result["body"] = "\n".join(lines[1:])[:400]
        else:
            import urllib.request
            req = urllib.request.Request(models_url, headers={"Authorization": "Bearer " + (s.get("api_key") or "")})
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=15) as resp:
                result["body"] = resp.read(400).decode("utf-8", "replace")
                code_time = f"{resp.status} {time.time() - t0:.2f}"
        parts = code_time.split()
        result["http_code"] = parts[0] if parts else ""
        result["latency_s"] = parts[1] if len(parts) > 1 else ""
        result["ok"] = result["http_code"] == "200"
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        result.update(ok=False, error=f"{type(e).__name__}: {e}")
    return result


# ---------------- case preview ----------------

@app.post("/api/cases/preview")
def preview_case(body: dict):
    case = body.get("case") or {}
    sid = body.get("service_id") or case.get("service_id")
    mid = body.get("machine_id")
    service = db.get_entity("service", sid) if sid else None
    machine = db.get_entity("machine", mid) if mid else None
    if not service:
        raise HTTPException(400, "请选择被测服务")
    params = case.get("params") or {}
    ctype = case.get("type") or "perf"
    rundir = "~/llmtest/runs/<run>/<case>"
    bin_ = (machine or {}).get("evalscope_bin") or "evalscope"
    if ctype == "accuracy":
        steps = [("精度评测", builder.accuracy_argv(builder.norm_accuracy(params), service["model"], service["base_url"], f"{rundir}/work"))]
    elif ctype == "warmup":
        d = builder.norm_warmup(params)
        steps = [(s["label"], s["argv"]) for s in builder.warmup_steps(d, service["model"], service["base_url"], rundir)]
    else:
        d = builder.norm_perf(params)
        steps = [(s["label"], s["argv"]) for s in builder.case_steps(d, service["model"], service["base_url"], rundir)]
    parts = []
    for label, argv in steps:
        script = builder.render_script(argv, rundir, bin_)
        script = script.replace("--api-key $(cat .api_key)", "--api-key ******")
        parts.append("# ===== %s =====" % label + "\n" + script)
    return {"script": "\n".join(parts), "service": service["name"], "machine": (machine or {}).get("name")}


# ---------------- runs ----------------

@app.post("/api/projects/{pid}/run")
def run_project(pid: int):
    existing = db.q("SELECT id FROM runs WHERE project_id=? AND status IN ('queued','running') ORDER BY id DESC LIMIT 1", (pid,))
    if existing:
        raise HTTPException(409, f"该工程已有进行中的 run #{existing[0]['id']}，请先取消或等待完成")
    try:
        rid = runner.start_project_run(pid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return db.get_run(rid)


@app.post("/api/cases/{cid}/run")
def run_case_direct(cid: int, body: dict = None):
    """Run one case right away: creates (or reuses) a temp project bound to the
    given service + machine, then starts it. Saves an API client the manual
    project step for ad-hoc runs."""
    body = body or {}
    case = db.get_entity("case", cid)
    if not case:
        raise HTTPException(404, "用例不存在")
    try:
        sid, mid = int(body["service_id"]), int(body["machine_id"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "需要 service_id 与 machine_id")
    if not db.get_entity("service", sid):
        raise HTTPException(404, "被测服务不存在")
    if not db.get_entity("machine", mid):
        raise HTTPException(404, "测试机器不存在")
    pid = None
    for p in db.list_entities("project"):
        try:
            ids = json.loads(p.get("case_ids") or "[]")
        except Exception:  # noqa: BLE001
            ids = []
        if (p.get("service_id") == sid and p.get("machine_id") == mid
                and ids == [cid] and str(p.get("name") or "").startswith("tmp-")):
            pid = p["id"]
            break
    if pid is None:
        base_name = str(body.get("name") or f"tmp-{case['name']}").strip()
        if not base_name.startswith("tmp-"):
            base_name = "tmp-" + base_name
        payload = {"name": base_name, "service_id": sid, "machine_id": mid, "case_ids": [cid],
                   "description": "临时工程（按用例直接运行时自动创建，可复用）"}
        try:
            pid = db.create_entity("project", payload)
        except Exception:  # noqa: BLE001 - UNIQUE(name) clash with a non-tmp project
            payload["name"] = f"{base_name}-{int(time.time())}"
            pid = db.create_entity("project", payload)
    try:
        rid = runner.start_project_run(pid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return db.get_run(rid)


@app.get("/api/runs")
def list_runs(limit: int = 100, with_metrics: bool = False):
    return db.list_runs(limit, with_metrics=with_metrics)


@app.get("/api/runs/{rid}")
def get_run(rid: int):
    run = db.get_run(rid)
    if not run:
        raise HTTPException(404)
    return run


@app.get("/api/runs/{rid}/log")
def run_log(rid: int, offset: int = 0, limit: int = 2000):
    st = runner.get_state(rid)
    if st:
        lines, total = st.snapshot(offset)
        return {"lines": lines[:limit], "next": offset + len(lines[:limit]), "total": total}
    run = db.get_run(rid)
    if not run or not run.get("log_file") or not os.path.exists(run["log_file"]):
        return {"lines": [], "next": 0, "total": 0}
    with open(run["log_file"], "r", encoding="utf-8", errors="replace") as f:
        all_lines = f.read().split("\n")
    chunk = all_lines[offset: offset + limit]
    return {"lines": chunk, "next": offset + len(chunk), "total": len(all_lines)}


@app.post("/api/runs/{rid}/cancel")
def cancel_run(rid: int):
    if not db.get_run(rid):
        raise HTTPException(404)
    ok = runner.cancel(rid)
    return {"ok": ok}


@app.get("/api/runs/{rid}/events")
def run_events(rid: int, frm: int = 0):
    """SSE: log lines + status snapshots until the run finishes."""
    run = db.get_run(rid)
    if not run:
        raise HTTPException(404)

    def sse(event, obj):
        return f"event: {event}\ndata: {json.dumps(obj, ensure_ascii=False)}\n\n"

    def gen():
        cursor = frm
        last_status = None
        last_sent = time.time()
        while True:
            st = runner.get_state(rid)
            if st:
                lines, total = st.snapshot(cursor)
            else:
                chunk = run_log(rid, cursor)
                lines, total = chunk["lines"], chunk["total"]
            if lines:
                # one SSE frame for the whole batch: replaying a 5k-line log used to mean 5k events
                yield sse("log", {"i": cursor, "lines": lines})
            cursor += len(lines)
            cur = db.get_run(rid)
            snap = {"status": cur["status"], "done": cur["done_cases"], "passed": cur["passed_cases"],
                    "total": cur["total_cases"], "cursor": cursor, "line_total": total,
                    "finished_at": cur.get("finished_at"),
                    "cases": [{"idx": c["idx"], "name": c["case_name"], "status": c["status"],
                               "duration_s": c["duration_s"], "error": c.get("error")} for c in cur["cases"]]}
            sig = {k: v for k, v in snap.items() if k != "cursor"}
            if sig != last_status:
                yield sse("status", snap)
                last_status = sig
            finished = (st.finished if st else cur["status"] in FINAL)
            if finished and cursor >= total:
                yield sse("result", db.get_run(rid))
                yield sse("end", {})
                break
            if time.time() - last_sent > 10 and not lines:
                yield ": keepalive\n\n"
            last_sent = time.time()
            time.sleep(0.6)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/overview")
def overview():
    counts = {k: len(db.list_entities(k)) for k in ("service", "machine", "case", "project")}
    runs = db.list_runs(8)
    all_runs = db.q("SELECT status, COUNT(*) n FROM runs GROUP BY status")
    by = {r["status"]: r["n"] for r in all_runs}
    return {"counts": counts, "recent": runs, "by_status": by,
            "total_runs": sum(by.values())}


@app.get("/api/runs/{rid}/report")
def run_report(rid: int):
    """Render a standalone HTML report of a finished run."""
    run = db.get_run(rid)
    if not run:
        raise HTTPException(404)
    rows = []
    for c in run["cases"]:
        m = c.get("metrics") or {}
        if m.get("kind") == "perf":
            levels = m.get("levels") or []
            if not any((lv.get("metrics") or {}) for lv in levels):
                levels = [{"parallel": m.get("concurrency"), "metrics": m}]
            for lv in levels:
                if lv.get("metrics"):
                    rows.append((f"{c['case_name']} @并发{lv.get('parallel')}", lv["metrics"]))
        elif m.get("kind") == "warmup":
            rows.append((c["case_name"] + " (预热)", m))
    html = ["<html><head><meta charset='utf-8'><title>LLMTest report</title>",
            "<style>body{font-family:system-ui;background:#0f1115;color:#e6e8ee;padding:24px}"
            "table{border-collapse:collapse;margin-top:12px}td,th{border:1px solid #2a2f3a;padding:6px 10px;font-size:13px}"
            "th{background:#161a22}h1{font-size:20px}h2{font-size:15px;margin-top:24px;color:#9aa3b2}"
            ".pass{color:#4ade80}.fail{color:#f87171}</style></head><body>",
            f"<h1>运行 #{rid} · {run['project_name']} · {run['status']}</h1>",
            f"<p>服务 {run['service_name']} · 机器 {run['machine_name']} · 开始 {run['started_at']} · 结束 {run.get('finished_at')}</p>"]
    if rows:
        _m0 = rows[0][1] or {}
        _pd = (_m0.get("deploy_mode") or "pd") == "pd"
        _oc = ("单D卡输出(÷%s)" % _m0.get("output_per_card_div")) if _pd else ("单卡输出(÷%s)" % _m0.get("output_per_card_div"))
        _tc = "单卡总吞吐(÷%s)" % (_m0.get("cards") or "?")
        html.append("<h2>性能结果</h2><table><tr><th>用例</th><th>并发</th><th>数据条数</th><th>成功率</th><th>RPS</th><th>avg TTFT</th>"
                    "<th>P50 TTFT</th><th>P90 TTFT</th><th>P95 TTFT</th><th>P99 TTFT</th><th>avg TPOT</th>"
                    "<th>P50 TPOT</th><th>P90 TPOT</th><th>P99 TPOT</th><th>avg E2E</th><th>输入tok</th><th>输出tok</th><th>输出吞吐</th>"
                    f"<th>总吞吐</th><th>{_oc}</th><th>{_tc}</th><th>KV命中</th><th>SLA</th></tr>")
        LM = {"avg": "avg", "p50": "P50", "p90": "P90", "p95": "P95", "p99": "P99"}
        for name, m in rows:
            sla = m.get("sla") or {}
            verdict = "—" if not sla else ("<span class=pass>PASS</span>" if sla.get("pass") else "<span class=fail>FAIL</span>")
            if sla and sla.get("enabled"):
                tg = []
                if sla.get("ttft_ms"):
                    tg.append("%s TTFT&le;%sms" % (LM.get(sla.get("ttft_metric"), "P90"), int(sla["ttft_ms"])))
                if sla.get("tpot_ms"):
                    tg.append("%s TPOT&le;%sms" % (LM.get(sla.get("tpot_metric"), "P90"), int(sla["tpot_ms"])))
                verdict += "<br><small>" + " / ".join(tg) + "</small>"
            elif sla:
                verdict += "<br><small>仅成功率</small>"
            f = lambda v, u="": "—" if v is None else (f"{v:.1f}{u}" if isinstance(v, float) else f"{v}{u}")  # noqa: E731
            html.append("<tr>" + "".join(f"<td>{x}</td>" for x in [
                name, f(m.get("concurrency")), f(m.get("total")), f(m.get("success_rate"), "%"), f(m.get("req_tput")),
                f(m.get("ttft_avg_ms"), "ms"),
                f(m.get("ttft_p50_ms"), "ms"), f(m.get("ttft_p90_ms"), "ms"), f(m.get("ttft_p95_ms"), "ms"), f(m.get("ttft_p99_ms"), "ms"),
                f(m.get("tpot_avg_ms"), "ms"), f(m.get("tpot_p50_ms"), "ms"),
                f(m.get("tpot_p90_ms"), "ms"), f(m.get("tpot_p99_ms"), "ms"), f(m.get("latency_avg_s"), "s"),
                f(m.get("input_tokens_avg")), f(m.get("output_tokens_avg")),
                f(m.get("output_tput")), f(m.get("total_tput")),
                f(m.get("output_tput_per_card")), f(m.get("total_tput_per_card")),
                f(m.get("kv_hit_rate"), "%"), verdict]) + "</tr>")
        html.append("</table>")
    acc = [c for c in run["cases"] if (c.get("metrics") or {}).get("kind") == "accuracy"]
    if acc:
        html.append("<h2>精度结果</h2><table><tr><th>用例</th><th>数据集</th><th>得分</th><th>备注</th></tr>")
        for c in acc:
            m = c["metrics"] or {}
            base_notes = []
            if c.get("status") in ("failed", "cancelled"):
                base_notes.append(f"用例未完成({c.get('status')})，以下为部分数据")
            if m.get("partial"):
                base_notes.append("部分轮次未完成")
            base_notes += m.get("warnings") or []
            rounds = m.get("rounds") or 1
            for r in m.get("results", []):
                notes = list(base_notes)
                cell = r.get("score")
                if rounds > 1 and r.get("std") is not None:
                    cell = f"{r.get('score')} ± {r.get('std')} <small>(各轮 {', '.join(str(s) for s in r.get('scores', []))})</small>"
                if r.get("incomplete_rounds"):
                    notes.append(f"{r.get('dataset')} 缺部分轮次")
                html.append(f"<tr><td>{c['case_name']}</td><td>{r.get('dataset')}</td><td>{cell}</td>"
                            f"<td><small>{'<br>'.join(notes)}</small></td></tr>")
        html.append("</table>")
    html.append("</body></html>")
    return JSONResponse({"html": "\n".join(html)})
