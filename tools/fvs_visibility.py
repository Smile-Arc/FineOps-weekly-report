# -*- coding: utf-8 -*-
"""定位引用失效模板的组件，并判定其可见性（含父级链路）"""
import io, os, json, sys

DIR = sys.argv[1] if len(sys.argv) > 1 else \
    r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\parsed\fvs_crawl\11_区域穿透.fvs"
TARGET = sys.argv[2] if len(sys.argv) > 2 else "区域穿透_人员战力评定规则"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_visibility.txt"
L = []
def log(s=""):
    print(s); L.append(str(s)); io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

store = os.path.join(DIR, "store.json")
log("=" * 96)
log("定位组件并判定可见性")
log("目标引用: %s" % TARGET)
log("源目录  : %s" % DIR)
log("=" * 96)

raw = io.open(store, encoding="utf-8", errors="replace").read()
log("store.json: %d 字节" % len(raw.encode("utf-8")))
data = json.loads(raw)

# 递归收集：所有对象 + 父链
hits = []
def walk(node, path="", ancestors=None):
    ancestors = ancestors or []
    if isinstance(node, dict):
        blob = json.dumps(node, ensure_ascii=False)
        if TARGET in blob and "widgets" not in node:
            hits.append((node, path, ancestors))
        for k, v in node.items():
            walk(v, path + "/" + str(k), ancestors + [node] if isinstance(v, (dict, list)) else ancestors)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, path + "[%d]" % i, ancestors)

walk(data)
log("\n命中对象数: %d" % len(hits))

VIS_KEYS = ["visible", "hidden", "display", "isPreviewHidden", "isHide", "show",
            "opacity", "enable", "disabled", "conditionalDisplay", "condition",
            "linkage", "hide", "displayRule", "visibleRule"]

for idx, (obj, path, anc) in enumerate(hits, 1):
    log("\n" + "-" * 96)
    log("[命中 %d] JSON 路径: %s" % (idx, path[:140]))
    log("  关键字段:")
    for k in ("type", "widgetType", "name", "id", "parent", "version"):
        if k in obj:
            log("    %-16s = %r" % (k, obj[k]))
    # 可见性相关字段（本层）
    log("  可见性相关字段（本层）:")
    found = False
    for k, v in obj.items():
        if any(vk.lower() in k.lower() for vk in VIS_KEYS):
            found = True
            log("    %-22s = %r" % (k, v))
    if not found:
        log("    （本层无显式可见性字段）")
    # states / props 摘要
    st = obj.get("states")
    if isinstance(st, dict):
        log("  states: width=%s height=%s matrix=%s" % (
            st.get("width"), st.get("height"), st.get("matrix")))
        m = st.get("matrix")
        if isinstance(m, list) and len(m) == 6:
            sx, sy = m[0], m[3]
            log("    → 缩放 sx=%s sy=%s %s" % (sx, sy,
                "（宽或高为 0 → 视觉不可见）" if (not sx or not sy) else ""))
    pr = obj.get("props")
    if isinstance(pr, dict):
        pv = {k: v for k, v in pr.items()
              if any(vk in k.lower() for vk in ("visible", "hidden", "display", "show"))}
        if pv:
            log("  props 可见性: %s" % json.dumps(pv, ensure_ascii=False)[:200])
    # 该对象里 hyperlink 的细节
    log("  超链接细节:")
    def find_links(n, p=""):
        if isinstance(n, dict):
            if n.get("pathType") == "template" and TARGET in str(n.get("value", "")):
                log("    url = %s" % json.dumps(n, ensure_ascii=False)[:220])
            for k, v in n.items():
                find_links(v, p + "/" + str(k))
        elif isinstance(n, list):
            for i, v in enumerate(n):
                find_links(v, p + "[%d]" % i)
    find_links(obj)

    # 父链可见性
    log("  父链可见性: %d 层" % len(anc))
    vis_issue = []
    for i, a in enumerate(anc):
        if not isinstance(a, dict):
            continue
        info = []
        for k in ("type", "name", "id"):
            if k in a:
                info.append("%s=%s" % (k, str(a[k])[:28]))
        flags = {}
        for k, v in a.items():
            if any(vk in k.lower() for vk in ("visible", "hidden", "display", "ishide")):
                flags[k] = v
        stt = a.get("states") if isinstance(a.get("states"), dict) else {}
        m = stt.get("matrix")
        if isinstance(m, list) and len(m) == 6 and (not m[0] or not m[3]):
            flags["matrix缩放"] = m
        log("    L%d %s%s" % (i, " ".join(info), ("  可见性=" + json.dumps(flags, ensure_ascii=False)) if flags else ""))
        for k, v in flags.items():
            # isPreviewHidden=False / visible=True 表示"可见"，不能当成隐藏
            kl = k.lower()
            if kl in ("ispreviewhidden", "hidden", "hide"):
                if v is True:
                    vis_issue.append((i, k, v))
            elif kl in ("visible", "show"):
                if v is False:
                    vis_issue.append((i, k, v))
            elif kl == "display" and v == "none":
                vis_issue.append((i, k, v))

    log("  ── 判定: %s" % ("⚠ 父链/本层存在隐藏标记 " + str(vis_issue) if vis_issue
                            else "未发现隐藏标记（结构上可见）"))
