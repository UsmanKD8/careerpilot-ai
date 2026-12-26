#!/bin/bash
# Runs in the Vercel build: a failing test stops the deployment.
python3 --version
(command -v uv >/dev/null || pip install -q uv --break-system-packages) 
uv venv -q --python 3.14 /tmp/t && uv pip install -q --python /tmp/t/bin/python -r requirements.txt pytest reportlab matplotlib || exit 1
export PYTHONDONTWRITEBYTECODE=1
P="/tmp/t/bin/python -m pytest -q -p no:cacheprovider"
$P test_public.py > /tmp/a 2>&1 & a=$!
(cd backend && $P tests) > /tmp/b 2>&1 & b=$!
wait $a; ra=$?; wait $b; rb=$?
tail -n 40 /tmp/a /tmp/b
[ $ra = 0 ] && [ $rb = 0 ] || exit 1
cd frontend && npm ci --no-audit --no-fund && npx tsc --noEmit && npx vite build --outDir ../public --emptyOutDir
