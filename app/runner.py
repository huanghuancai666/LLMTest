"""Run orchestration: build per-case scripts, launch on the target machine,
stream logs back, parse results."""
import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import builder, db, sshutil


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


class RunState:
    def __init__(self, run_id, log_file):
        self.run_id = run_id
        self.lines = []
        self.lock = threading.Lock()
        self.status = "queued"
        self.cancelled = False
        self.finished = False
        self.stop_event = threading.Event()
        self.proc = None
        self.session = None
        self.stream_session = None
        self.log_file = log_file
        self.log_fh = open(log_file, "a", encoding="utf-8", errors="replace") if log_file else None

    def log(self, text):
        if text is None:
            return
        s = str(text).replace("\r", "")
        with self.lock:
            for ln in s.split("\n"):
                self.lines.append(ln)
            if len(self.lines) > 200000:
                del self.lines[:50000]
        if self.log_fh:
            try:
                self.log_fh.write(s.rstrip("\n") + "\n")
                self.log_fh.flush()
            except Exception:  # noqa: BLE001
                pass

    def snapshot(self, from_idx=0):
        with self.lock:
            return list(self.lines[from_idx:]), len(self.lines)

    def close(self):
        try:
            if self.log_fh:
                self.log_fh.close()
        except Exception:  # noqa: BLE001
            pass
        for s in (self.session, self.stream_session):
            try:
                if s is not None:
                    s.close()
            except Exception:  # noqa: BLE001
                pass


class Runner:
    def __init__(self):
        self.states = {}
        self.lock = threading.Lock()
        self._sem = {}
        self._sem_lock = threading.Lock()

    # ---------- public ----------
    def get_state(self, run_id):
        with self.lock:
            return self.states.get(run_id)

    def machine_sem(self, mid):
        with self._sem_lock:
            if mid not in self._sem:
                self._sem[mid] = threading.Semaphore(1)
            return self._sem[mid]

    def start_project_run(self, project_id):
        project = db.get_entity("project", project_id)
        if not project:
            raise ValueError("测试工程不存在")
        service = db.get_entity("service", project["service_id"]) if project.get("service_id") else None
        machine = db.get_entity("machine", project["machine_id"]) if project.get("machine_id") else None
        if not service:
            raise ValueError("测试工程未绑定被测服务")
        if not machine:
            raise ValueError("测试工程未绑定测试机器")
        case_ids = json.loads(project.get("case_ids") or "[]")
        cases = [db.get_entity("case", cid) for cid in case_ids]
        cases = [c for c in cases if c]
        if not cases:
            raise ValueError("测试工程未包含任何测试用例")
        rid = db.create_run(project, service, machine, cases)
        run = db.q1("SELECT log_file FROM runs WHERE id=?", (rid,))
        st = RunState(rid, run["log_file"])
        with self.lock:
            self.states[rid] = st
        t = threading.Thread(target=self._execute, args=(st, project, service, machine, cases), daemon=True)
        t.start()
        return rid

    def cancel(self, run_id):
        st = self.get_state(run_id)
        if not st or st.finished:
            return False
        st.cancelled = True
        st.stop_event.set()
        st.log("[llmtest] 收到取消请求，正在终止当前用例…")
        try:
            if st.session is not None:
                st.session.run("bash kill.sh", timeout=30)
            elif st.proc is not None:
                try:
                    st.proc.terminate()
                except Exception:  # noqa: BLE001
                    pass
        except Exception as e:  # noqa: BLE001
            st.log(f"[llmtest] 终止进程时出错: {e}")
        return True

    # ---------- execution ----------
    def _execute(self, st, project, service, machine, cases):
        sem = self.machine_sem(machine["id"])
        st.log(f"[llmtest] 测试工程《{project['name']}》已提交，目标机器 {machine['name']}，共 {len(cases)} 条用例")
        if not sem.acquire(blocking=False):
            st.log("[llmtest] 该机器上已有任务在运行，本次运行排队等待…")
            sem.acquire()
        try:
            if st.cancelled:
                self._finish(st, "cancelled", 0)
                return
            db.update_run(st.run_id, status="running", started_at=now())
            st.status = "running"
            base = self._prepare_machine(st, machine)
            if base is None:
                self._finish(st, "failed", 0)
                return
            passed = 0
            done = 0
            for i, case in enumerate(cases):
                if st.cancelled:
                    self._skip_remaining(st, i)
                    break
                rc_row = db.q1("SELECT * FROM run_cases WHERE run_id=? AND idx=?", (st.run_id, i))
                db.update_run_case(rc_row["id"], status="running", started_at=now())
                st.log("")
                st.log(f"===== [{i + 1}/{len(cases)}] 用例《{case['name']}》 type={case.get('type')} 开始 {now()} =====")
                t0 = time.time()
                try:
                    ok, metrics, err, outdir = self._run_case(st, base, machine, service, case, i)
                except Exception as e:  # noqa: BLE001
                    ok, metrics, err, outdir = False, None, f"{type(e).__name__}: {e}", ""
                    st.log(f"[llmtest] 用例执行异常: {err}")
                dur = round(time.time() - t0, 1)
                status = "success" if ok else ("cancelled" if st.cancelled else "failed")
                db.update_run_case(
                    rc_row["id"], status=status, finished_at=now(), duration_s=dur,
                    metrics=json.dumps(metrics, ensure_ascii=False) if metrics else None,
                    error=err, outputs_dir=outdir,
                )
                done += 1
                if ok and metrics and self._case_passed(metrics):
                    passed += 1
                db.update_run(st.run_id, done_cases=done, passed_cases=passed)
                st.log(f"===== [{i + 1}/{len(cases)}] 用例《{case['name']}》结束 status={status} 用时={dur}s =====")
                if st.cancelled:
                    self._skip_remaining(st, i + 1)
                    break
            final = "cancelled" if st.cancelled else ("success" if passed == len(cases) else "failed")
            self._finish(st, final, passed)
        finally:
            sem.release()

    def _finish(self, st, status, passed):
        st.status = status
        st.finished = True
        db.update_run(st.run_id, status=status, finished_at=now(), passed_cases=passed)
        st.log(f"[llmtest] 运行结束 status={status} 通过 {passed} 项 {now()}")
        st.close()

    def _skip_remaining(self, st, start):
        rows = db.q("SELECT * FROM run_cases WHERE run_id=? AND idx>=? AND status='pending'", (st.run_id, start))
        for r in rows:
            db.update_run_case(r["id"], status="skipped")

    @staticmethod
    def _case_passed(metrics):
        if not isinstance(metrics, dict):
            return False
        kind = metrics.get("kind")
        if kind == "perf":
            if metrics.get("levels") is not None:
                return bool(metrics.get("peak_pass"))
            sla = metrics.get("sla") or {}
            return bool(sla.get("pass")) and metrics.get("success_rate", 0) >= 99.99
        if kind == "warmup":
            return metrics.get("success_rate", 0) >= 99.99
        if kind == "accuracy":
            return True
        return False

    # ---------- machine prep ----------
    def _prepare_machine(self, st, machine):
        """Return an absolute base dir on the machine (or None on failure)."""
        wd = (machine.get("workdir") or "~/llmtest").strip()
        if machine.get("kind") == "local":
            base = os.path.abspath(os.path.expanduser(wd))
            os.makedirs(base, exist_ok=True)
            st.log(f"[llmtest] 本地执行模式，工作目录 {base}")
            return base
        try:
            target = sshutil.SSHTarget(
                machine["host"], machine["port"], machine["username"], machine["password"]
            )
            # two separate connections: one for commands/watchdog, one dedicated to
            # the log stream (opening a channel while another thread is inside
            # Transport.open_channel deadlocks in paramiko).
            sess = target.open_session()
            st.session = sess
            st.stream_session = target.open_session()
            expr = wd if "$" in wd else (('"$HOME"' + wd[1:]) if wd.startswith("~") else builder.shq(wd))
            rc, out = sess.run(f"mkdir -p {expr} && cd {expr} && pwd", timeout=40)
            if rc != 0:
                st.log(f"[llmtest] 连接测试机失败 rc={rc}: {out.strip()[:300]}")
                return None
            base = out.strip().splitlines()[-1]
            rc2, env = sess.run("hostname; nproc; free -g | awk 'NR==2{print $2}'; uname -m", timeout=30)
            st.log(f"[llmtest] 已连接测试机 {machine['name']} ({base})\n[llmtest] {env.strip()}")
            return base
        except Exception as e:  # noqa: BLE001
            st.log(f"[llmtest] 连接测试机失败: {type(e).__name__}: {e}")
            return None

    # ---------- single case ----------
    def _run_case(self, st, base, machine, service, case, idx):
        rundir = f"{base}/runs/{st.run_id}/{idx}_{case['id']}"
        is_local = machine.get("kind") == "local"
        ctype = case.get("type", "perf")
        params = json.loads(case.get("params") or "{}")

        # 1. clean dir + api key
        if is_local:
            os.makedirs(rundir, exist_ok=True)
            with open(os.path.join(rundir, ".api_key"), "w") as f:
                f.write(service.get("api_key") or "")
            os.chmod(os.path.join(rundir, ".api_key"), 0o600)
            r = lambda cmd, timeout=60: self._local_run(rundir, cmd, timeout)  # noqa: E731
            put = lambda text, name: open(os.path.join(rundir, name), "w").write(text)  # noqa: E731
        else:
            sess = st.session
            sess.run(f"rm -rf {builder.shq(rundir)} && mkdir -p {builder.shq(rundir)}", timeout=40)
            sess.put_text(service.get("api_key") or "", f"{rundir}/.api_key")
            sess.run(f"chmod 600 {builder.shq(rundir)}/.api_key", timeout=20)
            r = lambda cmd, timeout=60: sess.run(f"cd {builder.shq(rundir)} && {cmd}", timeout)  # noqa: E731
            put = lambda text, name: sess.put_text(text, f"{rundir}/{name}")  # noqa: E731

        evalscope_bin = machine.get("evalscope_bin") or "evalscope"
        py = machine.get("python_bin") or "python3"
        model = service["model"]
        url = service["base_url"]

        # 2. plan steps
        d = None
        if ctype == "accuracy":
            a = builder.norm_accuracy(params)
            rounds = a.get("rounds", 1)
            steps = [{"name": "eval" if rounds == 1 else "r%d" % (i + 1), "kind": "accuracy",
                      "label": "精度评测" if rounds == 1 else "精度评测 第%d/%d轮" % (i + 1, rounds),
                      "argv": builder.accuracy_argv(a, model, url,
                                                    f"{rundir}/work" if rounds == 1 else f"{rundir}/work_r{i + 1}"),
                      "outputs_dir": f"{rundir}/work" if rounds == 1 else f"{rundir}/work_r{i + 1}"}
                     for i in range(rounds)]
        elif ctype == "warmup":
            d = builder.norm_warmup(params)
            steps = builder.warmup_steps(d, model, url, rundir)
        else:
            d = builder.norm_perf(params)
            steps = builder.case_steps(d, model, url, rundir)

        put(_KILL_SH, "kill.sh")
        r("chmod +x kill.sh", timeout=20)
        if d is not None and d.get("dataset") == "custom":
            put(builder.prompts_gen_py(), "gen_prompts.py")

        levels, warmup_metrics, stopped, first_err = [], None, None, None
        acc_dirs = []
        for si, step in enumerate(steps):
            if st.cancelled:
                stopped = "cancelled"
                break
            st.log(f"[llmtest] --- 步骤 {si + 1}/{len(steps)}: {step.get('label') or step['name']}")
            # dataset (custom perf / warm-up)
            if d is not None and d.get("dataset") == "custom" and step.get("dataset_path"):
                if step["kind"] == "warmup" and d.get("prefix_enabled"):
                    out_path, pf, n_gen, off = "/dev/null", f"{rundir}/prefix_warmup.txt", 1, 0
                else:
                    out_path, pf, n_gen = step["dataset_path"], "", max(step["number"] + 8, 16)
                    off = 1000 * (step.get("index", 0) + 1)
                rc, out = self._gen_dataset(r, py, d, n_gen, off, out_path, pf)
                if rc != 0:
                    first_err = f"生成数据集失败 rc={rc}: {out[:200]}"
                    st.log(f"[llmtest] {first_err}")
                    break
                if step["kind"] != "warmup" or not d.get("prefix_enabled"):
                    st.log(f"[llmtest] 数据集 {out_path.split('/')[-1]}: {out.strip()[-60:]}")
            script = builder.render_script(step["argv"], rundir, evalscope_bin, status_name=f"run_{step['name']}.status")
            sh = f"run_{step['name']}.sh"
            put(script, sh)
            r(f"chmod +x {sh}", timeout=20)
            logname, statusname = f"run_{step['name']}.log", f"run_{step['name']}.status"
            # launch detached
            if is_local:
                proc = subprocess.Popen(["bash", sh], cwd=rundir,
                                        stdout=open(os.path.join(rundir, logname), "w"),
                                        stderr=subprocess.STDOUT, start_new_session=True)
                st.proc = proc
                pid = proc.pid
            else:
                rc, out = st.session.run(
                    f"cd {builder.shq(rundir)} && (setsid nohup bash {sh} >{logname} 2>&1 </dev/null & echo $! > run.pid); cat run.pid",
                    timeout=30,
                )
                pid = out.strip().splitlines()[-1] if out.strip() else "?"
            st.log(f"[llmtest] 已启动 (pid={pid})，日志实时输出：")
            status_txt = self._follow(st, rundir, is_local, pid, logname, statusname)
            mrc = re.search(r"EXITCODE=(-?\d+)", status_txt or "")
            rc = int(mrc.group(1)) if mrc else 0
            if st.cancelled:
                stopped = "cancelled"
                break
            if step["kind"] == "accuracy":
                acc_dirs.append(step["outputs_dir"])
                if rc != 0:
                    first_err = f"rc={rc}"
                    st.log(f"[llmtest] 本轮评测退出码 {rc}")
                    break
                continue
            metrics, err = self._collect_perf_dir(r, step["outputs_dir"], service, d)
            if metrics is None:
                first_err = err or f"rc={rc}"
                st.log(f"[llmtest] 步骤无结果: {first_err}")
                if step["kind"] == "level":
                    levels.append({"parallel": step.get("parallel"), "number": step.get("number"),
                                   "metrics": None, "error": first_err})
                break
            if step["kind"] == "warmup":
                warmup_metrics = metrics
                if metrics.get("success_rate", 0) < 99.99:
                    first_err = f"预热成功率 {metrics.get('success_rate')}% < 100%"
                    st.log(f"[llmtest] {first_err}，按技能口径暂停该用例")
                    break
                st.log(f"[llmtest] 预热完成：成功率 {metrics['success_rate']}% 平均 TTFT {metrics.get('ttft_avg_ms')}ms")
                continue
            levels.append({"parallel": step["parallel"], "number": step["number"], "metrics": metrics})
            sla = metrics.get("sla") or {}
            st.log("[llmtest] 并发 %s: 成功率 %s%% · P90 TTFT %sms · P90 TPOT %sms · 输出 %stok/s · KV命中 %s%% · SLA %s" % (
                step["parallel"], metrics.get("success_rate"), metrics.get("ttft_p90_ms"),
                metrics.get("tpot_p90_ms"), metrics.get("output_tput"), metrics.get("kv_hit_rate"),
                "PASS" if sla.get("pass") else "FAIL"))
            if rc != 0:
                first_err = f"rc={rc}"
                break
            if d.get("peak_mode") == "stop_on_fail" and sla and not sla.get("pass"):
                stopped = f"并发 {step['parallel']} 未达标，按摸高策略停止"
                st.log(f"[llmtest] {stopped}")
                break

        if ctype == "accuracy":
            metrics, err = self._collect_accuracy(st, rundir, is_local, r, acc_dirs)
            ok = metrics is not None and not first_err
            return ok, metrics, (None if ok else (err or first_err or "无结果")), rundir

        if ctype == "warmup":
            ok = warmup_metrics is not None and warmup_metrics.get("success_rate", 0) >= 99.99
            if warmup_metrics is not None:
                warmup_metrics = dict(warmup_metrics, kind="warmup")
            return ok, warmup_metrics, (None if ok else (first_err or "预热失败")), rundir

        result = builder.promote(d, levels, warmup_metrics, stopped)
        valid = [lv for lv in levels if lv.get("metrics")]
        ok = bool(valid) and first_err is None and any(m["metrics"].get("success_rate", 0) >= 99.99 for m in valid)
        return ok, result, (None if ok else (first_err or "所有档位均无有效结果")), rundir

    def _gen_dataset(self, r, py, d, n, offset, out_path, prefix_file=""):
        pf = builder.shq(prefix_file) if prefix_file else "''"
        cmd = (f"{py} gen_prompts.py {n} {d['input_chars']} {d['seed']} {d['prefix_chars']} "
               f"{d.get('prefix_count', 1)} {offset} {pf} > {builder.shq(out_path)} && wc -l {builder.shq(out_path)}")
        return r(cmd, timeout=600)

    def _follow(self, st, rundir, is_local, pid, logname="run.log", statusname="run.status"):
        """Stream the step's log until its status file appears; return status text."""
        status_path = os.path.join(rundir, statusname) if is_local else f"{rundir}/{statusname}"
        log_path = os.path.join(rundir, logname) if is_local else f"{rundir}/{logname}"
        deadline = time.time() + 6 * 3600
        if is_local:
            return self._follow_local(st, log_path, status_path, deadline)
        done = threading.Event()
        holder = {}

        def watch():
            while not done.is_set() and time.time() < deadline:
                try:
                    rc, out = st.session.run(f"cat {builder.shq(status_path)} 2>/dev/null", timeout=15)
                    if "EXITCODE" in out:
                        holder["status"] = out
                        done.set()
                        return
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(2)
            done.set()

        wt = threading.Thread(target=watch, daemon=True)
        wt.start()
        try:
            st.stream_session.stream(f"tail -n +1 -F {builder.shq(log_path)}", st.log, stop_event=done)
        finally:
            done.set()
        return holder.get("status", "")

    def _follow_local(self, st, log_path, status_path, deadline):
        pos = 0
        while time.time() < deadline:
            if os.path.exists(log_path):
                with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                    f.seek(pos)
                    for line in f:
                        st.log(line.rstrip("\n"))
                    pos = f.tell()
            if st.stop_event.is_set():
                break
            if os.path.exists(status_path):
                # drain a final time
                if os.path.exists(log_path):
                    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                        f.seek(pos)
                        for line in f:
                            st.log(line.rstrip("\n"))
                        pos = f.tell()
                break
            time.sleep(0.4)
        try:
            return open(status_path, "r", errors="replace").read()
        except Exception:  # noqa: BLE001
            return ""

    def _collect_perf_dir(self, r, outputs_dir, service, d):
        find = r(f"find {builder.shq(outputs_dir)} -name benchmark_summary.json 2>/dev/null | sort | tail -1", timeout=30)
        path = (find[1].strip().splitlines() or [""])[-1]
        if not path:
            return None, "未找到 benchmark_summary.json（可能未产生任何请求）"
        rc, summary_txt = r(f"cat {builder.shq(path)}", timeout=30)
        pct_path = path.replace("benchmark_summary.json", "benchmark_percentile.json")
        rc2, pct_txt = r(f"cat {builder.shq(pct_path)}", timeout=30)
        try:
            summary = json.loads(summary_txt)
        except Exception as e:  # noqa: BLE001
            return None, f"解析 summary 失败: {e}"
        try:
            pct = json.loads(pct_txt) if rc2 == 0 else []
        except Exception:  # noqa: BLE001
            pct = []
        cards = service.get("cards") or 1
        sla = {"enabled": d.get("sla_enabled", True),
               "ttft_ms": d.get("sla_ttft_ms", 0), "ttft_metric": d.get("sla_ttft_metric", "p90"),
               "tpot_ms": d.get("sla_tpot_ms", 0), "tpot_metric": d.get("sla_tpot_metric", "p90")}
        return builder.parse_perf(summary, pct, cards=cards, sla=sla,
                                  d_cards=service.get("d_cards") or 0,
                                  deploy_mode=service.get("deploy_mode") or "pd",
                                  peak_enabled=d.get("peak_enabled", True)), None

    def _collect_accuracy(self, st, rundir, is_local, r, work_dirs=None):
        work_dirs = work_dirs or ["work"]
        round_metrics = []
        for wd in work_dirs:
            rc, out = r(f"find {builder.shq(wd)} -path '*reports*' -name '*.json' 2>/dev/null | head -40", timeout=30)
            files = [p for p in out.strip().splitlines() if p.strip()]
            reports = []
            for p in files:
                rc2, txt = r(f"cat {builder.shq(p)}", timeout=30)
                if rc2 == 0:
                    try:
                        reports.append((p, json.loads(txt)))
                    except Exception:  # noqa: BLE001
                        pass
            m = builder.parse_accuracy(reports)
            if m["results"]:
                round_metrics.append(m)
        if not round_metrics:
            return None, "未找到精度报告文件"
        return builder.aggregate_rounds(round_metrics), None

    def _local_run(self, cwd, cmd, timeout=60):
        try:
            p = subprocess.run(["bash", "-lc", cmd], cwd=cwd, capture_output=True,
                               text=True, timeout=timeout)
            return p.returncode, (p.stdout or "") + (p.stderr or "")
        except Exception as e:  # noqa: BLE001
            return 1, f"{type(e).__name__}: {e}"


_KILL_SH = """#!/bin/bash
if [ -f run.pid ]; then
  P=$(cat run.pid)
  kill -TERM -- -$P 2>/dev/null || kill -TERM $P 2>/dev/null
  sleep 2
  kill -9 -- -$P 2>/dev/null || kill -9 $P 2>/dev/null
  echo "killed $P"
fi
"""


runner = Runner()
