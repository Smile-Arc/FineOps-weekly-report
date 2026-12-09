# -*- coding: utf-8 -*-
"""
按资源路径导出 FineBI 仪表板资源包（resource.zip）
  路径形如: admin/奕派纳米融合报表/融合分渠道销售漏斗_经销商
           9007674/东风奕派融合分渠道销售漏斗_区域
链路: 登录 → 迁移树解析路径 → 表单 POST /v5/conf/migration/export → 下载 zip
用法: bi_export.py <资源路径> [输出目录]
"""
import io, os, sys, json, re, ssl, time, zipfile
import urllib.request, urllib.error, urllib.parse
import http.cookiejar as cjmod

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
BASE = "https://dap.dfpv.com.cn"
CTX = "/finebi/decision"
USER = os.environ.get("BI_USER", "admin")
PWD = os.environ.get("BI_PWD", "mj%&4S%#")

PATH = sys.argv[1] if len(sys.argv) > 1 else ""
OUTDIR = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "output", "bi_exports")
if not PATH:
    print("用法: bi_export.py <资源路径> [输出目录]")
    sys.exit(2)

OUT_TXT = os.path.join(ROOT, "tools", "_bi_export.txt")
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(L))

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = cjmod.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                 urllib.request.HTTPSHandler(context=ctx))
TOKEN = [None]

def H(json_body=False):
    h = {"User-Agent": "Mozilla/5.0",
         "Accept": "application/json, text/plain, */*",
         "X-Requested-With": "XMLHttpRequest",
         "Referer": BASE + CTX}
    if json_body:
        h["Content-Type"] = "application/json;charset=UTF-8"
    if TOKEN[0]:
        h["Authorization"] = "Bearer " + TOKEN[0]
    return h

def req(method, path, obj=None, timeout=90, _retry=True):
    data = json.dumps(obj).encode() if obj is not None else None
    attempt = 0
    while True:
        attempt += 1
        try:
            r = OP.open(urllib.request.Request(BASE + CTX + path, data=data,
                        headers=H(obj is not None), method=method), timeout=timeout)
            return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if _retry and e.code == 404 and "nginx" in body and attempt < 12:
                time.sleep(min(1.5, 0.3 * attempt)); continue
            return e.code, {}, body.encode()
        except Exception as e:
            if _retry and attempt < 5:
                time.sleep(0.5); continue
            return -1, {}, str(e).encode()

def jreq(method, path, obj=None, timeout=90):
    st, hd, b = req(method, path, obj, timeout)
    try:
        return st, json.loads(b.decode("utf-8", "replace"))
    except Exception:
        return st, {"_raw": b.decode("utf-8", "replace")[:200]}

# ---------- ① 登录
log("=" * 96)
log("FineBI 资源导出（按资源路径）")
log("路径: %s" % PATH)
log("=" * 96)
st, j = jreq("POST", "/login", {"username": USER, "password": PWD, "validity": -2})
TOKEN[0] = j["data"]["accessToken"]
log("[会话] 登录成功 (admin)")

# ---------- ② 迁移树
def collect_folders(node, acc):
    """递归收集文件夹节点"""
    if not isinstance(node, dict):
        return
    if node.get("id") and (node.get("subjects") is not None or node.get("folders") is not None
                           or str(node.get("id", "")).startswith("__my_analysis__")):
        acc.append(node)
    for k in ("folders", "subSubjects", "children"):
        for c in node.get(k) or []:
            collect_folders(c, acc)

folders = []
st, j = jreq("GET", "/v5/conf/migration/subjects/folders")
root = j.get("data")
if isinstance(root, dict):
    collect_folders(root, folders)
elif isinstance(root, list):
    for x in root: collect_folders(x, folders)
log("[树1] subjects/folders 收集到文件夹 %d 个" % len(folders))

st, j = jreq("GET", "/v5/conf/migration/subjects/users/folders")
root2 = j.get("data")
if isinstance(root2, list):
    for x in root2: collect_folders(x, folders)
elif isinstance(root2, dict):
    for x in (root2 if isinstance(root2, list) else [root2]): collect_folders(x, folders)
log("[树2] users/folders 合计文件夹 %d 个" % len(folders))

# ---------- ③ 路径解析（逐段下行，文件夹名/创建人/id 后缀都可匹配）
segs = [s for s in PATH.replace("\\", "/").split("/") if s.strip()]
cur = None
subject = None
for i, seg in enumerate(segs):
    # 匹配文件夹
    cand = [f for f in folders
            if f.get("name") == seg
            or f.get("createBy") == seg
            or str(f.get("id", "")).endswith("__" + seg)
            or str(f.get("id", "")) == "__my_analysis__" + seg]
    child = None
    if cur:
        pid = cur.get("id")
        child = next((f for f in cand if f.get("parentId") == pid), None)
    else:
        child = cand[0] if cand else None
    if child and i < len(segs) - 1:
        cur = child
        log("  [%d] 文件夹 %s → id=%s" % (i + 1, seg, str(child.get("id"))[:28]))
        continue
    # 匹配主题（当前文件夹或全局）
    subs = []
    if cur:
        subs = cur.get("subjects") or []
    if not subs and cur:
        # 惰性拉取该文件夹详情
        st2, j2 = jreq("GET", "/v5/conf/migration/subjects/folders/%s" % cur.get("id"))
        subs = ((j2.get("data") or {}).get("subjects")) or []
    subj = next((s for s in subs if s.get("name") == seg), None)
    if subj:
        subject = subj
        log("  [%d] 仪表板 %s → id=%s" % (i + 1, seg, str(subj.get("id"))[:28]))
        break
    # 该段可能是子文件夹（最后一段是仪表板的情况已处理）
    if child:
        cur = child
        log("  [%d] 文件夹 %s → id=%s" % (i + 1, seg, str(child.get("id"))[:28]))
    else:
        log("  ⚠ [%d] 段 %r 未匹配到文件夹或仪表板" % (i + 1, seg))

if not subject:
    log("\n✗ 未能解析出仪表板，路径可能不完整或名称不一致")
    sys.exit(1)

subj_id = subject["id"]
log("\n[解析] 仪表板: %s  (subjectId=%s)" % (subject.get("name"), subj_id))

# ---------- ④ 表单导出
payload = {
    "exportOptionMap": {"withPrivileges": False, "withSubTemplate": True,
                        "withExcelAttachment": False, "exportPublicLink": False,
                        "exportScheduleJob": False, "exportRelatedResource": True},
    "entryIds": [], "connNames": [], "dataSetIds": [],
    "itemIdsBean": {"subjectIds": [subj_id], "packIds": [], "tableNames": [],
                    "indexIds": [], "dimensionIds": [], "businessModelIds": [],
                    "modelIndexIds": [], "modelIndexFolderIds": [],
                    "modelDimensionIds": [], "modelDimensionFolderIds": [],
                    "modelTableIds": [], "modelTableFolderIds": [],
                    "modelBusinessModelIds": [], "modelBusinessModelFolderIds": []}}
# 前端 exportFileByForm：单字段 data = encodeURIComponent(JSON.stringify(payload))
payload_json = json.dumps(payload, ensure_ascii=False)
form = ("data=" + urllib.parse.quote(payload_json)).encode()

log("[导出] POST /v5/conf/migration/export  form data=%d 字节" % len(form))
attempt, b, cth = 0, b"", ""
url = BASE + CTX + "/v5/conf/migration/export"
while attempt < 12:
    attempt += 1
    try:
        r = OP.open(urllib.request.Request(url, data=form, method="POST", headers={
            "User-Agent": "Mozilla/5.0",
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": BASE + CTX}), timeout=600)
        b = r.read(); cth = r.headers.get("Content-Type") or ""
        break
    except urllib.error.HTTPError as e:
        b = e.read(); cth = e.headers.get("Content-Type") or ""
        if e.code == 404 and "nginx" in b.decode("utf-8", "replace"):
            time.sleep(min(1.5, 0.3 * attempt)); continue
        break
    except Exception as ex:
        time.sleep(0.5); continue
log("  HTTP 完成  Content-Type=%s  收到 %d 字节" % (cth, len(b)))

# 若返回 JSON 而非 zip，说明是异步/报错
if b[:1] == b"{" or b[:1] == b"<":
    log("  ✗ 未返回 zip，响应: %s" % b[:400].decode("utf-8", "replace"))
    sys.exit(1)
if b[:2] != b"PK":
    log("  ✗ 响应不是 ZIP（头=%r）" % b[:8]); sys.exit(1)

os.makedirs(OUTDIR, exist_ok=True)
zip_path = os.path.join(OUTDIR, "%s.zip" % subject.get("name"))
io.open(zip_path, "wb").write(b)
log("  ✓ 已保存: %s (%.1f KiB)" % (zip_path, len(b) / 1024.0))

# ---------- ⑤ 校验 + 解析
import zipfile
try:
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
    log("  ✓ ZIP 有效: %d 条目" % len(names))
    for n in names:
        log("      %s" % n)
except Exception as e:
    log("  ✗ ZIP 校验失败: %s" % e); sys.exit(1)

log("\n[后续] 可用 bi_resource_parse.py 解析: %s" % zip_path)
io.open(os.path.join(ROOT, "tools", "_bi_export_result.json"), "w", encoding="utf-8").write(
    json.dumps({"path": PATH, "subjectId": subj_id, "subjectName": subject.get("name"),
                "zip": zip_path, "zip_bytes": len(b)}, ensure_ascii=False, indent=2))
