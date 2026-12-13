"""Opt-in frozen periodic-entry integration, loopback only; never registers a task."""
import argparse
import datetime as dt
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
TZ=dt.timezone(dt.timedelta(hours=8))


def verify(exe,output):
    phase=[0]
    now=dt.datetime.now(TZ).replace(second=0,microsecond=0)
    midnight=now.replace(hour=0,minute=0)
    points=[(midnight-dt.timedelta(minutes=5),75),(midnight,0),(midnight+dt.timedelta(minutes=5),40)]
    points=[p for p in points if p[0]<=now]
    groups=['fanruan260524180643','fanruan260524174632']
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def reply(self,status,value,cookie=False):
            data=json.dumps(value).encode();self.send_response(status)
            self.send_header('Content-Type','application/json')
            if cookie:self.send_header('Set-Cookie','ops_auth_token=synthetic-cookie; Path=/')
            self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        def do_GET(self):self.route()
        def do_POST(self):self.route()
        def route(self):
            path=urlsplit(self.path).path
            body=self.rfile.read(int(self.headers.get('Content-Length',0)))
            payload=json.loads(body) if body else {}
            if path.endswith('/login'):
                return self.reply(200,{'data':{'accessToken':'synthetic-access'}},True)
            if 'ops_auth_token=synthetic-cookie' not in self.headers.get('Cookie',''):
                return self.reply(401,{'error':'missing cookie'})
            if path.startswith('/ops/decision/ops/') and self.headers.get('Authorization')!='Bearer synthetic-access':
                return self.reply(401,{'error':'missing bearer'})
            if path.endswith('/config/clusters'):
                return self.reply(200,{'data':[{'containerNamePrefix':g,'projectId':g} for g in groups]})
            if path.endswith('/load/schedule/pressure'):
                return self.reply(200,{'data':{'values':[{'value':[int(t.timestamp()*1000),v]} for t,v in reversed(points)]}})
            if path.startswith('/skywalking_oap/query/metrics/service'):
                if phase[0]==0 and payload.get('groupId')==groups[1]:
                    return self.reply(503,{'error':'synthetic partial failure'})
                return self.reply(200,{'data':[{'date':t.strftime('%H:%M %m-%d'),'value':v} for t,v in points]})
            self.reply(404,{'error':'unexpected endpoint'})
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    evidence={'success':False,'exe_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
              'scope':'actual packaged --scheduled; loopback-only mock; isolated data; no task registration',
              'time_beijing':now.isoformat(),'runs':[]}
    try:
        with tempfile.TemporaryDirectory(prefix='fineops-periodic-') as tmp:
            root=Path(tmp);data=root/'explicit-user-data';data.mkdir()
            config={'autostart_enabled':True,'request_attempts':1,'request_timeout':2,
                    'peak_schedule':{'all_day':True,'lookback_hours':48}}
            (data/'config.json').write_text(json.dumps(config),encoding='utf-8')
            env=os.environ.copy()
            for key in list(env):
                if key.startswith(('FINOPS_','FINEOPS_')) or key.lower() in ('http_proxy','https_proxy','all_proxy'):env.pop(key)
            env.update(FINEOPS_DATA_DIR=str(root/'decoy'),FINOPS_HOST=f'http://127.0.0.1:{server.server_port}',
                       FINOPS_USERNAME='synthetic-user',FINOPS_PASSWORD='synthetic-password',NO_PROXY='127.0.0.1,localhost')
            previous=None
            for index,expected in enumerate((1,0,0)):
                phase[0]=index
                result=subprocess.run([str(exe),'--scheduled','--data-dir',str(data)],cwd=root,env=env,
                                      capture_output=True,timeout=60,stdin=subprocess.DEVNULL)
                assert result.returncode==expected,(index,result.returncode,result.stderr)
                proof=json.loads((data/'peak-task-result.json').read_text(encoding='utf-8'))
                pressure=json.loads((data/'pressure_store.json').read_text(encoding='utf-8'))
                users=json.loads((data/'user_count_store.json').read_text(encoding='utf-8'))
                day=midnight.date().isoformat()
                assert pressure[day]['BI']['samples'][0][1]==0
                if index==0:assert users.get(day,{}).get('FR') is None
                else:
                    assert users[day]['FR']['samples']
                    snapshot=[{day:{env:entry['samples'] for env,entry in record.items()} for day,record in store.items()}
                              for store in (pressure,users)]
                    if previous is not None:assert snapshot==previous
                    previous=snapshot
                evidence['runs'].append({'phase':index,'exit_code':result.returncode,'result':proof['status']})
            assert not (root/'decoy'/'config.json').exists()
            assert not list(root.rglob('*.xlsx'))
            assert not list(root.rglob('feishu*'))
            log=(data/'run.log').read_text(encoding='utf-8')
            assert 'synthetic-password' not in log and 'synthetic-access' not in log
            evidence.update(success=True,checks={'explicit_data_directory':True,'partial_failure_nonzero':True,
                'success_sources_persisted':True,'retry_recovers_missing_source':True,'overlaps_deduplicated':True,
                'beijing_midnight_split':len(pressure)==2,'zero_preserved':True,'no_excel_or_feishu':True,'secrets_redacted':True})
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)
        output.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    return evidence


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--exe',type=Path,default=ROOT/'dist/FineOpsCLI.exe')
    parser.add_argument('--output',type=Path,default=ROOT/'test-results/packaged-peak-schedule.json')
    args=parser.parse_args()
    if not args.run:parser.error('Requires explicit --run')
    result=verify(args.exe.resolve(),args.output)
    print(json.dumps(result,ensure_ascii=False,indent=2))
