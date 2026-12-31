"""Run orchestration: build per-case scripts, launch on the target machine,
stream logs back, parse results."""
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time

from . import builder, db, sshutil

# Per-step watchdog budget and the remote log-stream idle limit. A single step
# (one concurrency level / one accuracy round) that exceeds STEP_TIMEOUT_S is
# killed and reported, instead of being left behind as an orphan on the machine.
STEP_TIMEOUT_S = int(os.environ.get("LLMTEST_STEP_TIMEOUT_S") or 24 * 3600)
IDLE_TIMEOUT_S = int(os.environ.get("LLMTEST_IDLE_TIMEOUT_S") or 3 * 3600)


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


class RunState:
    def __init__(self, run_id, log_file):
        self.run_id = run_id
        self.lines = []
        self.base = 0  # lines dropped by the 200k trim; keeps absolute cursors valid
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
                self.base += 50000
        if self.log_fh:
            try:
                self.log_fh.write(s.rstrip("\n") + "\n")
                self.log_fh.flush()
            except Exception:  # noqa: BLE001
                pass

    def snapshot(self, from_idx=0):
        # absolute indices survive the 200k-line trim: self.base counts dropped lines
        with self.lock:
            i = max(0, int(from_idx or 0) - self.base)
            return list(self.lines[i:]), self.base + len(self.lines)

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
        self._svc_sem = {}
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

    def service_sem(self, sid):
        """One run at a time per *service* as well: two machines hitting the same
        endpoint concurrently would double the offered load and corrupt both runs."""
        with self._sem_lock:
            if sid not in self._svc_sem:
                self._svc_sem[sid] = threading.Semaphore(1)
            return self._svc_sem[sid]

    @staticmethod
    def _acquire_cancelable(sem, st, poll=1.0):
        """Blocking acquire that cancel() can interrupt. False => cancelled while queued."""
        while not sem.acquire(timeout=poll):
            if st.cancelled:
                return False
        return True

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
            if st.session is not None and getattr(st, "rundir", None):
                # kill.sh lives in the run directory: the session has no cwd, so cd first.
                st.session.run(f"cd {builder.shq(st.rundir)} && bash kill.sh", timeout=30)
                # The killed step never writes its status file; write one so the
                # follower's watchdog unblocks immediately instead of idling out.
                if getattr(st, "status_name", None):
                    st.session.run(
                        f"cd {builder.shq(st.rundir)} && echo 'EXITCODE=143' > {builder.shq(st.status_name)}",
                        timeout=15)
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
        svc_sem = self.service_sem(service["id"]) if service and service.get("id") is not None else None
        st.log(f"[llmtest] 测试工程《{project['name']}》已提交，目标机器 {machine['name']}，共 {len(cases)} 条用例")
        if not sem.acquire(blocking=False):
            st.log("[llmtest] 该机器上已有任务在运行，本次运行排队等待…")
            if not self._acquire_cancelable(sem, st):
                self._finish(st, "cancelled", 0)
                return
        if svc_sem is not None and not svc_sem.acquire(blocking=False):
            st.log("[llmtest] 该被测服务上已有任务在运行（可能在另一台机器），本次运行排队等待…")
            if not self._acquire_cancelable(svc_sem, st):
                sem.release()
                self._finish(st, "cancelled", 0)
                return
        passed = 0
        try:
            if st.cancelled:
                self._finish(st, "cancelled", 0)
                return
            db.update_run(st.run_id, status="running", started_at=now())
            st.status = "running"
            base = self._prepare_machine(st, machine)
            if base is None:
                self._finish(st, "failed", 0, error="连接/准备测试机失败，详见运行日志")
                return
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
        except Exception as e:  # noqa: BLE001 - never leave a run stuck in "running"
            st.log(f"[llmtest] 执行线程异常: {type(e).__name__}: {e}")
            self._finish(st, "failed", passed, error=f"执行线程异常: {type(e).__name__}: {e}")
        finally:
            if svc_sem is not None:
                svc_sem.release()
            sem.release()

    def _finish(self, st, status, passed, error=None):
        st.status = status
        st.finished = True
        try:
            db.update_run(st.run_id, status=status, finished_at=now(), passed_cases=passed, error=error)
        except Exception:  # noqa: BLE001
            pass
        # cases that never ran (queued cancel, machine-prep failure, thread crash)
        # must not stay "pending" forever
        try:
            for r in db.q("SELECT id FROM run_cases WHERE run_id=? AND status IN ('pending','running')", (st.run_id,)):
                db.update_run_case(r["id"], status="skipped")
        except Exception:  # noqa: BLE001
            pass
        st.log(f"[llmtest] 运行结束 status={status} 通过 {passed} 项 {now()}")
        try:
            st.close()
        except Exception:  # noqa: BLE001
            pass
        # keep the in-memory tail for SSE clients for a while, then drop it
        # (the log file remains the source of truth for /api/runs/{id}/log)
        try:
            _t = threading.Timer(600, self._forget, args=(st.run_id,))
            _t.daemon = True
            _t.start()
        except Exception:  # noqa: BLE001
            pass

    def _forget(self, run_id):
        with self.lock:
            st = self.states.get(run_id)
            if st is not None and st.finished:
                st.lines = []
                del self.states[run_id]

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
    @staticmethod
    def _kill_orphans(st, sess, base):
        """Kill test processes left on the machine by a previous controller process:
        every step is launched with `setsid nohup`, so it outlives the process that
        started it and would otherwise share the machine with the next run. The
        pattern is derived from the machine's actual workdir; the `[0-9]` bracket
        keeps it from matching the shell that runs this very command."""
        pat = re.escape(str(base).rstrip("/")) + "/runs/[0-9]"
        try:
            sess.run(
                f"for p in $(pgrep -f {builder.shq(pat)}); do kill -TERM $p 2>/dev/null; done; sleep 2; "
                f"for p in $(pgrep -f {builder.shq(pat)}); do kill -KILL $p 2>/dev/null; done; true",
                timeout=60)
            _rc, left = sess.run(f"pgrep -af {builder.shq(pat)} | head -5", timeout=20)
            if left.strip():
                st.log(f"[llmtest] 注意：机器上仍有残留测试进程: {left.strip()[:300]}")
        except Exception as e:  # noqa: BLE001
            st.log(f"[llmtest] 清理残留进程时出错（忽略）: {e}")

    def clean_machine(self, machine):
        """Connect to a registered machine and kill leftover test processes
        (e.g. after a controller restart). Returns (ok, message)."""
        class _Sink:
            def __init__(self):
                self.lines = []
            def log(self, t):
                self.lines.append(str(t))
        sink = _Sink()
        try:
            target = sshutil.SSHTarget(machine["host"], machine["port"], machine["username"],
                                       machine.get("password") or "")
            sess = target.open_session()
            try:
                wd = (machine.get("workdir") or "~/llmtest").strip()
                expr = wd if "$" in wd else (('"$HOME"' + wd[1:]) if wd.startswith("~") else builder.shq(wd))
                rc, out = sess.run(f"mkdir -p {expr} && cd {expr} && pwd", timeout=40)
                if rc != 0:
                    return False, f"workdir 不可用 rc={rc}: {out.strip()[:200]}"
                base = out.strip().splitlines()[-1]
                self._kill_orphans(sink, sess, base)
                return True, ("; ".join(sink.lines[-3:]) or "无残留进程")
            finally:
                sess.close()
        except Exception as e:  # noqa: BLE001
            return False, f"{type(e).__name__}: {e}"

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
            self._kill_orphans(st, sess, base)
            rc2, env = sess.run("hostname; nproc; free -g | awk 'NR==2{print $2}'; uname -m", timeout=30)
            st.log(f"[llmtest] 已连接测试机 {machine['name']} ({base})\n[llmtest] {env.strip()}")
            return base
        except Exception as e:  # noqa: BLE001
            st.log(f"[llmtest] 连接测试机失败: {type(e).__name__}: {e}")
            return None

    # ---------- single case ----------
    @staticmethod
    def _assign_offsets(steps, d):
        """Give every dataset-generating step a contiguous, non-overlapping row
        range. Offsets are cumulative (not 1000*index) so a high-concurrency tier
        whose number exceeds 1000 cannot reuse rows already sent by the previous
        tier — a reused whole line would inflate KV hit rate and understate TTFT."""
        off = 1000
        for s in steps:
            if not s.get("dataset_path"):
                continue
            if s.get("kind") == "warmup" and d is not None and d.get("prefix_enabled"):
                continue  # the prefix warm-up reads the shared prefix file, not a row range
            s["offset"] = off
            off += max(int(s.get("number") or 0) + int(s.get("warmup") or 0) + 8, 16)

    def _run_case(self, st, base, machine, service, case, idx):
        rundir = f"{base}/runs/{st.run_id}/{idx}_{case['id']}"
        st.rundir = rundir
        st.status_name = None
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
                      "outputs_dir": f"{rundir}/work" if rounds == 1 else f"{rundir}/work_r{i + 1}",
                      "env": ({"JUDGE_CONCURRENCY": str(a["judge_concurrency"])}
                              if a.get("judge_concurrency") else {})}
                     for i in range(rounds)]
        elif ctype == "warmup":
            d = builder.norm_warmup(params)
            steps = builder.warmup_steps(d, model, url, rundir)
        else:
            d = builder.norm_perf(params)
            steps = builder.case_steps(d, model, url, rundir,
                                       seed_base=(st.run_id * 1000 if d.get("dataset") == "random" else 0))

        self._assign_offsets(steps, d)
        if d is not None:
            for w in (d.get("param_warnings") or []):
                st.log(f"[llmtest] ⚠ 参数已修正: {w}")
            if d.get("dataset") == "random" and not d.get("tokenizer_path"):
                msg = "dataset=random 缺少 tokenizer_path"
                st.log(f"[llmtest] {msg}（用例参数缺失）")
                return False, None, msg, rundir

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
                    out_path, pf, n_gen = step["dataset_path"], "", max(step["number"] + step.get("warmup", 0) + 8, 16)
                    off = step.get("offset", 1000)
                rc, out = self._gen_dataset(r, py, d, n_gen, off, out_path, pf)
                if rc != 0:
                    first_err = f"生成数据集失败 rc={rc}: {out[:200]}"
                    st.log(f"[llmtest] {first_err}")
                    break
                if step["kind"] != "warmup" or not d.get("prefix_enabled"):
                    st.log(f"[llmtest] 数据集 {out_path.split('/')[-1]}: {out.strip()[-60:]}")
            script = builder.render_script(step["argv"], rundir, evalscope_bin,
                                           status_name=f"run_{step['name']}.status", env=step.get("env"))
            sh = f"run_{step['name']}.sh"
            put(script, sh)
            r(f"chmod +x {sh}", timeout=20)
            logname, statusname = f"run_{step['name']}.log", f"run_{step['name']}.status"
            st.log_name, st.status_name = logname, statusname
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
            foll = self._follow(st, rundir, is_local, pid, logname, statusname)
            status_txt = foll.get("status") or ""
            if foll.get("timeout"):
                self._kill_step(st, rundir, is_local)
                first_err = f"步骤未正常结束（{foll['timeout']}），已强制终止"
                st.log(f"[llmtest] {first_err}")
                break
            mrc = re.search(r"EXITCODE=(-?\d+)", status_txt or "")
            rc = int(mrc.group(1)) if mrc else 0
            # the step is over: drop run.pid so a later cancel/timeout can never
            # signal a pid the OS has already recycled
            try:
                r("rm -f run.pid", timeout=15)
            except Exception:  # noqa: BLE001
                pass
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
            if metrics is not None and metrics.get("failed"):
                # evalscope 1.15 perf swallows non-200 responses without status
                # codes in its own log; surface the HTTP status distribution we can.
                try:
                    _rch, http_out = r(
                        "grep -aoE 'HTTP/[0-9.]+ [0-9]{3}' " + builder.shq(logname) +
                        " 2>/dev/null | awk '{print $2}' | sort | uniq -c | sort -rn | head -8", timeout=30)
                    if http_out.strip():
                        metrics["http_status"] = http_out.strip()[:300]
                        st.log(f"[llmtest] 状态码分布: {metrics['http_status']}")
                except Exception:  # noqa: BLE001
                    pass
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

        # surface every early-stop reason in stopped_reason, not only SLA/cancel
        if stopped is None and first_err:
            stopped = first_err[:120]

        if ctype == "accuracy":
            metrics, err = self._collect_accuracy(st, rundir, is_local, r, acc_dirs)
            ok = metrics is not None and not first_err
            if metrics is not None and first_err:
                # some rounds never finished: keep the partial data but flag it,
                # so a failed case is not reported as a complete score
                metrics["partial"] = True
                metrics.setdefault("warnings", []).append(f"部分轮次未完成: {first_err}")
            return ok, metrics, (None if ok else (err or first_err or "无结果")), rundir

        if ctype == "warmup":
            ok = warmup_metrics is not None and warmup_metrics.get("success_rate", 0) >= 99.99
            if warmup_metrics is not None:
                warmup_metrics = dict(warmup_metrics, kind="warmup")
            return ok, warmup_metrics, (None if ok else (first_err or "预热失败")), rundir

        result = builder.promote(d, levels, warmup_metrics, stopped)
        valid = [lv for lv in levels if lv.get("metrics")]
        ok = bool(valid) and first_err is None and any(m["metrics"].get("success_rate", 0) >= 99.99 for m in valid)
        if stopped == "cancelled":
            ok = False  # a cancelled case must never count as passed, even with qualified tiers
        return ok, result, (None if ok else (first_err or "所有档位均无有效结果")), rundir

    def _gen_dataset(self, r, py, d, n, offset, out_path, prefix_file=""):
        pf = builder.shq(prefix_file) if prefix_file else "''"
        cmd = (f"{py} gen_prompts.py {n} {d['input_chars']} {d['seed']} {d['prefix_chars']} "
               f"{d.get('prefix_count', 1)} {offset} {pf} > {builder.shq(out_path)} && wc -l {builder.shq(out_path)}")
        return r(cmd, timeout=600)

    def _kill_step(self, st, rundir, is_local):
        """Best-effort kill of the step currently running in rundir (whole tree)."""
        try:
            if is_local:
                p = st.proc
                if p is None:
                    return
                try:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                                       capture_output=True, timeout=30)
                    else:
                        os.killpg(os.getpgid(p.pid), signal.SIGTERM)
                except Exception:  # noqa: BLE001
                    try:
                        p.terminate()
                    except Exception:  # noqa: BLE001
                        pass
            elif st.session is not None:
                st.session.run(f"cd {builder.shq(rundir)} && bash kill.sh", timeout=30)
        except Exception:  # noqa: BLE001
            pass

    def _follow(self, st, rundir, is_local, pid, logname="run.log", statusname="run.status"):
        """Stream the step's log until its status file appears.

        Returns {"status": <status-file text>} normally, or
        {"timeout": <reason>} when it could not get a real status — reason is
        one of step_budget / idle/stream_interrupted / no_status. The caller then
        kills the step; a missing status file is NEVER treated as rc=0.
        Cancel is honoured promptly: the watchdog exits as soon as st.cancelled
        is seen, so the stream closes without waiting for a status file.
        """
        status_path = os.path.join(rundir, statusname) if is_local else f"{rundir}/{statusname}"
        log_path = os.path.join(rundir, logname) if is_local else f"{rundir}/{logname}"
        deadline = time.time() + STEP_TIMEOUT_S
        holder = {}
        if is_local:
            txt, timed_out = self._follow_local(st, log_path, status_path, deadline)
            if timed_out:
                holder["timeout"] = "step_budget"
            else:
                holder["status"] = txt
            return holder
        done = threading.Event()

        def watch():
            while not done.is_set() and time.time() < deadline:
                if st.cancelled:
                    done.set()
                    return
                try:
                    rc, out = st.session.run(f"cat {builder.shq(status_path)} 2>/dev/null", timeout=15)
                    if "EXITCODE" in out:
                        holder["status"] = out
                        done.set()
                        return
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(2)
            if not done.is_set():
                holder["timeout"] = "step_budget"
            done.set()

        wt = threading.Thread(target=watch, daemon=True)
        wt.start()
        try:
            st.stream_session.stream(f"tail -n +1 -F {builder.shq(log_path)}", st.log, stop_event=done,
                                     idle_timeout=IDLE_TIMEOUT_S)
        except Exception as e:  # noqa: BLE001 - idle limit / reset / EOF all mean "can't trust the step"
            holder["timeout"] = "stream_interrupted"
            st.log(f"[llmtest] 日志流中断（按失败处理）: {type(e).__name__}: {e}")
        finally:
            done.set()
        if "status" not in holder and "timeout" not in holder:
            # stream ended with no status file: outcome unknown -> failure, never rc=0
            holder["timeout"] = "no_status"
        return holder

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
        timed_out = not os.path.exists(status_path) and time.time() >= deadline
        try:
            return open(status_path, "r", errors="replace").read(), timed_out
        except Exception:  # noqa: BLE001
            return "", timed_out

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
            rc, out = r(f"find {builder.shq(wd)} -path '*reports*' -name '*.json' 2>/dev/null | sort | head -400", timeout=30)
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
        agg = builder.aggregate_rounds(round_metrics)
        # Completeness check: with --ignore-errors evalscope exits 0 and still
        # writes a report when items failed, and that report's score only covers
        # the successful subset. Compare the report's num with the actual number
        # of prediction lines so an incomplete run is flagged, not silently scored.
        try:
            # count each report FILE once (a report can carry several metrics that
            # all repeat the same num — summing them would double the题数)
            per_file = {}
            for m in round_metrics:
                for res in (m.get("results") or []):
                    p = res.get("path")
                    n = int(res.get("num") or 0) if isinstance(res.get("num"), (int, float)) else 0
                    if p not in per_file or n > per_file[p]:
                        per_file[p] = n
            total_num = sum(per_file.values())
            pred = 0
            for wd in work_dirs:
                _rc, out = r(
                    f"find {builder.shq(wd)} -path '*predictions*' -name '*.jsonl' -print0 2>/dev/null "
                    f"| xargs -0 cat 2>/dev/null | wc -l", timeout=180)
                try:
                    pred += int((out.strip().splitlines() or ["0"])[-1])
                except (ValueError, IndexError):
                    pass
            if total_num and pred < total_num:
                warn = (f"predictions 行数 {pred} < 报告题数 {total_num}，"
                        "可能有题被 --ignore-errors 跳过（或 predictions 目录缺失），分数仅在成功子集上有效")
                st.log(f"[llmtest] ⚠ {warn}")
                agg["warnings"] = (agg.get("warnings") or []) + [warn]
        except Exception:  # noqa: BLE001
            pass
        return agg, None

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
  # only kill a pid that is still OUR step process: a recycled pid must never
  # take an unrelated process group down with it
  if [ -d "/proc/$P" ] && tr '\\0' ' ' < "/proc/$P/cmdline" 2>/dev/null | grep -aq 'llmtest/runs'; then
    kill -TERM -- -$P 2>/dev/null || kill -TERM $P 2>/dev/null
    sleep 2
    kill -9 -- -$P 2>/dev/null || kill -9 $P 2>/dev/null
    echo "killed $P"
  else
    echo "stale pid $P skipped"
  fi
fi
"""


runner = Runner()
