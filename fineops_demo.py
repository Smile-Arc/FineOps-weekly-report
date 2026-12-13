"""Synthetic demo fixture, visibly distinct from production data."""
import datetime as dt
from pathlib import Path
from fineops_runtime import data_dir


def prepare_demo(core):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    directory = Path(data_dir())
    if not core.DEMO_MODE:
        directory = directory / "demo"
        directory.mkdir(exist_ok=True)
    path = directory / "演示模板_合成数据.xlsx"
    wb = Workbook(); ws = wb.active; ws.title = core.SHEET
    ws.merge_cells("A1:N1"); ws["A1"] = "FineOps 演示模板 · 所有指标为合成数据"
    ws.merge_cells("A2:N2"); ws["A2"] = "服务器小结"
    headers = ['CPU 预警 平均 >70% & 峰值 >80%', 'CPU 扩容 平均 >80% & 峰值 >90%',
               '内存预警 平均 >80% & 峰值 >85%', '内存扩容 平均 >85% & 峰值 >90%',
               '磁盘预警 >80%', '磁盘扩容 >85%', 'Inode 预警 >70%', 'Inode 扩容 >80%']
    for col, value in enumerate(headers, 7): ws.cell(3, col, value)
    for row, ip in enumerate(core.SERVER_ENV, 4): ws.cell(row, 1, ip)
    ws.merge_cells("A12:I12"); ws["A12"] = "应用小结"
    for row, entry in enumerate(core.APP_METRICS, 14):
        ws.cell(row, 1, entry[0])
        note = '>7s预警\n>10s扩容' if entry[2] == 'gc' else '>70%预警\n>80%扩容'
        ws.cell(row, 5, note); ws.cell(row, 9, note)
        for col in (2, 6): ws.cell(row, col).number_format = '0.00%'
    ws.column_dimensions['A'].width = 32
    for row in ws:
        for cell in row:
            cell.font = Font(name='Microsoft YaHei', size=10)
            cell.alignment = Alignment(wrap_text=True)
    wb.save(path); wb.close()
    data = {'servers': {}, 'apps': {'BI': {}, 'FR': {}}, 'issues': ['演示：FR 的一项指标模拟请求失败'],
            'metadata': {'timezone': 'Asia/Shanghai', 'demo': True}}
    for i, ip in enumerate(core.SERVER_ENV):
        data['servers'][ip] = {key: {'peak': 35+i*8, 'avg': 25+i*8, 'status':'ok', 'source':'演示 / 合成 Prometheus', 'reason':''}
                               for key in ('cpu','mem','disk','inode')}
    for env in ('BI','FR'):
        for i, entry in enumerate(core.APP_METRICS):
            data['apps'][env][entry[0]] = {'peak': 8.2 if entry[2]=='gc' else (0 if i==2 else .4+i*.04),
                'kind':entry[2], 'status':'ok','source':'演示 / 合成指标','reason':''}
    failed = data['apps']['FR'][core.APP_METRICS[0][0]]
    failed.update(peak=None,status='error',reason='模拟 HTTP 503：该接口暂时不可用')
    return str(path), data
