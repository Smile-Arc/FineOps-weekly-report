# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files
root = Path(SPECPATH).parent
a = Analysis([str(root / 'weekly_load_report.py')], pathex=[str(root)],
    binaries=[], datas=[(str(root / 'assets' / name), 'assets') for name in ('fineops.ico', 'fineops.png')] + collect_data_files('customtkinter'),
    hiddenimports=['fineops_gui', 'fineops_runtime', 'fineops_demo', 'fineops_views', 'fineops_ui', 'fineops_dialogs', 'fineops_messages',
        'apscheduler.events', 'apscheduler.jobstores.sqlalchemy', 'apscheduler.executors.pool',
        'apscheduler.triggers.cron', 'apscheduler.triggers.date', 'apscheduler.triggers.interval',
        'apscheduler.triggers.combining', 'croniter', 'sqlalchemy.dialects.sqlite.pysqlite',
        'sqlalchemy.pool', 'sqlalchemy.sql.default_comparator', 'greenlet', 'dateutil', 'tzlocal'],
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['pytest', 'playwright', 'requests'], noarchive=False, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
    name='FineOps周报助手', icon=str(root / 'assets' / 'fineops.ico'),
    version=str(root / 'build' / 'version_info.txt'),
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, disable_windowed_traceback=False)
cli = EXE(pyz, a.scripts, a.binaries, a.datas, [],
    name='FineOpsCLI', icon=str(root / 'assets' / 'fineops.ico'),
    version=str(root / 'build' / 'version_info.txt'),
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=True, disable_windowed_traceback=False)
