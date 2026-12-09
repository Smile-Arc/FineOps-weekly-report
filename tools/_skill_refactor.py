# -*- coding: utf-8 -*-
"""技能脚本改造 v2（按实际文件内容锚定）"""
import io, os

SK = r"C:\Users\Smile_Arc\.workbuddy\skills\fineops-template-lineage"

# ---------- fvs_lib.py ----------
p = os.path.join(SK, "scripts", "fvs_lib.py")
s = io.open(p, encoding="utf-8").read()
anchor = 'HOST_DEFAULT = "http://10.0.0.10"'
add = '''# 凭据可由 ../config/credentials.json 覆盖（技能目录结构下自动生效）
_cfgp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     os.pardir, "config", "credentials.json")
if os.path.exists(_cfgp):
    try:
        _c = json.load(io.open(_cfgp, encoding="utf-8")).get("fineops", {})
        HOST_DEFAULT = _c.get("host", HOST_DEFAULT)
        USER_DEFAULT = _c.get("user", USER_DEFAULT)
        PWD_DEFAULT = _c.get("password", PWD_DEFAULT)
    except Exception:
        pass
'''
assert anchor in s, "fvs_lib anchor 缺失"
s = s.replace(anchor, add + anchor, 1)
io.open(p, "w", encoding="utf-8").write(s)
print("fvs_lib.py 已接入配置")

# ---------- lineage_pipeline.py ----------
p2 = os.path.join(SK, "scripts", "lineage_pipeline.py")
s2 = io.open(p2, encoding="utf-8").read()
old = '''ROOT = r"C:\\Users\\Smile_Arc\\WorkBuddy\\2026-09-13-16-39-01"
DAP = "https://dap.dfpv.com.cn"
OPS_BASE = "http://10.0.0.10"
OPS_USER, OPS_PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
BI_USER, BI_PWD = "admin", "mj%&4S%#"
FR_USER, FR_PWD = "admin", "bwRB^UG3"'''
new = '''ROOT = os.getcwd()          # 产物输出到当前工作目录 output/
_cfgp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     os.pardir, "config", "credentials.json")
CFG = json.load(io.open(_cfgp, encoding="utf-8")) if os.path.exists(_cfgp) else {}
_fo = CFG.get("fineops", {})
DAP = (_fo.get("host") or "https://dap.dfpv.com.cn").rstrip("/")
OPS_BASE = DAP
OPS_USER, OPS_PWD = _fo.get("user", "admin"), _fo.get("password", "")
BI_USER = CFG.get("bi", {}).get("user", "admin")
BI_PWD = CFG.get("bi", {}).get("password", "")
FR_USER = CFG.get("fr", {}).get("user", "admin")
FR_PWD = CFG.get("fr", {}).get("password", "")'''
assert old in s2, "pipeline 常量块未匹配"
s2 = s2.replace(old, new)

old2 = '''        self.ctx = "/finebi/decision" if cluster == "BI" else "/finereport/decision"
        self.user, self.pwd = ((BI_USER, BI_PWD) if cluster == "BI" else (FR_USER, FR_PWD))'''
new2 = '''        _cc = CFG.get(cluster.lower(), {})
        self.ctx = _cc.get("ctx", "/finebi/decision" if cluster == "BI" else "/finereport/decision")
        self.app_base = _cc.get("app_base", DAP)
        self.user = _cc.get("user", BI_USER if cluster == "BI" else FR_USER)
        self.pwd = _cc.get("password", BI_PWD if cluster == "BI" else FR_PWD)'''
assert old2 in s2, "AppSession ctx 块未匹配"
s2 = s2.replace(old2, new2)
s2 = s2.replace("DAP + self.ctx", "self.app_base + self.ctx")
s2 = s2.replace('"Referer": DAP + self.ctx', '"Referer": self.app_base + self.ctx')
io.open(p2, "w", encoding="utf-8").write(s2)
print("lineage_pipeline.py 已接入配置（ROOT=当前目录）")

# ---------- 语法检查 ----------
import py_compile
for f in os.listdir(os.path.join(SK, "scripts")):
    if f.endswith(".py"):
        py_compile.compile(os.path.join(SK, "scripts", f), doraise=True)
        print("✓", f)
