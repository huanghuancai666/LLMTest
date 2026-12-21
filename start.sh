#!/bin/bash
# LLMTest 控制台启动脚本（后台运行，日志写 server.log）
cd "$(dirname "$0")"
PY=${PYTHON:-python}
if curl -s -o /dev/null --max-time 2 http://127.0.0.1:8790/ ; then
  echo "已在运行: http://127.0.0.1:8790"
  exit 0
fi
nohup "$PY" run.py --port 8790 > server.log 2>&1 &
echo "started pid=$! -> http://127.0.0.1:8790 (log: server.log)"
