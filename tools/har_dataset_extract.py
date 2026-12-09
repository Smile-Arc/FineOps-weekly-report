# -*- coding: utf-8 -*-
"""从 HAR 提取: 数据集列表 / 连接列表 / 解密配置（自动识别 BI 或 FR）"""
import io, os, sys, json, re

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
HAR = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\Smile_Arc\Desktop\dap.dfpv.com.cn.har"
TAG = sys.argv[2] if len(sys.argv) > 2 else "BI"

d = json.load(io.open(HAR, encoding="utf-8"))
E = d["log"]["entries"]

def find(pred):
    for e in E:
        if pred(e):
            return e
    return None

# 上下文前缀
ctx = None
for e in E:
    m = re.search(r"dap\.[^/]+/([a-z]+)/", e["request"]["url"])
    if m:
        ctx = m.group(1); break

print("HAR:", os.path.basename(HAR))
print("请求数:", len(E), " 上下文:", ctx, " 标签:", TAG)

# ① 数据集列表
e = find(lambda x: re.search(r"/decision/v10/dataset(\?|$)", x["request"]["url"])
         and x["request"]["method"] == "GET")
if not e:
    print("✗ 未找到 /v10/dataset"); sys.exit(1)
body = e["response"]["content"].get("text", "")
j = json.loads(body)
print("数据集: %d 个  响应 %d 字节" % (len(j.get("data") or []), len(body)))
fp_ds = os.path.join(ROOT, "tools", "_dataset_list_%s.json" % TAG.lower())
io.open(fp_ds, "w", encoding="utf-8").write(body)

# ② 连接列表
e2 = find(lambda x: "/v10/config/connection/list" in x["request"]["url"])
fp_conn = ""
if e2:
    cb = e2["response"]["content"].get("text", "")
    cj = json.loads(cb)
    print("连接: %d 个  响应 %d 字节" % (len(cj.get("data") or []), len(cb)))
    fp_conn = os.path.join(ROOT, "tools", "_connections_%s.json" % TAG.lower())
    io.open(fp_conn, "w", encoding="utf-8").write(cb)

# ③ 解密配置（首页 HTML 的 Dec.system）
h = E[0]["response"]["content"].get("text", "")
cfg = {}
for kw in ("decryptionKey", "decryptionType", "transmissionEncryption",
           "encryptionType", "encryptionKey"):
    m = re.search(r'\\?"%s\\?"\s*:\s*\\?("([^"]*)"|\d+)' % kw, h)
    if m:
        cfg[kw] = m.group(2) if m.group(2) is not None else int(m.group(1))
print("\n解密配置:", json.dumps(cfg, ensure_ascii=False))

key = cfg.get("decryptionKey", "")
print("密钥:", repr(key), "长度", len(key) if key else 0)
print("算法判定: transmissionEncryption=%s → %s" % (
    cfg.get("transmissionEncryption"),
    {2: "AES", 3: "SM4", 1: "SM2", 0: "RSA"}.get(cfg.get("transmissionEncryption"), "?")))

io.open(os.path.join(ROOT, "tools", "_decrypt_cfg_%s.json" % TAG.lower()), "w",
        encoding="utf-8").write(json.dumps({"har": HAR, "context": ctx, "config": cfg},
                                           ensure_ascii=False, indent=2))
print("\n已写出: %s" % fp_ds)
if fp_conn:
    print("已写出: %s" % fp_conn)
print("密钥写入: tools/_decrypt_cfg_%s.json" % TAG.lower())
