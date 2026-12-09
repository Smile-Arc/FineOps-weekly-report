# -*- coding: utf-8 -*-
"""
模板血缘流水线：Excel 清单 → 分流下载/导出 → 解析 → 表名补全 → 输出 Excel
用法:
  python lineage_pipeline.py <输入.xlsx> <BI|FR>          # 正式跑
  python lineage_pipeline.py --demo                       # 内置 2 行试跑
输入 xlsx 两列: 目录路径 | 资源路径（一份对应一个集群）
输出 xlsx 五列: 目录路径 | 资源路径 | 物理表 | 数据连接 | 备注
"""
import io, os, sys, json, re, ssl, time, base64, zipfile, shutil, tempfile
import subprocess
import urllib.request, urllib.error, urllib.parse
import http.cookiejar as cjmod
from collections import OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fvs_lib import (FineOpsSession, download_template, parse_fvs, parse_jumps,
                     extract_tables, resolve_path)

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
DAP = "https://dap.dfpv.com.cn"
OPS_BASE = "http://10.0.0.10"
OPS_USER, OPS_PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
BI_USER, BI_PWD = "admin", "mj%&4S%#"
FR_USER, FR_PWD = "admin", "bwRB^UG3"
TPL_EXT = (".fvs", ".cpt", ".frm")
MAX_JUMP = 500

# ==================================================== AES（openssl）
def aes_dec(b64, key):
    raw = base64.b64decode(b64)
    with tempfile.TemporaryDirectory() as td:
        ci, co = os.path.join(td, "i"), os.path.join(td, "o")
        io.open(ci, "wb").write(raw)
        r = subprocess.run(["openssl", "enc", "-d", "-aes-128-ecb", "-K", key.hex(),
                            "-in", ci, "-out", co], capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace")[:100])
        return io.open(co, "rb").read().decode("utf-8", "replace")

# ==================================================== 决策应用会话（dap.dfpv.com.cn/<ctx>）
class AppSession:
    def __init__(self, cluster, logfn=print):
        self.cluster = cluster
        self.ctx = "/finebi/decision" if cluster == "BI" else "/finereport/decision"
        self.user, self.pwd = ((BI_USER, BI_PWD) if cluster == "BI" else (FR_USER, FR_PWD))
        self.log = logfn
        ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        self.jar = cjmod.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar),
                                              urllib.request.HTTPSHandler(context=ctx))
        self.token = None
        self.key = None

    def _h(self, json_body=False):
        h = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*",
             "X-Requested-With": "XMLHttpRequest", "Referer": DAP + self.ctx}
        if json_body:
            h["Content-Type"] = "application/json;charset=UTF-8"
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        return h

    def req(self, method, path, obj=None, timeout=90, raw=False):
        data = json.dumps(obj).encode() if obj is not None else None
        attempt = 0
        while True:
            attempt += 1
            try:
                r = self.op.open(urllib.request.Request(DAP + self.ctx + path, data=data,
                                    headers=self._h(obj is not None), method=method),
                                    timeout=timeout)
                return r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                body = e.read()
                if e.code == 404 and b"nginx" in body and attempt < 12:
                    time.sleep(min(1.5, 0.3 * attempt)); continue
                return e.code, {}, body
            except Exception as e:
                if attempt < 5: time.sleep(0.5); continue
                return -1, {}, str(e).encode()

    def jreq(self, method, path, obj=None, timeout=90):
        st, hd, b = self.req(method, path, obj, timeout)
        try:
            return st, json.loads(b.decode("utf-8", "replace"))
        except Exception:
            return st, {"_raw": b.decode("utf-8", "replace")[:200]}

    def login(self):
        st, j = self.jreq("POST", "/login", {"username": self.user,
                                             "password": self.pwd, "validity": -2})
        self.token = j["data"]["accessToken"]
        self.log("[会话:%s] 登录成功" % self.cluster)

    def get_key(self):
        """从登录后的外壳 HTML 现读 decryptionKey（支持 JSON 转义引号）"""
        if self.key:
            return self.key
        st, hd, b = self.req("GET", "")
        h = b.decode("utf-8", "replace")
        m = re.search(r'\\?"decryptionKey\\?"\s*:\s*\\?"([^"\\]+)', h)
        if not m:
            raise RuntimeError("外壳中未找到 decryptionKey")
        self.key = m.group(1).encode()
        self.log("[会话:%s] decryptionKey=%r" % (self.cluster, self.key.decode()))
        return self.key

    # ---- 数据集 / 连接（两集群统一走 /v10）
    def datasets(self):
        st, j = self.jreq("GET", "/v10/dataset", timeout=120)
        return j.get("data") or []
    def connections(self):
        st, j = self.jreq("GET", "/v10/config/connection/list", timeout=120)
        return j.get("data") or []

    # ---- BI 模板专用（仅 /finebi）
    def tables_get(self, names):
        st, j = self.jreq("POST", "/v5/conf/tables/get", {"tableNames": names}, timeout=180)
        return j.get("data") or []
    def migration_folders(self):
        out = []
        st, j = self.jreq("GET", "/v5/conf/migration/subjects/folders")
        collect_nodes(j.get("data"), out)
        st, j = self.jreq("GET", "/v5/conf/migration/subjects/users/folders")
        root2 = j.get("data")
        for x in (root2 if isinstance(root2, list) else [root2] if isinstance(root2, dict) else []):
            collect_nodes(x, out)
        return out
    def migration_folder(self, fid):
        st, j = self.jreq("GET", "/v5/conf/migration/subjects/folders/%s" % fid)
        return j.get("data") or {}
    def migration_export(self, subject_id):
        payload = {
            "exportOptionMap": {"withPrivileges": False, "withSubTemplate": True,
                                "withExcelAttachment": False, "exportPublicLink": False,
                                "exportScheduleJob": False, "exportRelatedResource": True},
            "entryIds": [], "connNames": [], "dataSetIds": [],
            "itemIdsBean": {"subjectIds": [subject_id], "packIds": [], "tableNames": [],
                            "indexIds": [], "dimensionIds": [], "businessModelIds": [],
                            "modelIndexIds": [], "modelIndexFolderIds": [],
                            "modelDimensionIds": [], "modelDimensionFolderIds": [],
                            "modelTableIds": [], "modelTableFolderIds": [],
                            "modelBusinessModelIds": [], "modelBusinessModelFolderIds": []}}
        form = ("data=" + urllib.parse.quote(json.dumps(payload, ensure_ascii=False))).encode()
        attempt = 0
        while attempt < 12:
            attempt += 1
            try:
                r = self.op.open(urllib.request.Request(
                    DAP + self.ctx + "/v5/conf/migration/export", data=form, method="POST",
                    headers={"User-Agent": "Mozilla/5.0",
                             "Content-Type": "application/x-www-form-urlencoded",
                             "Referer": DAP + self.ctx}), timeout=600)
                return r.read(), r.headers.get("Content-Type") or ""
            except urllib.error.HTTPError as e:
                body = e.read()
                if e.code == 404 and b"nginx" in body and attempt < 12:
                    time.sleep(min(1.5, 0.3 * attempt)); continue
                raise RuntimeError("导出 HTTP %s: %s" % (e.code, body[:150]))
            except Exception as e:
                if attempt < 5: time.sleep(0.5); continue
                raise

def collect_nodes(node, acc):
    """递归收集迁移树中的文件夹节点"""
    if not isinstance(node, dict):
        return
    if node.get("id"):
        acc.append(node)
    for k in ("folders", "subSubjects", "subjects", "children"):
        for c in node.get(k) or []:
            collect_nodes(c, acc)

# ==================================================== 命名空间推导（来自 qualify_tables）
def parse_ns(url, schema, typ):
    url = (url or "").strip(); schema = (schema or "").strip(); typ = (typ or "").lower()
    if not url:
        return schema, "仅 schema 字段"
    u = url[5:] if url.lower().startswith("jdbc:") else url
    m = re.search(r"//[^/]+/([^?]*)", u)
    tail = m.group(1) if m else ""
    segs = [s for s in tail.split("/") if s]
    if typ in ("trino", "presto"):
        if len(segs) >= 2: return "%s.%s" % (segs[0], segs[1]), "url: catalog/schema"
        if len(segs) == 1: return ("%s.%s" % (segs[0], schema) if schema else segs[0]), "url catalog+schema"
        return schema, "仅 schema"
    if typ == "starrocks":
        if segs:
            p = segs[0]
            return (p if "." in p else "default_catalog." + p), "url: catalog.schema"
        return schema, "仅 schema"
    if typ == "mysql":
        return (segs[0] if segs else schema), "url: database"
    if typ in ("postgresql", "hw-libr-a", "gaussdb"):
        return (schema or (segs[0] if segs else "public")), "schema 字段"
    if typ in ("dm", "oracle"):
        return (schema or (segs[0] if segs else "")), "schema 字段"
    if typ == "sqlite": return "", "本地文件库"
    if typ in ("elastic", "elasticsearch"): return "", "检索库（非 SQL 表）"
    return (schema or (segs[0] if segs else "")), "schema/路径"

# ==================================================== 解析结果归集
class RowResult:
    def __init__(self, dir_path, res_path):
        self.dir_path = dir_path; self.res_path = res_path
        self.items = []       # (数据连接, 物理表, 备注)
        self.notes = []
    def add(self, conn, table, note=""):
        self.items.append((conn, table, note))

def qualify(raw, conn, conn_ns):
    """返回 (补全后表名, 备注)"""
    if raw.startswith("$") or "${" in raw:
        return raw, "动态表名"
    parts = raw.split("."); n = len(parts)
    ns = conn_ns.get(conn, "")
    if n >= 3:
        return raw, ""
    if n == 2:
        if ns and ns.count(".") == 1 and not raw.lower().startswith(ns.split(".")[0].lower()):
            return "%s.%s" % (ns.split(".")[0], raw), "补 catalog"
        return raw, ""
    if not conn:
        return raw, "数据连接未知，无法补全"
    if not ns:
        return raw, "连接无默认库，无法补全"
    return "%s.%s" % (ns, raw), "补默认命名空间"

# ==================================================== 文件模板（含跳转递归）
def process_file(res_path, rowres, ops, app, conn_ns, srv_sql, visited, depth=0, log=print):
    key = res_path.replace("\\", "/").strip("/").lower()
    if key in visited:
        return
    visited.add(key)
    if depth == 0:
        log("  ◇ [%s] 下载解析" % res_path)
    ok, fp, size, msg = download_template(ops, res_path,
                                          os.path.join(ROOT, "parsed", "_pipe"))
    if not ok:
        rowres.notes.append("下载失败(%s): %s" % (res_path, msg))
        return
    ex = os.path.join(ROOT, "parsed", "_pipe_ex")
    if os.path.isdir(ex):
        shutil.rmtree(ex)
    info = parse_fvs(fp, ex)
    if info.get("error"):
        rowres.notes.append("解析失败(%s): %s" % (res_path, info["error"]))
        return

    def emit(ds_name, conn, sql, tag=""):
        if not sql:
            return
        for t in extract_tables(sql):
            if t.startswith("$") or "${" in t:
                rowres.add(conn, t, "动态表名")
            else:
                q, note = qualify(t, conn, conn_ns)
                rowres.add(conn, q, (note + ("；" + tag if tag else "")).strip("；"))

    # ① 内联 SQL 数据集
    for ds in info["datasets"]:
        conn = ds.get("connection") or ""
        if ds.get("sql"):
            emit(ds.get("name"), conn, ds["sql"], tag="")
        elif ds.get("server_ref"):
            ref = ds["server_ref"]
            if ref in srv_sql:
                emit(ds.get("name"), srv_sql[ref]["conn"], srv_sql[ref]["sql"],
                     tag="服务器数据集:%s" % ref)
            else:
                rowres.notes.append("服务器数据集不存在(已删除?): %s" % ref)

    # ② 跳转递归（仅文件模板家族）
    if depth < 6 and len(visited) < MAX_JUMP:
        for j in info.get("jumps", []):
            tgt = j["path"].replace("\\", "/").strip()
            if not tgt.lower().endswith(TPL_EXT):
                continue
            base = res_path.replace("\\", "/").rsplit("/", 1)[0] if "/" in res_path else ""
            full = tgt.lstrip("/") if tgt.startswith("/") else \
                (base + "/" + tgt.lstrip("/")).strip("/")
            if full.lower() != key and full.lower() not in visited:
                process_file(full, rowres, ops, app, conn_ns, srv_sql, visited, depth + 1, log)

# ==================================================== BI 模板（迁移导出）
def resolve_subject(app, path):
    """迁移树逐段解析 → subjectId（支持任意深度、多分支回溯）"""
    segs = [s for s in path.replace("\\", "/").split("/") if s.strip()]
    folders = app.migration_folders()
    # 候选起点：首段匹配名称/创建人/id 后缀
    starts = [f for f in folders
              if f.get("name") == segs[0] or f.get("createBy") == segs[0]
              or str(f.get("id", "")).endswith("__" + segs[0])]
    def subj_in(folder, name):
        for s in folder.get("subjects") or []:
            if s.get("name") == name:
                return s
        return None
    def walk(folder, i):
        if i >= len(segs):
            return None, None
        s = subj_in(folder, segs[i])
        if s and i == len(segs) - 1:
            return s, folder
        # 该段是子文件夹
        for c in folder.get("folders") or []:
            if c.get("name") == segs[i]:
                return walk(c, i + 1)
        # 文件夹详情可能未展开 → 惰性拉取
        det = app.migration_folder(folder.get("id"))
        if det:
            for c in det.get("folders") or []:
                if c.get("name") == segs[i]:
                    return walk(c, i + 1)
            s2 = subj_in(det, segs[i])
            if s2 and i == len(segs) - 1:
                return s2, det
        return None, None
    for f in starts:
        s, holder = walk(f, 1)
        if s:
            return s, holder
    # 兜底：最后一段作为主题名全局搜
    for f in folders:
        s = subj_in(f, segs[-1])
        if s:
            return s, f
    return None, None


def server_table_map(app, log=print):
    """扫描全部业务包：显示名(transferName) → [服务器表 uuid]"""
    m = {}
    page = 1
    while True:
        st, j = app.jreq("POST", "/v5/conf/packages/list",
                         {"filter": {}, "sort": 2, "privilege": "use",
                          "pageIndex": page, "pageSize": 100})
        items = ((j.get("data") or {}).get("items")) or []
        ids = [p["id"] for p in items if p.get("itemType") == 49]
        log("    业务包页 %d: %d 个" % (page, len(ids)))
        for pid in ids:
            try:
                st, j2 = app.jreq("GET", "/v5/conf/packs/search/%s" % pid, timeout=120)
            except Exception:
                continue
            def walk(node):
                if not isinstance(node, dict):
                    return
                bt = node.get("businessTableBean")
                if isinstance(bt, dict) and bt.get("name"):
                    m.setdefault(bt.get("transferName") or bt["name"], []).append(bt["name"])
                for k in ("folders", "tables", "subjects", "children"):
                    for c in node.get(k) or []:
                        walk(c)
            walk(j.get("data"))
        if len(items) < 100 or page >= 20:
            break
        page += 1
    return m

def process_bi(res_path, rowres, app, conn_ns, srv_sql, tmap, log=print):
    subj, holder = resolve_subject(app, res_path)
    if not subj:
        rowres.notes.append("BI 模板路径未解析到仪表板: %s" % res_path)
        return
    log("  ◇ BI 模板: %s (id=%s)" % (subj.get("name"), str(subj.get("id"))[:16]))
    zb, ct = app.migration_export(subj["id"])
    if zb[:2] != b"PK":
        rowres.notes.append("BI 导出失败: %s" % zb[:150].decode("utf-8", "replace"))
        return
    zdir = os.path.join(ROOT, "parsed", "_bi_exp")
    if os.path.isdir(zdir):
        shutil.rmtree(zdir)
    with zipfile.ZipFile(io.BytesIO(zb)) as z:
        z.extractall(zdir)
    bi = json.load(io.open(os.path.join(zdir, "export_temp_dir", "bi_entity.json"),
                           encoding="utf-8"))
    # ① 包内表：收集全部 uuid 线索 + 血缘链（transferName 级）
    beans = []
    def collect(bean):
        if isinstance(bean, dict) and bean.get("name"):
            beans.append(bean)
    for x in (bi.get("tableMigrationBeans") or []):
        if isinstance(x, dict):
            collect(x.get("businessTableBean"))
            for y in (x.get("tableMigrationBeans") or []):
                collect(y.get("businessTableBean") if isinstance(y, dict) else None)
    pkg = OrderedDict()
    for b in beans:
        tn = b.get("transferName") or b["name"]
        e = pkg.setdefault(tn, {"source": None, "uuids": set()})
        if b.get("sourceTable") and b["sourceTable"].get("transferName"):
            e["source"] = b["sourceTable"]["transferName"]
        e["uuids"].add(b["name"])
        if b.get("sourceTable") and b["sourceTable"].get("name"):
            e["uuids"].add(b["sourceTable"]["name"])
    log("  包内 BI 表 %d 张" % len(pkg))
    key = app.get_key()

    # ② 闭包扩张：tables/get 直到拿到带 sql 的 bean（导出包 uuid 每次导出会重生成，
    #    且批量请求可能返回包装层 bean，故按 sourceTable 逐层追）
    pool = {}
    frontier = sorted({u for e in pkg.values() for u in e["uuids"]})
    for rnd in range(1, 7):
        new = [u for u in frontier if u not in pool]
        if not new:
            break
        got = app.tables_get(new)
        log("    tables/get 轮 %d: 请求 %d 返回 %d" % (rnd, len(new), len(got)))
        frontier = []
        for t in got:
            nm = t.get("name")
            pool[nm] = t
            if not t.get("sql"):
                src = (t.get("sourceTable") or {}).get("name")
                if src and src not in pool:
                    frontier.append(src)
        time.sleep(0.15)

    log("    [pool] %d 个 bean: %s" % (len(pool), {
        u: ("SQL" if t.get("sql") else "无sql") for u, t in pool.items()}))

    # ③ 血缘链：每张包内表 → 沿 sourceTable 找到带 sql 的底层表
    sql_tables = {}     # uuid → (conn, sql)
    def find_sql_uuid(uid, seen):
        if uid in sql_tables:
            return sql_tables[uid]
        if uid in seen:
            return None
        seen.add(uid)
        b = pool.get(uid) or {}
        if b.get("sql"):
            sql_tables[uid] = (b.get("connectionName") or "", aes_dec(b["sql"], key))
            return sql_tables[uid]
        src = (b.get("sourceTable") or {}).get("name")
        log("      [追] uid=%s 无sql → src=%s (pool含?%s)" % (
            uid[:12], str(src)[:14], src in pool if src else "-"))
        if src:
            r = find_sql_uuid(src, seen)
            if r:
                sql_tables[uid] = r
                return r
        return None
    for tn, e in pkg.items():
        r = None
        for u in sorted(e["uuids"]):
            r = find_sql_uuid(u, set())
            if r:
                break

    # ④ 归集
    okn = 0
    for tn in pkg:
        r = None
        for u in sorted(pkg[tn]["uuids"]):
            r = find_sql_uuid(u, set())
            if r:
                break
        if not r:
            rowres.notes.append("BI 表 %s: 未能取得 SQL（可能动态/本地数据）" % tn)
            log("    △ %-30s 未能取得 SQL" % str(tn)[:30])
            continue
        conn, sql = r
        for t in extract_tables(sql):
            q2, note = qualify(t, conn, conn_ns)
            rowres.add(conn, q2, note)
        okn += 1
        log("    ✓ %-30s 连接=%-14s SQL %dB  表 %d" % (
            str(tn)[:30], conn[:14], len(sql), len(extract_tables(sql))))
    log("  取得 SQL: %d/%d" % (okn, len(pkg)))


# ==================================================== 主流程
def run(rows, cluster):
    log = print
    log("=" * 96)
    log("模板血缘流水线  集群=%s  行数=%d" % (cluster, len(rows)))
    log("=" * 96)
    # ① FineOps 会话（下载文件模板）
    ops = FineOpsSession(cluster=cluster.lower(), logfn=lambda x: None)
    ops.login()
    log("[FineOps] 登录成功 projectId=%s" % ops.project_id)
    # ② 决策应用会话（数据集/连接/导出）
    app = AppSession(cluster)
    app.login()
    app.get_key()
    # ③ 连接 → 命名空间
    conn_ns = {}
    for c in app.connections():
        try:
            inner = json.loads(c.get("connectionData") or "{}")
        except Exception:
            inner = {}
        ns, _ = parse_ns(inner.get("url"), inner.get("schema"), inner.get("database"))
        conn_ns[c.get("connectionName")] = ns
    log("[连接] %d 个（命名空间已解析）" % len(conn_ns))
    tmap = server_table_map(app, log)
    log("[服务器表映射] 显示名→uuid 共 %d 个" % len(tmap))
    # ④ 服务器数据集 → 名 → (连接, SQL)
    srv_sql = {}
    key = app.get_key()
    for x in app.datasets():
        try:
            inner = json.loads(x.get("datasetData") or "{}")
        except Exception:
            continue
        q = inner.get("query")
        if not q:
            continue
        try:
            sql = aes_dec(q, key)
        except Exception:
            continue
        srv_sql[x.get("datasetName")] = {"conn": inner.get("database") or "",
                                         "sql": sql}
    log("[服务器数据集] %d 个（SQL 已解密）" % len(srv_sql))

    results = []
    visited = set()
    for dir_path, res_path in rows:
        rr = RowResult(dir_path, res_path)
        log("\n▶ %s" % res_path)
        try:
            if res_path.lower().endswith(TPL_EXT):
                process_file(res_path, rr, ops, app, conn_ns, srv_sql, visited)
            elif cluster.upper() == "BI":
                process_bi(res_path, rr, app, conn_ns, srv_sql, tmap, log)
            else:
                rr.notes.append("FR 集群不支持 BI 模板（无扩展名）")
        except Exception as e:
            rr.notes.append("处理异常: %s: %s" % (type(e).__name__, e))
        if not rr.items:
            rr.add("", "（未识别到物理表）", "；".join(rr.notes) or "无数据来源")
        log("    → 物理表 %d 个, 连接 %d 个, 备注 %d 条" % (
            len({t for _, t, _ in rr.items if not t.startswith("（")}),
            len({c for c, _, _ in rr.items if c}),
            len(rr.notes)))
        results.append(rr)

    # ⑤ 输出 xlsx
    out = os.path.join(ROOT, "output", "模板血缘_%s.xlsx" % cluster)
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active; ws.title = "血缘明细"
    ws.append(["目录路径", "资源路径", "物理表", "数据连接", "备注"])
    for rr in results:
        seen = set()
        emitted = 0
        for conn, table, note in rr.items:
            k = (rr.dir_path, rr.res_path, conn, table)
            if k in seen:
                continue
            seen.add(k)
            ws.append([rr.dir_path, rr.res_path, table, conn, note]); emitted += 1
        if emitted == 0:
            ws.append([rr.dir_path, rr.res_path, "（未识别到物理表）", "",
                       "；".join(rr.notes) or "无数据来源"])
    # 汇总 sheet
    ws2 = wb.create_sheet("汇总")
    ws2.append(["资源路径", "物理表数", "连接数", "备注"])
    for rr in results:
        tabs = {t for _, t, _ in rr.items if not t.startswith("（")}
        conns = {c for c, _, _ in rr.items if c}
        ws2.append([rr.res_path, len(tabs), len(conns), "；".join(rr.notes)])
    wb.save(out)
    log("\n输出: %s" % out)
    return out

# ==================================================== 入口
def read_excel(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    ws = wb.active
    rows, hdr_row, col_map = [], None, {}
    for i, row in enumerate(ws.iter_rows(values_only=True), 1):
        vals = [str(v).strip() if v is not None else "" for v in row]
        if hdr_row is None and "资源路径" in vals:
            hdr_row = i
            for j, v in enumerate(vals):
                if v in ("目录路径", "资源路径"):
                    col_map[v] = j
            continue
        if hdr_row and i > hdr_row:
            d = vals[col_map.get("目录路径", 0)]
            r = vals[col_map.get("资源路径", 1)] if "资源路径" in col_map else vals[1]
            if r:
                rows.append((d, r))
    return rows

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--demo":
        rows = [("", "整车物流发运.frm"), ("", "9007674/奕境小订订单明细报表")]
        cluster = "FR"
        # demo：一行 FR 文件模板 + 一行 BI 模板（BI 模板强制走 BI 会话）
        return run_mixed_demo()
    if len(sys.argv) < 3:
        print(__doc__); sys.exit(2)
    rows = read_excel(sys.argv[1])
    cluster = sys.argv[2].upper()
    print("输入 %d 行, 集群 %s" % (len(rows), cluster))
    out = run(rows, cluster)
    print("完成 →", out)

def run_mixed_demo():
    """两行试跑：FR 文件模板 + BI 模板（验证双通道）"""
    import openpyxl
    log = print
    results = []
    # FR 文件模板
    ops = FineOpsSession(cluster="fr", logfn=lambda x: None)
    ops.login()
    app_fr = AppSession("FR"); app_fr.login(); app_fr.get_key()
    conn_ns = {}
    for c in app_fr.connections():
        try: inner = json.loads(c.get("connectionData") or "{}")
        except Exception: inner = {}
        ns, _ = parse_ns(inner.get("url"), inner.get("schema"), inner.get("database"))
        conn_ns[c.get("connectionName")] = ns
    srv_sql = {}
    key = app_fr.get_key()
    for x in app_fr.datasets():
        try: inner = json.loads(x.get("datasetData") or "{}")
        except Exception: continue
        q = inner.get("query")
        if not q: continue
        try: srv_sql[x.get("datasetName")] = {"conn": inner.get("database") or "",
                                              "sql": aes_dec(q, key)}
        except Exception: pass
    rr = RowResult("", "整车物流发运.frm")
    visited = set()
    log("▶ [FR] 整车物流发运.frm")
    process_file("整车物流发运.frm", rr, ops, app_fr, conn_ns, srv_sql, visited)
    results.append(rr)
    # BI 模板
    app_bi = AppSession("BI"); app_bi.login(); app_bi.get_key()
    tmap_bi = server_table_map(app_bi, log)
    conn_ns2 = {}
    for c in app_bi.connections():
        try: inner = json.loads(c.get("connectionData") or "{}")
        except Exception: inner = {}
        ns, _ = parse_ns(inner.get("url"), inner.get("schema"), inner.get("database"))
        conn_ns2[c.get("connectionName")] = ns
    rr2 = RowResult("", "9007674/奕境小订订单明细报表")
    log("▶ [BI] 9007674/奕境小订订单明细报表")
    process_bi("9007674/奕境小订订单明细报表", rr2, app_bi, conn_ns2, {}, tmap_bi, log)
    results.append(rr2)
    # 输出
    out = os.path.join(ROOT, "output", "模板血缘_试跑.xlsx")
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = "血缘明细"
    ws.append(["目录路径", "资源路径", "物理表", "数据连接", "备注"])
    for rr in results:
        seen = set()
        for conn, table, note in rr.items:
            k = (conn, table)
            if k in seen: continue
            seen.add(k)
            ws.append([rr.dir_path, rr.res_path, table, conn, note])
        if not rr.items:
            ws.append([rr.dir_path, rr.res_path, "（未识别到物理表）", "",
                       "；".join(rr.notes)])
    ws2 = wb.create_sheet("汇总")
    ws2.append(["资源路径", "物理表数", "连接数", "备注"])
    for rr in results:
        tabs = {t for _, t, _ in rr.items if not t.startswith("（")}
        conns = {c for c, _, _ in rr.items if c}
        ws2.append([rr.res_path, len(tabs), len(conns), "；".join(rr.notes)])
    wb.save(out)
    print("\n试跑输出: %s" % out)
    for rr in results:
        tabs = sorted({t for _, t, _ in rr.items if not t.startswith("（")})
        print("\n[%s] 物理表 %d:" % (rr.res_path, len(tabs)))
        for t in tabs: print("   ", t)
        if rr.notes: print("  备注:", "；".join(rr.notes))

if __name__ == "__main__":
    main()
