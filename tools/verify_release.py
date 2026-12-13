"""Explicit opt-in integration check of the actual packaged CLI against loopback mocks.

Run: python tools/verify_release.py --run [--exe dist/FineOpsCLI.exe]
No external platform, credentials, workbook or Feishu state are used.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import locale
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openpyxl import Workbook, load_workbook

BI_JOB = 'fanruan260524180643'
FR_JOB = 'fanruan260524174632'
BI_IPS = ['10.136.13.183', '10.136.13.138', '10.136.13.10', '10.136.13.160']
FR_IPS = ['10.136.13.21', '10.136.13.184', '10.136.13.80']
LABELS = ['工程磁盘使用率', 'CodeCache 使用率', 'MetaSpace 使用率', '配置库连接数使用率',
          'Redis 连接数使用率', '应用打开文件数使用率', 'Redis 内存使用率', '调度压力百分比',
          '并发用户峰值占比', 'HTTP/HTTPS 线程数使用率', '2 分钟 GC 时长（单位：s）']


def synthetic_template(path):
    wb = Workbook()
    ws = wb.active
    ws.title = '负载情况'
    ws.merge_cells('A2:N2'); ws['A2'] = '服务器小结'
    ws.merge_cells('A12:I12'); ws['A12'] = '应用小结'
    for c, text in enumerate([
            'CPU 预警 平均 >70% & 峰值 >80%', 'CPU 扩容 平均 >80% & 峰值 >90%',
            '内存预警 平均 >80% & 峰值 >85%', '内存扩容 平均 >85% & 峰值 >90%',
            '磁盘预警 >80%', '磁盘扩容 >85%', 'Inode 预警 >70%', 'Inode 扩容 >80%'], 7):
        ws.cell(3, c, text)
    for r, ip in enumerate(BI_IPS + FR_IPS, 4):
        ws.cell(r, 1, ip)
    for r, label in enumerate(LABELS, 14):
        ws.cell(r, 1, label)
        note = '>7s预警\n>10s扩容' if r == 24 else '>70%预警\n>80%扩容'
        ws.cell(r, 5, note); ws.cell(r, 9, note)
        ws.cell(r, 2, 999); ws.cell(r, 6, 999)  # detects stale data on missing sources
        ws.cell(r, 2).number_format = '0.00%'
        ws.cell(r, 6).number_format = '0.00%'
    wb.create_sheet('保留公式')['A1'] = '=SUM(1,2)'
    wb.save(path)
    wb.close()


class MockPlatform:
    def __init__(self):
        self.counts = collections.Counter()
        self.auth_violations = []
        self.gc_queries = []
        self.sky_failures = 0
        self.lock = threading.Lock()

    def handler(self):
        state = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def respond(self, status, value, cookie=False):
                data = json.dumps(value, ensure_ascii=False).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                if cookie:
                    self.send_header('Set-Cookie', 'ops_auth_token=mock-cookie-only; Path=/; HttpOnly')
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self.route()

            def do_POST(self):
                self.route()

            def route(self):
                parsed = urlsplit(self.path)
                path, params = parsed.path, parse_qs(parsed.query)
                body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
                payload = json.loads(body) if body else {}
                with state.lock:
                    state.counts[path] += 1
                if path == '/ops/decision/login':
                    if payload != {'username': 'packaged-mock-user', 'password': 'packaged-mock-password'}:
                        return self.respond(400, {'error': 'invalid synthetic credentials'})
                    return self.respond(200, {'data': {'accessToken': 'mock-session-access'}}, cookie=True)
                cookie_ok = 'ops_auth_token=mock-cookie-only' in self.headers.get('Cookie', '')
                auth = self.headers.get('Authorization')
                decision = path.startswith('/ops/decision/ops/')
                auth_ok = auth == 'Bearer mock-session-access' if decision else auth is None
                if not cookie_ok or not auth_ok:
                    with state.lock:
                        state.auth_violations.append({'path': path, 'cookie_present': cookie_ok,
                                                      'bearer_present': bool(auth)})
                    return self.respond(401, {'error': 'synthetic auth contract violation'})
                if path.endswith('/config/clusters'):
                    return self.respond(200, {'data': [
                        {'containerNamePrefix': BI_JOB, 'projectId': 'mock-bi'},
                        {'containerNamePrefix': FR_JOB, 'projectId': 'mock-fr'}]})
                if path.endswith('/load/schedule/pressure'):
                    cookie = self.headers.get('Cookie', '')
                    project = 'mock-bi' if 'opsClusterID=mock-bi' in cookie else 'mock-fr' if 'opsClusterID=mock-fr' in cookie else None
                    if project is None:
                        with state.lock:
                            state.auth_violations.append({'path': path, 'project_cookie_present': False})
                        return self.respond(400, {'error': 'missing project cookie'})
                    peak = 72 if project == 'mock-bi' else 0
                    now = int(time.time() * 1000)
                    return self.respond(200, {'data': {'values': [
                        {'value': [now - 1000, peak - 1 if peak else 0]}, {'value': [now, peak]}]}})
                if path == '/ops/prometheus/api/v1/query':
                    query = params.get('query', [''])[0]
                    end = params.get('time', [str(time.time())])[0]
                    is_bi = BI_JOB in query or 'FineBI' in query
                    if 'max by(instance)' in query:
                        peak = 'max_over_time' in query
                        value = 86 if peak else 72
                        ips = BI_IPS if is_bi else FR_IPS
                        results = [{'metric': {'instance': ip}, 'value': [end, str(value)]} for ip in ips]
                    elif 'jvm_code_cache_current' in query:
                        results = []  # real missing metric, never zero
                    else:
                        if 'quantile_over_time' in query:
                            with state.lock:
                                state.gc_queries.append(query)
                            value = '8.2'
                        elif 'jvm_metaspace_current' in query:
                            value = '0'  # real zero, must remain valid
                        else:
                            value = '0.75'
                        results = [{'metric': {}, 'value': [end, value]}]
                    return self.respond(200, {'status': 'success', 'data': {'resultType': 'vector', 'result': results}})
                if path.startswith('/skywalking_oap/query/metrics/'):
                    group = payload.get('groupId')
                    history = '/history/' in path
                    if group == FR_JOB and not history:
                        with state.lock:
                            state.sky_failures += 1
                        return self.respond(503, {'error': 'simulated SkyWalking transient outage'})
                    if history:
                        year, month = (int(v) for v in payload['date'].split('-'))
                        now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
                        # Request range is the last seven days; a point on today is always within it.
                        if (year, month) != (now.year, now.month):
                            return self.respond(200, {'data': []})
                        point = now.replace(hour=3, minute=0)
                        value = 24 if group == BI_JOB else 18
                    else:
                        point = dt.datetime.fromtimestamp(payload['startTime'] / 1000,
                                                          dt.timezone(dt.timedelta(hours=8)))
                        value = 0
                    return self.respond(200, {'data': [{'date': point.strftime('%H:%M %m-%d'), 'value': value}]})
                return self.respond(404, {'error': 'unexpected synthetic endpoint'})
        return Handler


def require(condition, explanation):
    if not condition:
        raise AssertionError(explanation)


def decode_console(raw):
    # Frozen Windows Python chooses the active ANSI code page for redirected stdout
    # independently of the parent PYTHONIOENCODING setting.
    for encoding in ('utf-8', locale.getpreferredencoding(False), 'gb18030'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='replace')


def verify(exe, output):
    evidence = {'executable': str(exe.resolve()), 'sha256': hashlib.sha256(exe.read_bytes()).hexdigest(),
                'time_beijing': dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(),
                'scope': 'actual packaged console executable; loopback-only mock services; synthetic xlsx; isolated user data',
                'runs': [], 'checks': {}, 'success': False}
    state = MockPlatform()
    server = ThreadingHTTPServer(('127.0.0.1', 0), state.handler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix='fineops-packaged-') as directory:
            root = Path(directory)
            src, out = root / 'synthetic-template.xlsx', root / 'synthetic-report.xlsx'
            synthetic_template(src)
            original = src.read_bytes()
            user_data = root / 'user-data'
            user_data.mkdir()
            (user_data / 'config.json').write_text(json.dumps({'request_attempts': 2, 'request_timeout': 2}), encoding='utf-8')
            env = os.environ.copy()
            # Remove service-related inherited values before injecting entirely fictional local credentials.
            for key in list(env):
                if key.startswith(('FINOPS_', 'FINEOPS_')) or key.lower() in ('http_proxy', 'https_proxy', 'all_proxy'):
                    env.pop(key)
            env.update(FINEOPS_DATA_DIR=str(user_data), FINOPS_HOST=f'http://127.0.0.1:{server.server_port}',
                       FINOPS_USERNAME='packaged-mock-user', FINOPS_PASSWORD='packaged-mock-password',
                       NO_PROXY='127.0.0.1,localhost', PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
            today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
            common = [str(exe.resolve()), '--src', str(src), '--out', str(out), '--start', str(today - dt.timedelta(days=6)),
                      '--end', str(today), '--thresholds', 'file', '--no-gui']
            for mode, flag in [('dry-run', '--dry-run'), ('confirmed-generation', '--yes')]:
                started = time.monotonic()
                result = subprocess.run(common + [flag], env=env, cwd=root, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=75)
                stdout = decode_console(result.stdout)
                stderr = decode_console(result.stderr)
                evidence['runs'].append({'mode': mode, 'exit_code': result.returncode,
                                         'seconds': round(time.monotonic() - started, 3),
                                         'stdout_tail': stdout[-14000:], 'stderr': stderr})
                require(result.returncode == 0, f'{mode} packaged executable returned {result.returncode}: {stderr[-1500:]}')
                if mode == 'dry-run':
                    require(not out.exists(), 'dry-run wrote an output workbook')
                    require(not (user_data / 'thresholds.json').exists(), 'dry-run wrote thresholds')
                    require('[DRY-RUN]' in stdout, 'dry-run completion marker missing')
                    evidence['checks']['dry_run_writes_no_workbook_or_thresholds'] = True
                else:
                    require(out.is_file(), 'confirmed generation did not produce workbook')
                    require((user_data / 'thresholds.json').is_file(), 'successful generation did not save thresholds')
                    require('partial' in stdout and '数据缺失' in stdout, 'preview did not expose partial and missing data')
                    evidence['checks']['preview_exposes_missing_and_partial'] = True
                require(src.read_bytes() == original, 'source synthetic template was modified')
                require('packaged-mock-password' not in stdout + stderr, 'password leaked into console')
                require('mock-session-access' not in stdout + stderr, 'access token leaked into console')
            wb = load_workbook(out)
            ws = wb['负载情况']
            expected = {'B4': 86, 'G4': '是', 'H4': '否', 'B14': .75, 'C14': '是',
                        'B15': None, 'C15': '数据缺失', 'B16': 0, 'C16': '否',
                        'B21': .72, 'F21': 0, 'B22': .08, 'F22': .09, 'B24': '8.20s'}
            for address, value in expected.items():
                require(ws[address].value == value, f'{address}: expected {value!r}, got {ws[address].value!r}')
            require(ws['B21'].number_format == '0%', 'pressure number format changed')
            require('部分数据' in ws['A12'].value, 'partial coverage is missing from report summary')
            require(wb['保留公式']['A1'].value == '=SUM(1,2)', 'non-target formula changed')
            require('A2:N2' in str(ws.merged_cells), 'merged structure lost')
            wb.close()
            require(not state.auth_violations, f'auth contract violations: {state.auth_violations}')
            require(state.sky_failures == 4, f'503 requests not bounded to 2 per run: {state.sky_failures}')
            require(len(state.gc_queries) == 4 and all('quantile_over_time(0.99' in q and '[2m]' in q and ':2m]' in q
                                                      for q in state.gc_queries), 'GC P99/2m query semantics changed')
            require(state.counts['/ops/decision/ops/load/schedule/pressure'] == 4, 'both decision-ops projects not collected')
            logs = (user_data / 'run.log').read_text(encoding='utf-8')
            require('packaged-mock-password' not in logs and 'mock-session-access' not in logs, 'secret leaked into log file')
            evidence['checks'].update(source_unchanged=True, expected_cells=expected,
                                      cookie_bearer_and_project_cookie_contract=True, server_auth_violations=0,
                                      bounded_skywalking_503_attempts=state.sky_failures,
                                      gc_p99_two_minute_query=True, missing_not_zero_and_zero_preserved=True,
                                      formula_and_merged_structure_preserved=True, console_and_file_logs_redacted=True)
            evidence['request_counts'] = dict(state.counts)
            evidence['success'] = True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true', help='explicitly allow execution of the locally built CLI')
    parser.add_argument('--exe', type=Path, default=ROOT / 'dist' / 'FineOpsCLI.exe')
    parser.add_argument('--output', type=Path, default=ROOT / 'test-results' / 'packaged-integration.json')
    args = parser.parse_args()
    if not args.run:
        parser.error('This integration check requires explicit --run; it is not part of unittest discovery.')
    if not args.exe.is_file():
        parser.error(f'Build the executable first: {args.exe}')
    result = verify(args.exe, args.output)
    print(f'Packaged integration passed: {len(result["runs"])} actual exe runs; evidence: {args.output}')


if __name__ == '__main__':
    main()
