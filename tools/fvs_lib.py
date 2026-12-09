# -*- coding: utf-8 -*-
"""
FineOps 模板处理公共库
  · FineOpsSession     登录 / 三件套鉴权 / 自动重登
  · resolve_path       资源路径 → (directory, filename)
  · download_template  按资源路径下载并落盘（镜像目录结构）
  · parse_fvs          解析 .fvs：数据集SQL / 表依赖 / 跳转路径
  · extract_tables     SQL → 表（处理 CTE / 子查询 / schema 前缀）
"""
import io, os, re, json, html, time, base64, zipfile
import urllib.request, urllib.parse, urllib.error
import http.cookiejar as cjmod

HOST_DEFAULT = "http://10.0.0.10"
USER_DEFAULT = os.environ.get("FINEOPS_USER", "admin")
PWD_DEFAULT = os.environ.get("FINEOPS_PASSWORD", "CHANGE_ME_FINOPS_PASSWORD")
CLUSTERS = {"bi": "fanruan260524180643", "fr": "fanruan260524174632"}
CDATA = r"<!\[CDATA\[(.*?)\]\]>"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36 Edg/151.0.0.0")


# ==================================================== 会话
class FineOpsSession:
    def __init__(self, host=HOST_DEFAULT, user=USER_DEFAULT, pwd=PWD_DEFAULT,
                 cluster="bi", validity=-2, logfn=print):
        self.base = host.rstrip("/")
        self.hostname = urllib.parse.urlsplit(self.base).hostname or self.base
        self.user, self.pwd, self.validity = user, pwd, validity
        self.prefix = CLUSTERS[cluster]
        self.log = logfn
        self.jar = cjmod.CookieJar()
        self.op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self.token, self.exp = None, 0
        self.project_id = None

    def _h(self, extra=None):
        h = {"Authorization": "Bearer " + (self.token or ""),
             "X-Requested-With": "XMLHttpRequest",
             "Referer": self.base + "/ops/decision",
             "Accept": "application/json, text/plain, */*",
             "Accept-Language": "zh-CN,zh;q=0.9",
             "Transencryptlevel": "1", "User-Agent": UA}
        if extra:
            h.update(extra)
        return h

    def _open(self, method, path, body=None, extra=None, timeout=600):
        try:
            r = self.op.open(urllib.request.Request(
                self.base + path, data=body, headers=self._h(extra), method=method),
                timeout=timeout)
            return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
        except Exception as e:
            return -1, {}, ("%s: %s" % (type(e).__name__, e)).encode()

    @staticmethod
    def jb(b):
        try:
            return json.loads(b.decode("utf-8", "replace"))
        except Exception:
            return None

    def login(self):
        if self.token:
            return
        body = {"username": self.user, "password": self.pwd}
        if self.validity:
            body["validity"] = self.validity
        r = self.op.open(urllib.request.Request(
            self.base + "/ops/decision/login",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}), timeout=30)
        j = json.loads(r.read().decode("utf-8", "replace"))
        self.token = j["data"]["accessToken"]
        try:
            p = json.loads(base64.urlsafe_b64decode(
                self.token.split(".")[1] + "==").decode())
            self.exp = p.get("exp", 0)
        except Exception:
            pass
        st, hd, bd = self._open("GET", "/ops/decision/ops/config/clusters")
        pid = next((it["projectId"] for it in (self.jb(bd) or {}).get("data", [])
                    if it.get("containerNamePrefix") == self.prefix), None)
        if not pid:
            raise RuntimeError("未找到集群 %s" % self.prefix)
        self.project_id = pid
        self.jar.set_cookie(cjmod.Cookie(
            0, "opsClusterID", pid, None, False, self.hostname, True, False,
            "/", True, False, None, False, None, None, {}))

    def _is_auth_fail(self, st, body):
        if st == 401:
            return True
        if st not in (200, 400, -1):
            return False
        try:
            t = body[:900].decode("utf-8", "replace")
        except Exception:
            return False
        return ('"errorCode"' in t or "cannot get token" in t
                or "opsClusterId parameters and cookie do not exist" in t)

    def call(self, method, path, body=None, ctype=None, timeout=600):
        if self.exp and time.time() > self.exp - 300:
            self._relogin("临近过期")
        extra = {"Content-Type": ctype, "Origin": self.base} if ctype else None
        st, hd, bd = self._open(method, path, body, extra, timeout)
        if self._is_auth_fail(st, bd):
            if self._relogin("HTTP %s" % st):
                st, hd, bd = self._open(method, path, body, extra, timeout)
        return st, hd, bd

    def _relogin(self, why=""):
        self.log("  [会话] 失效(%s) → 重登" % why)
        self.token = None
        try:
            self.jar.clear()
        except Exception:
            pass
        for _ in range(3):
            try:
                self.login()
                return True
            except Exception:
                time.sleep(5)
        return False


# ==================================================== 路径 / 下载
def resolve_path(res_path):
    """'奕派科技/.../销售总览.fvs' → ('webroot/APP/reportlets/奕派科技/...', '销售总览.fvs')"""
    rp = res_path.replace("\\", "/").strip("/")
    parts = rp.split("/")
    return "webroot/APP/reportlets/" + "/".join(parts[:-1]), parts[-1]


def safe_local_path(save_root, res_path):
    """镜像资源路径到本地，保留目录层级避免同名冲突"""
    rp = res_path.replace("\\", "/").strip("/")
    return os.path.join(save_root, *rp.split("/"))


def download_template(sess, res_path, save_root, timeout=1200):
    """下载模板 → (ok, local_path|None, size, msg)"""
    directory, fname = resolve_path(res_path)
    q = urllib.parse.urlencode({"file": fname, "directory": directory})
    st, hd, bd = sess.call("GET", "/ops/decision/file/download?" + q, timeout=timeout)
    if st != 200 or len(bd) < 100:
        return False, None, 0, "HTTP %s len=%d %s" % (
            st, len(bd), bd.decode("utf-8", "replace")[:150])
    ct = hd.get("Content-Type") or ""
    if "json" in ct.lower() or "html" in ct.lower():
        return False, None, 0, "返回非二进制 (%s): %s" % (ct, bd.decode("utf-8", "replace")[:150])
    fp = safe_local_path(save_root, res_path)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    io.open(fp, "wb").write(bd)
    return True, fp, len(bd), "ok"


# ==================================================== SQL → 表
SQL_KEYWORDS = {
    "select", "from", "where", "and", "or", "not", "on", "as", "case", "when",
    "then", "else", "end", "group", "by", "order", "having", "limit", "offset",
    "union", "all", "distinct", "left", "right", "inner", "outer", "cross",
    "full", "join", "with", "in", "exists", "between", "like", "is", "null",
    "dual", "values", "set", "into", "update", "delete", "insert",
}

# 标识符：支持 [中文表名] / `name` / "name" / 普通标识符（含中文）
# 裸标识符必须以字母/下划线/汉字开头，不允许纯 $，否则会匹配到 ${动态表名} 占位符
IDENT = r"(?:\[[^\]]+\]|`[^`]+`|\"[^\"]+\"|(?!\d)[^\W\d][\w$]*)"


def strip_sql_noise(sql):
    s = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    s = re.sub(r"--[^\n]*", " ", s)
    s = re.sub(r"'(?:[^'\\]|\\.|'')*'", "''", s)
    return s


def find_cte_names(sql):
    """所有 `标识符 AS (` 都视为 CTE 名（不能只抓 WITH 后第一个）"""
    return {m.group(1).lower() for m in
            re.finditer(r"(?i)([A-Za-z_][\w$]*)\s+as\s*\(", sql)}


def extract_tables(sql):
    if not sql or not sql.strip():
        return []
    s = strip_sql_noise(sql)
    ctes = find_cte_names(s)
    # 支持 1~4 段式：table / schema.table / catalog.schema.table（Trino/Presto）
    pat = re.compile(r"(?is)\b(?:from|join)\s+(" + IDENT + r"(?:\s*\.\s*" + IDENT + r"){0,3})")
    out, seen = [], set()
    for m in pat.finditer(s):
        t = re.sub(r"[`\"\[\]\s]", "", m.group(1)).strip()
        low = t.lower()
        if not t or low in SQL_KEYWORDS or low in ctes or low.startswith("select"):
            continue
        if t.startswith("$") or "${" in t:      # 动态表名占位符（如 ${if(...)}），跳过
            continue
        if low not in seen:
            seen.add(low); out.append(t)
    return out


# ==================================================== .fvs 解析
def _text_of(xml_fragment, tag):
    """取标签文本：兼容 <Tag><![CDATA[..]]></Tag>（.fvs）与 <Tag>裸文本</Tag>（.cpt/.frm）"""
    m = re.search(r"<%s\b[^>]*>(.*?)</%s>" % (tag, tag), xml_fragment, re.S)
    if not m:
        return ""
    v = m.group(1)
    v = re.sub(r"^\s*<!\[CDATA\[", "", v)
    v = re.sub(r"\]\]>\s*$", "", v)
    return v.strip()


def parse_datasets(tpl_text):
    out = []
    for m in re.finditer(r"<TableData\b([^>]*)>(.*?)</TableData>", tpl_text, re.S):
        attrs, body = m.group(1), m.group(2)
        name = (re.search(r'\bname="([^"]*)"', attrs) or [None, ""])[1]
        cls = (re.search(r'\bclass="([^"]*)"', attrs) or [None, ""])[1]
        short = cls.split(".")[-1]
        # NameTableData = 服务器数据集引用：模板里只有名字，SQL 不在此文件
        ref = _text_of(body, "Name") if "NameTableData" in cls else ""
        out.append({"name": name or ref, "class": short,
                    "connection": _text_of(body, "DatabaseName"),
                    "sql": _text_of(body, "Query"),
                    "page_sql": _text_of(body, "PageQuery"),
                    "server_ref": ref,
                    "derived_from": _text_of(body, "originalTableDataName")})
    return out


def parse_jumps(src_dir=None, tpl_text=None):
    """提取跳转路径。src_dir=None 时只解析传入的 tpl_text（用于 .cpt/.frm 单文件）。"""
    res, seen = [], set()

    def add(path, source, kind):
        p = (path or "").strip()
        if not p or (p, source) in seen:
            return
        seen.add((p, source))
        res.append({"path": p, "source": source, "kind": kind})

    if tpl_text is None and src_dir:
        tp = os.path.join(src_dir, "editor.tpl")
        tpl_text = io.open(tp, encoding="utf-8", errors="replace").read() \
            if os.path.exists(tp) else ""
    tpl_text = tpl_text or ""

    # 主 XML / editor.tpl 内（.fvs 里 JSON 被 HTML 转义）
    un = html.unescape(tpl_text)
    for m in re.finditer(r'"pathType"\s*:\s*"template"\s*,\s*"value"\s*:\s*"([^"]+)"', un):
        add(m.group(1), "editor.tpl", "JSON url")
    for m in re.finditer(r"<ReportletName\b[^>]*>(.*?)</ReportletName>", tpl_text, re.S):
        v = re.sub(r"^\s*<!\[CDATA\[", "", m.group(1))
        v = re.sub(r"\]\]>\s*$", "", v).strip()
        add(v, "editor.tpl", "ReportletName")

    # 目录内其它成员（.ec/.chart/.json，.fvs 专有）
    if src_dir and os.path.isdir(src_dir):
        for f in sorted(os.listdir(src_dir)):
            p = os.path.join(src_dir, f)
            if not os.path.isfile(p):
                continue
            if os.path.splitext(f)[1].lower() not in (".tpl", ".ec", ".chart", ".json"):
                continue
            if f == "editor.tpl":
                continue
            s = io.open(p, encoding="utf-8", errors="replace").read()
            u = html.unescape(s)
            for m in re.finditer(r'"pathType"\s*:\s*"template"\s*,\s*"value"\s*:\s*"([^"]+)"', u):
                add(m.group(1), f, "JSON url")
            for m in re.finditer(r"<ReportletName\b[^>]*>(.*?)</ReportletName>", s, re.S):
                v = re.sub(r"^\s*<!\[CDATA\[", "", m.group(1))
                v = re.sub(r"\]\]>\s*$", "", v).strip()
                add(v, f, "ReportletName")
            for m in re.finditer(r"[\"'>]([/][^\"'<>\s]{2,200}?\.(?:fvs|cpt|frm))", u):
                add(m.group(1), f, "路径字面量")
    else:
        # 单文件模式：再兜底扫一遍路径字面量
        for m in re.finditer(r"[\"'>]([/][^\"'<>\s]{2,200}?\.(?:fvs|cpt|frm))", un):
            add(m.group(1), "本文件", "路径字面量")
    return res


def parse_fvs(local_path, extract_root):
    """解析模板（.fvs 为 ZIP；.cpt/.frm 为纯 XML）：返回 dict"""
    info = {"datasets": [], "tables": [], "jumps": [], "format": "", "entries": 0,
            "inline_sql": [], "server_refs": [], "error": ""}
    try:
        if zipfile.is_zipfile(local_path):
            info["format"] = "zip"
            os.makedirs(extract_root, exist_ok=True)
            with zipfile.ZipFile(local_path) as z:
                info["entries"] = len(z.namelist())
                z.extractall(extract_root)
            tpl = os.path.join(extract_root, "editor.tpl")
            tpl_text = io.open(tpl, encoding="utf-8", errors="replace").read() \
                if os.path.exists(tpl) else ""
            info["format"] = "fvs(zip)" if tpl_text else "zip(无 editor.tpl)"
            ds = parse_datasets(tpl_text)
            jumps = parse_jumps(extract_root, tpl_text)
        else:
            # .cpt / .frm：纯 XML（根节点 WorkBook / Form）
            tpl_text = io.open(local_path, encoding="utf-8", errors="replace").read()
            root = (re.search(r"<([A-Za-z]+)[\s>]", tpl_text) or [None, "?"])[1]
            info["format"] = "xml(%s)" % root
            info["entries"] = 1
            ds = parse_datasets(tpl_text)
            jumps = parse_jumps(None, tpl_text)

        by_name = {d["name"]: d for d in ds}
        table_set, seen = [], set()
        for d in ds:
            tabs = extract_tables(d["sql"])
            if not tabs and d.get("derived_from"):
                src = by_name.get(d["derived_from"])
                tabs = extract_tables(src["sql"]) if src else []
                d["inherited"] = True
            d["tables"] = tabs
            for t in tabs:
                if t.lower() not in seen:
                    seen.add(t.lower()); table_set.append(t)
        info["datasets"] = ds
        info["tables"] = table_set
        info["jumps"] = jumps
        info["inline_sql"] = [d for d in ds if d["sql"].strip()]
        info["server_refs"] = [d for d in ds if d.get("server_ref")]
    except Exception as e:
        info["error"] = "%s: %s" % (type(e).__name__, e)
    return info
