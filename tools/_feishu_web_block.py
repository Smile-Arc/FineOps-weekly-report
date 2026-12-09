# -*- coding: utf-8 -*-
# 待插入 weekly_load_report.py 的「飞书网页会话模式」模块源码
# ============================== 飞书网页会话模式（M1） ==============================
# 原理：用专属 Edge 打开飞书表格页 → CDP 注入钩子抓启动帧（拿到 user_ticket / 表版本号）
#      → 在页面内存里发现字段/选项 id → 组 USER_CHANGES 帧经页面 WebSocket 发送
#      → 校验 ACCEPT_COMMIT / APPLY_FINISH。不依赖飞书开放平台授权，跨租户通用。
FEISHU_WEB_PORT = 9333
FEISHU_WEB_PROFILE = os.path.join(app_dir(), "feishu_profile")
FEISHU_WEB_LEDGER = os.path.join(app_dir(), "feishu_ledger.json")
FEISHU_EDGE_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)
# 昨日抓包得到的一张 USER_CHANGES 帧（protobuf 外壳模板；发送时替换第 8 字段=内层 JSON）
_TEMPLATE_FRAME_B64 = (
    "__TPL__"
)

_WS_HOOK_JS = r"""
(() => {
  try {
    if (self.__wsHooked) return;
    self.__wsLog = []; self.__wsRecv = []; self.__wsSock = null;
    const origSend = WebSocket.prototype.send;
    WebSocket.prototype.send = function(data) {
      try {
        self.__wsSock = this;
        let e = {t: Date.now()};
        if (typeof data === 'string') e.s = data.slice(0, 60000);
        else if (data instanceof ArrayBuffer)
          e.b = btoa(String.fromCharCode(...new Uint8Array(data).slice(0, 200000)));
        else if (data && data.buffer instanceof ArrayBuffer)
          e.b = btoa(String.fromCharCode(...new Uint8Array(data.buffer,
                         data.byteOffset || 0, Math.min(data.byteLength, 200000))));
        if (e.s || e.b) { self.__wsLog.push(e); if (self.__wsLog.length > 200) self.__wsLog.shift(); }
      } catch (x) {}
      return origSend.call(this, data);
    };
    const attach = (sock) => {
      if (!sock || sock.__recvHooked) return;
      sock.addEventListener('message', ev => {
        try {
          const d = ev.data;
          let e = {t: Date.now()};
          if (typeof d === 'string') e.s = d.slice(0, 60000);
          else if (d instanceof ArrayBuffer)
            e.b = btoa(String.fromCharCode(...new Uint8Array(d).slice(0, 200000)));
          else if (d && d.buffer instanceof ArrayBuffer)
            e.b = btoa(String.fromCharCode(...new Uint8Array(d.buffer,
                           d.byteOffset || 0, Math.min(d.byteLength, 200000))));
          self.__wsRecv.push(e);
          if (self.__wsRecv.length > 150) self.__wsRecv.shift();
        } catch (x) {}
      });
      sock.__recvHooked = true;
    };
    setInterval(() => attach(self.__wsSock), 800);
    self.__wsHooked = true;
  } catch (x) {}
})()
"""

# 在页面内存里按“字段名”发现字段 id 与单选选项 id
_SCHEMA_JS = r"""
(() => {
  const out = {fields: {}, options: {}};
  const seen = new WeakSet();
  const fldRe = /^fld[a-zA-Z0-9]{4,14}$/;
  const optRe = /^opt[a-zA-Z0-9]{4,16}$/;
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 9) return;
    if (seen.has(o)) return;
    seen.add(o);
    try {
      if (typeof o.name === 'string' && typeof o.id === 'string'
          && fldRe.test(o.id) && o.type !== undefined) {
        out.fields[o.name] = {id: o.id, type: o.type};
        const prop = o.property || {};
        const opts = prop.options || [];
        for (const op of opts) {
          if (op && typeof op.id === 'string' && typeof op.name === 'string'
              && optRe.test(op.id)) out.options[op.name] = op.id;
        }
      }
    } catch (e) {}
    let keys;
    try { keys = Object.keys(o); } catch (e) { return; }
    for (const k of keys) {
      let v; try { v = o[k]; } catch (e) { continue; }
      if (v && typeof v === 'object' && !(v instanceof Node)) walk(v, depth + 1);
    }
  };
  try {
    for (const k of Object.keys(window)) {
      let v; try { v = window[k]; } catch (e) { continue; }
      if (!v || typeof v !== 'object') continue;
      if (v instanceof Node || v instanceof Window || v instanceof Location) continue;
      walk(v, 0);
    }
  } catch (e) {}
  return JSON.stringify(out);
})()
"""


class _WSClient:
    """极简 WebSocket 客户端（RFC6455，客户端掩码）——只用标准库"""

    def __init__(self, host, port, path):
        self.sock = socket.create_connection((host, port), timeout=30)
        self.sock.settimeout(30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        head, _, rest = buf.partition(b"\r\n\r\n")
        if b"101" not in head.split(b"\r\n")[0]:
            raise RuntimeError("WebSocket 握手失败")
        self._buf = rest

    def _send(self, opcode, payload):
        mask = os.urandom(4)
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _recv_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("连接关闭")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def send_json(self, obj):
        self._send(0x1, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def recv_msg(self, timeout=60):
        self.sock.settimeout(timeout)
        frags = []
        while True:
            b1, b2 = self._recv_exact(2)
            fin, opcode = b1 & 0x80, b1 & 0x0F
            masked, ln = b2 & 0x80, b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._recv_exact(8))[0]
            mkey = self._recv_exact(4) if masked else None
            data = self._recv_exact(ln)
            if mkey:
                data = bytes(b ^ mkey[i % 4] for i, b in enumerate(data))
            if opcode == 0x9:
                self._send(0xA, data)
                continue
            if opcode == 0x8:
                raise ConnectionError("收到 close 帧")
            frags.append(data)
            if fin:
                return json.loads(b"".join(frags).decode("utf-8"))

    def close(self):
        try:
            self._send(0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


class _CDPSession:
    """CDP 会话（页面级）"""

    def __init__(self, ws_url):
        rest = ws_url.split("://", 1)[1]
        host, _, path = rest.partition("/")
        h, _, p = host.partition(":")
        self.ws = _WSClient(h, int(p or 80), "/" + path)
        self._id = 0

    def call(self, method, params=None, timeout=30):
        self._id += 1
        mid = self._id
        self.ws.send_json({"id": mid, "method": method, "params": params or {}})
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = self.ws.recv_msg(timeout=max(1, deadline - time.time()))
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method}: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(f"CDP {method} 超时")

    def js(self, expression, timeout=30):
        res = self.call("Runtime.evaluate",
                        {"expression": expression, "returnByValue": True}, timeout=timeout)
        return res.get("result", {}).get("value")

    def close(self):
        self.ws.close()


def _pb_read_varint(buf, i):
    v, sh = 0, 0
    while True:
        b = buf[i]
        i += 1
        v |= (b & 0x7F) << sh
        if not (b & 0x80):
            return v, i
        sh += 7


def _pb_write_varint(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def _pb_parse(buf):
    out, i = [], 0
    while i < len(buf):
        key, i = _pb_read_varint(buf, i)
        fno, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _pb_read_varint(buf, i)
            out.append((fno, wt, v))
        elif wt == 2:
            ln, i = _pb_read_varint(buf, i)
            out.append((fno, wt, buf[i:i + ln]))
            i += ln
        elif wt == 5:
            out.append((fno, wt, buf[i:i + 4]))
            i += 4
        elif wt == 1:
            out.append((fno, wt, buf[i:i + 8]))
            i += 8
        else:
            raise RuntimeError(f"未知 protobuf wire type {wt}")
    return out


def _pb_build(fields):
    out = b""
    for fno, wt, v in fields:
        out += _pb_write_varint((fno << 3) | wt)
        out += _pb_write_varint(v) if wt == 0 else _pb_write_varint(len(v)) + v
    return out


def _balanced_json(buf, start):
    """从 buf[start]=='{' 起取配平的 JSON 字节串"""
    depth, i, in_str, esc = 0, start, False, False
    while i < len(buf):
        c = buf[i:i + 1]
        if in_str:
            if esc:
                esc = False
            elif c == b"\\":
                esc = True
            elif c == b'"':
                in_str = False
        else:
            if c == b'"':
                in_str = True
            elif c == b"{":
                depth += 1
            elif c == b"}":
                depth -= 1
                if depth == 0:
                    return buf[start:i + 1]
        i += 1
    return None


def load_feishu_ledger():
    try:
        with open(FEISHU_WEB_LEDGER, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_feishu_ledger(store):
    try:
        with open(FEISHU_WEB_LEDGER, "w", encoding="utf-8") as fh:
            json.dump(store, fh, ensure_ascii=False, indent=2, sort_keys=True)
    except Exception as e:
        log(f"[警告] 飞书台账保存失败: {e}")


def _feishu_parse_base(url):
    m = re.search(r"/base/([A-Za-z0-9]+)", url or "")
    return m.group(1) if m else ""


class FeishuWeb:
    """飞书多维表格网页会话写入器（跨租户通用）"""

    def __init__(self, web_cfg: dict):
        self.cfg = web_cfg or {}
        self.port = int(self.cfg.get("port") or FEISHU_WEB_PORT)
        self.profile = self.cfg.get("profile") or FEISHU_WEB_PROFILE
        self.page = None
        self.ticket = None
        self.member_id = None
        self.revs = {}
        self.tables = {}          # env -> {app, table_id, table_name, view_id, url}

    # ---------- 浏览器 ----------
    def _edge_exe(self):
        for p in FEISHU_EDGE_CANDIDATES:
            if os.path.isfile(p):
                return p
        raise RuntimeError("未找到 Edge（msedge.exe）")

    def _cdp_alive(self):
        try:
            with _no_proxy_opener().open(f"http://127.0.0.1:{self.port}/json/version",
                                         timeout=3) as r:
                return json.loads(r.read().decode())
        except Exception:
            return None

    def ensure_browser(self, url):
        """确保调试端口的浏览器在运行（不在就拉起，窗口独立于本程序）"""
        if self._cdp_alive():
            return "reuse"
        os.makedirs(self.profile, exist_ok=True)
        edge = self._edge_exe()
        flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | NEW_PROCESS_GROUP
        subprocess.Popen([edge, f"--user-data-dir={self.profile}",
                          f"--remote-debugging-port={self.port}",
                          "--no-first-run", "--no-default-browser-check", url],
                         creationflags=flags, close_fds=True)
        return "launched"

    def connect(self, url, wait_login=None):
        """连上页面；返回页面 CDP 会话（顺带判断是否被踢到登录页）"""
        tgt = None
        for _ in range(60):
            time.sleep(1)
            try:
                with _no_proxy_opener().open(f"http://127.0.0.1:{self.port}/json",
                                             timeout=4) as r:
                    tabs = json.loads(r.read().decode())
            except Exception:
                continue
            for t in tabs:
                if t.get("type") == "page" and "feishu.cn" in t.get("url", ""):
                    tgt = t
                    break
            if tgt:
                break
        if not tgt:
            raise RuntimeError("浏览器调试端口未就绪（可能被安全软件拦截）")
        self.page = _CDPSession(tgt["webSocketDebuggerUrl"])
        self.page.call("Page.enable")
        # 提前注入钩子 → 重载后可拿到启动期心跳帧
        self.page.call("Page.addScriptToEvaluateOnNewDocument", {"source": _WS_HOOK_JS})
        if not self.page.js("window.__wsHooked"):
            self.page.call("Page.reload", {"ignoreCache": False})
        url_now = str(self.page.js("location.href") or "")
        if "accounts.feishu.cn" in url_now:
            raise RuntimeError("飞书登录态已失效：请用桌面「启动飞书登记浏览器」打开并扫码登录一次")
        return self.page

    # ---------- 参数 ----------
    def wait_params(self, timeout=120):
        """从心跳帧里取 user_ticket / member_id / 各表 localRev"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(2)
            try:
                blob = self.page.js(
                    "JSON.stringify((window.__wsLog||[]).map(f=>f.s||('B'+f.b)))")
                items = json.loads(blob) if isinstance(blob, str) else []
            except Exception:
                continue
            for it in items:
                try:
                    raw = it[1:].encode() if it.startswith("B") and False else (
                        it.encode() if not it.startswith("B") else base64.b64decode(it[1:]))
                except Exception:
                    continue
                pos = raw.find(b'{"channels"')
                if pos < 0:
                    continue
                js = _balanced_json(raw, pos)
                if not js:
                    continue
                try:
                    obj = json.loads(js.decode("utf-8"))
                except Exception:
                    continue
                d = obj.get("data") or {}
                if d.get("user_ticket"):
                    self.ticket = d["user_ticket"]
                if d.get("member_id"):
                    self.member_id = int(d["member_id"])
                for ch in obj.get("channels") or []:
                    if ch.get("type") == "BITABLE_TABLE" and ch.get("token"):
                        rv = (ch.get("revisions") or {}).get("engine_channel")
                        if rv:
                            self.revs[ch["token"]] = int(rv)
            if self.ticket and self.member_id and self.revs:
                break
        if not (self.ticket and self.member_id):
            raise RuntimeError("未能从页面取到飞书会话参数（ticket/member_id）——请确认页面已登录且表格已打开")
        return True

    def discover_schema(self):
        """在页面内存里发现当前表格的字段 id / 单选选项 id"""
        raw = self.page.js(_SCHEMA_JS, timeout=60)
        try:
            return json.loads(raw or "{}")
        except Exception:
            return {}

    # ---------- 写入 ----------
    def send_ops(self, table_id, ops, timeout=20):
        rev = self.revs.get(table_id)
        if rev is None:
            raise RuntimeError(f"没有 {table_id} 的版本号（localRev）")
        body = {"type": "BITABLE_TABLE",
                "data": {"member_id": self.member_id, "user_ticket": self.ticket,
                         "type": "USER_CHANGES", "token": table_id,
                         "lang": "zh", "suiteLang": "zh", "localRev": rev,
                         "operations": base64.b64encode(gzip.compress(
                             json.dumps([ops], ensure_ascii=False,
                                        separators=(",", ":")).encode("utf-8"))).decode(),
                         "signature": str(uuid.uuid4()), "content_type": "gzip/base64",
                         "route_key": self._app_of(table_id)},
                "version": 2, "req_id": random.randint(100, 99999),
                "context": {"os": "windows", "app_version": "1.0.20.1451",
                            "os_version": "10", "platform": "web",
                            "request_id": "".join(random.choice(
                                "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                                "0123456789") for _ in range(11))
                            + "-2c859b7ae1753bfe5d3893d099110ab4a8bf7443"}}
        tpl = base64.b64decode("".join(_TEMPLATE_FRAME_B64))
        frame = _pb_build([(f, wt, json.dumps(body, ensure_ascii=False,
                                             separators=(",", ":")).encode("utf-8")
                            if f == 8 else v) for f, wt, v in _pb_parse(tpl)])
        arr = ",".join(str(b) for b in frame)
        res = self.page.js(f"(window.__wsSock ? (window.__wsSock.send(new Uint8Array([{arr}]).buffer), "
                           f"'sent') : 'no-sock')")
        if res != "sent":
            raise RuntimeError("页面 WebSocket 不可用（钩子未装上）")
        # 等回执
        deadline = time.time() + timeout
        seen_commit = False
        while time.time() < deadline:
            time.sleep(1)
            try:
                blob = self.page.js(
                    "JSON.stringify((window.__wsRecv||[]).map(f=>f.s||('B'+f.b)))")
                items = json.loads(blob) if isinstance(blob, str) else []
            except Exception:
                continue
            for it in items[-12:]:
                try:
                    raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
                    txt = raw.decode("utf-8", errors="ignore")
                except Exception:
                    continue
                if table_id not in txt:
                    continue
                if "ACCEPT_COMMIT" in txt:
                    seen_commit = True
                if "APPLY_FINISH" in txt:
                    vs = re.findall(r'"version":(\d+)', txt)
                    if vs:
                        self.revs[table_id] = int(vs[-1])
                    return True
        if seen_commit:
            return True
        raise RuntimeError("未收到写入回执（服务端未确认）")

    def _app_of(self, table_id):
        for env, t in self.tables.items():
            if t["table_id"] == table_id:
                return t["app"]
        return self.cfg.get("app") or ""

    def add_records(self, env: str, day, rows, dry=False):
        """rows = [(巡检内容, 巡检结果)]；自动发现字段并逐行写入"""
        t = self.tables.get(env)
        if not t:
            raise RuntimeError(f"{env}: 未配置飞书表格")
        schema = self.discover_schema()
        fields = schema.get("fields") or {}
        options = schema.get("options") or {}

        def fld(name):
            f = fields.get(name)
            return (f or {}).get("id")

        date_fld = t.get("date_fld") or fld("巡检日期")
        content_fld = t.get("content_fld") or fld("巡检内容")
        result_fld = t.get("result_fld") or fld("巡检结果")
        if not (date_fld and content_fld and result_fld):
            raise RuntimeError(f"{env}: 未识别到字段（巡检日期/巡检内容/巡检结果），"
                               f"请在配置里手工指定字段 id")
        day_ms = int(dt.datetime.combine(day, dt.time()).timestamp() * 1000)
        results = []
        for content, result in rows:
            opt = options.get(content) or t.get("pressure_opt")
            if not opt:
                log(f"  [飞书/{env}] ⚠ 选项「{content}」未识别（页面内存里没有），跳过")
                continue
            rec_id = "rec" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789")
                                     for _ in range(11))
            rank = "i" + _b36(int(time.time() * 1000) % (36 ** 6)).rjust(8, "0")
            add = {"command": "AddRecordsV2", "type": 2, "actions": [{
                "action": "data.addRecordV2", "type": 2, "tableId": t["table_id"],
                "viewId": t.get("view_id") or "", "recordId": rec_id,
                "data": {"cellData": {date_fld: {"type": 5, "value": day_ms}},
                         "tableRank": rank,
                         "createdExtraInfo": {"name": t.get("user_name") or "自动登记",
                                              "enName": t.get("user_name") or "自动登记",
                                              "avatarUrl": ""}}}], "syncFlag": 0}
            setr = {"command": "SetRecord", "type": 2, "actions": [{
                "action": "data.setRecord", "type": 2, "tableId": t["table_id"],
                "viewId": t.get("view_id") or "", "recordId": rec_id, "viewType": 1,
                "data": {content_fld: {"value": opt, "type": 3},
                         result_fld: {"type": 1,
                                      "value": [{"type": "text", "text": str(result)}]}}}],
                "syncFlag": 0}
            if dry:
                log(f"  [飞书/{env}] [试运行] 将写入 {day} {content} = {result}"
                    f"（recordId={rec_id}，未发送）")
                results.append((content, result, False))
                continue
            self.send_ops(t["table_id"], add)
            self.send_ops(t["table_id"], setr)
            log(f"  [飞书/{env}] 已写入 {day} {content} = {result}")
            results.append((content, result, True))
            time.sleep(0.6)
        return results


def _b36(n):
    alpha = "0123456789abcdefghijklmnopqrstuvwxyz"
    if n <= 0:
        return "0"
    s = ""
    while n:
        s = alpha[n % 36] + s
        n //= 36
    return s


def _no_proxy_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def feishu_web_configured(cfg):
    """网页模式是否已配置可用（至少一个环境的链接）"""
    web = cfg.get("feishu_web") or {}
    tabs = web.get("tables") or {}
    return any((t or {}).get("base_url") for t in tabs.values())


def push_inspection_web(cfg, day, pressures, dry=False):
    """网页模式：把当天的巡检记录写进飞书（帆软BI 3 行 / 帆软Report 2 行）"""
    web = cfg.get("feishu_web") or {}
    tabs_cfg = web.get("tables") or {}
    fe = FeishuWeb(web)
    # 逐表准备：打开对应表格页 → 取参数 → 发现字段
    first_url = None
    for env in ("BI", "FR"):
        t = tabs_cfg.get(env) or {}
        if not t.get("base_url"):
            continue
        app = _feishu_parse_base(t["base_url"])
        t = dict(t, app=app)
        tid = t.get("table_id")
        if not tid:
            m = re.search(r"[?&]table=([A-Za-z0-9]+)", t["base_url"])
            tid = m.group(1) if m else ""
        t["table_id"] = tid
        fe.tables[env] = t
        if first_url is None:
            first_url = t["base_url"].split("&view=")[0] if t.get("view_id") else t["base_url"]
    if not fe.tables:
        raise RuntimeError("网页模式未配置任何飞书表格链接")

    mode = fe.ensure_browser(first_url)
    log(f"[飞书·网页模式] 浏览器 {mode}（端口 {fe.port}）")
    fe.connect(first_url)
    fe.wait_params()
    log(f"[飞书·网页模式] 会话就绪（{len(fe.revs)} 张表版本已知）")

    ledger = load_feishu_ledger()
    key = day.isoformat()
    done = ledger.get(key) or {}
    plan = {env: [(FEISHU_CONTENT_PRESSURE,
                   pressures.get(env) if pressures.get(env) is not None else None)]
                + FEISHU_DEFAULT_ITEMS[env] for env in fe.tables}
    total = 0
    for env, rows in plan.items():
        rows = [(c, v) for c, v in rows if v is not None]
        written = set(done.get(env) or [])
        rows = [(c, v) for c, v in rows if c not in written]
        if not rows:
            log(f"  [飞书/{env}] 今天已登记过，跳过")
            continue
        if env != "BI":                    # 需要先切到该表页再发现字段
            t = fe.tables[env]
            try:
                fe.page.js(f"location.href='{t['base_url']}'")
                time.sleep(6)
            except Exception:
                pass
        res = fe.add_records(env, day, rows, dry=dry)
        ok_items = [c for c, _v, ok in res if ok]
        if not dry and ok_items:
            done[env] = sorted(set(done.get(env) or []) | set(ok_items))
            ledger[key] = done
            save_feishu_ledger(ledger)
        total += len(ok_items)
    return total
