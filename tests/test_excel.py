"""Excel checks use synthetic workbooks only; no user templates are opened."""
import copy
import datetime as dt
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

import test_support  # isolated default application state
import fineops_runtime as runtime
import weekly_load_report as report


def make_template(path, offset=0):
    wb = Workbook()
    ws = wb.active
    ws.title = report.SHEET
    ws.merge_cells(start_row=2 + offset, start_column=1, end_row=2 + offset, end_column=14)
    ws.merge_cells(start_row=12 + offset, start_column=1, end_row=12 + offset, end_column=9)
    ws.cell(2 + offset, 1, '服务器小结')
    ws.cell(12 + offset, 1, '应用小结')
    headers = ['CPU 预警 平均 >70% & 峰值 >80%', 'CPU 扩容 平均 >80% & 峰值 >90%',
               '内存预警 平均 >80% & 峰值 >85%', '内存扩容 平均 >85% & 峰值 >90%',
               '磁盘预警 >80%', '磁盘扩容 >85%', 'Inode 预警 >70%', 'Inode 扩容 >80%']
    for c, value in enumerate(headers, 7):
        ws.cell(3 + offset, c, value)
    for r, ip in enumerate(report.SERVER_ENV, 4 + offset):
        ws.cell(r, 1, ip)
        for c in range(2, 15):
            ws.cell(r, c, 999 if c < 7 else '是')
    for r, entry in enumerate(report.APP_METRICS, 14 + offset):
        ws.cell(r, 1, entry[0])
        note = '>7s预警\n>10s扩容' if entry[2] == 'gc' else '>70%预警\n>80%扩容'
        ws.cell(r, 5, note)
        ws.cell(r, 9, note)
        for c in (2, 3, 4, 6, 7, 8):
            ws.cell(r, c, 999 if c in (2, 6) else '是')
    ws['B4'].font = Font(name='Microsoft YaHei', size=12, bold=True, color='112233')
    ws['B4'].alignment = Alignment(horizontal='center')
    ws['B4'].border = Border(bottom=Side(style='thin', color='445566'))
    ws['G4'].fill = PatternFill('solid', fgColor='FFDDFFDD')
    ws['B14'].number_format = '0.00%'
    ws.column_dimensions['B'].width = 23
    ws.row_dimensions[4].height = 31
    ws.freeze_panes = 'B4'
    other = wb.create_sheet('保留公式')
    other['A1'] = '=SUM(1,2)'
    other.merge_cells('C1:E1')
    other['C1'] = '结构保留'
    wb.save(path)
    wb.close()


def fixture_data():
    return {'servers': {ip: {key: {'peak': 0, 'avg': 0} for key in ('cpu', 'mem', 'disk', 'inode')}
                        for ip in report.SERVER_ENV},
            'apps': {env: {entry[0]: {'peak': 0, 'kind': entry[2]} for entry in report.APP_METRICS}
                     for env in ('BI', 'FR')}}


class ExcelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.src = self.directory / 'template.xlsx'
        self.out = self.directory / 'report.xlsx'
        make_template(self.src)
        self.data = fixture_data()

    def tearDown(self):
        self.tmp.cleanup()

    def test_row_location_follows_labels_after_inserted_rows(self):
        make_template(self.src, offset=5)
        self.data['servers']['10.136.13.183']['cpu'] = {'peak': 83.27, 'avg': 71}
        preview = report.preview_report(str(self.src), self.data)
        row = next(r for r in preview['rows'] if r['target'] == '10.136.13.183' and r['metric'] == 'CPU')
        self.assertEqual(row['cell'], 'B9')
        self.assertEqual(row['warn_cell'], 'G9')
        self.assertEqual(row['warn'], '是')
        report.fill(str(self.src), str(self.out), self.data)
        wb = load_workbook(self.out)
        self.assertEqual(wb[report.SHEET]['B9'].value, 83.3)
        self.assertEqual(wb[report.SHEET]['G9'].value, '是')
        wb.close()

    def test_missing_and_invalid_values_clear_stale_values_and_are_not_normal(self):
        self.data['servers']['10.136.13.183'] = {}
        self.data['apps']['BI'].pop(report.APP_METRICS[0][0])
        self.data['apps']['FR'][report.APP_METRICS[0][0]]['peak'] = float('nan')
        preview = report.preview_report(str(self.src), self.data)
        self.assertTrue(any('数据缺失' in warning for warning in preview['warnings']))
        report.fill(str(self.src), str(self.out), self.data)
        wb = load_workbook(self.out)
        ws = wb[report.SHEET]
        self.assertIsNone(ws['B4'].value)
        self.assertEqual(ws['G4'].value, '数据缺失')
        self.assertIsNone(ws['B14'].value)
        self.assertEqual(ws['C14'].value, '数据缺失')
        self.assertIsNone(ws['F14'].value)
        self.assertIn('不能判定', ws['A2'].value)
        self.assertEqual(ws['B5'].value, 0)
        self.assertEqual(ws['G5'].value, '否')
        wb.close()

    def test_boundary_units_and_missing_threshold(self):
        cpu = self.data['servers']['10.136.13.183']['cpu']
        cpu.update(peak=80, avg=70)
        canon = report.APP_METRICS[0][0]
        self.data['apps']['BI'][canon]['peak'] = 0.70
        self.assertEqual(report.judge(0, 0.70), '否')
        self.assertEqual(report.judge(None, 0.70), '数据缺失')
        self.assertEqual(report.judge(0.71, None), '未设置')
        preview = report.preview_report(str(self.src), self.data)
        self.assertEqual(next(r for r in preview['rows'] if r['target'] == '10.136.13.183' and r['metric'] == 'CPU')['warn'], '否')
        self.assertEqual(next(r for r in preview['rows'] if r['target'] == 'BI' and r['metric'] == canon)['warn'], '否')
        cpu.update(peak=80.01, avg=70.01)
        self.data['apps']['BI'][canon]['peak'] = 0.70001
        self.assertEqual(report.preview_report(str(self.src), self.data)['rows'][0]['warn'], '是')
        report.fill(str(self.src), str(self.out), self.data)
        wb = load_workbook(self.out)
        ws = wb[report.SHEET]
        self.assertEqual(ws['B14'].value, 0.7)  # write rounding does not alter the decision basis
        self.assertEqual(ws['C14'].value, '是')
        self.assertEqual(ws['B21'].number_format, '0%')
        self.assertEqual(ws['B24'].value, '0.00s')
        wb.close()

    def test_overview_period_tracks_statistics_dates_after_saving(self):
        overview = load_workbook(self.src)
        overview.create_sheet('周报总览')['A2'] = '报告周期'
        overview['周报总览']['B2'] = '旧报告周期'
        overview.save(self.src)
        overview.close()
        start = dt.datetime(2026, 12, 1, tzinfo=report.REPORT_TZ)
        end = dt.datetime(2026, 12, 4, 23, 59, 59, tzinfo=report.REPORT_TZ)
        self.data['metadata'] = {
            'start': int(report.report_timestamp(start)),
            'end': int(report.report_timestamp(end)),
            'timezone': 'Asia/Shanghai (UTC+08:00)',
        }

        report.fill(str(self.src), str(self.out), self.data)

        result = load_workbook(self.out, read_only=True, data_only=True)
        self.assertEqual(
            result['周报总览']['B2'].value,
            '2026 年 12 月 1 日 - 2026 年 12 月 4 日',
        )
        result.close()

    def test_template_format_formulas_and_structure_survive(self):
        original = load_workbook(self.src)
        expected_style = copy.copy(original[report.SHEET]['B4']._style)
        original.close()
        report.fill(str(self.src), str(self.out), self.data)
        wb = load_workbook(self.out)
        ws = wb[report.SHEET]
        self.assertEqual(ws['B4']._style, expected_style)
        self.assertEqual(ws['G4'].fill.fgColor.rgb, 'FFDDFFDD')
        self.assertEqual(ws.column_dimensions['B'].width, 23)
        self.assertEqual(ws.row_dimensions[4].height, 31)
        self.assertEqual(ws.freeze_panes, 'B4')
        self.assertIn('A2:N2', str(ws.merged_cells))
        self.assertEqual(wb['保留公式']['A1'].value, '=SUM(1,2)')
        self.assertIn('C1:E1', str(wb['保留公式'].merged_cells))
        wb.close()

    def test_embedded_template_image_is_preserved(self):
        import io
        from PIL import Image as PILImage
        from openpyxl.drawing.image import Image
        buffer = io.BytesIO()
        PILImage.new('RGB', (4, 4), '#165dba').save(buffer, format='PNG')
        buffer.seek(0)
        wb = load_workbook(self.src)
        wb['保留公式'].add_image(Image(buffer), 'G2')
        wb.save(self.src); wb.close()
        report.fill(str(self.src), str(self.out), self.data)
        wb = load_workbook(self.out)
        self.assertEqual(len(wb['保留公式']._images), 1)
        self.assertEqual(wb['保留公式']._images[0].width, 4)
        self.assertEqual(wb['保留公式']['A1'].value, '=SUM(1,2)')
        wb.close()

    def test_partial_data_reason_query_and_independent_scale_appear_in_preview(self):
        canon = report.APP_METRICS[0][0]
        self.data['apps']['BI'][canon].update(peak=0.50, status='partial',
                                            reason='历史分析接口超时，仅使用实时留存', query='read-only query')
        self.data['issues'] = ['历史分析部分失败']
        wb = load_workbook(self.src)
        wb[report.SHEET]['E14'] = '>90%预警\n>40%扩容'
        wb.save(self.src)
        wb.close()
        preview = report.preview_report(str(self.src), self.data)
        row = next(r for r in preview['rows'] if r['target'] == 'BI' and r['metric'] == canon)
        self.assertEqual(row['warn'], '否')
        self.assertEqual(row['scale'], '是')
        self.assertEqual(row['query'], 'read-only query')
        self.assertIn('超时', row['reason'])
        self.assertEqual(row['value'], 0.5)
        self.assertIn('不能据此认定整期正常', preview['app_summary'])
        self.assertIn('扩容', preview['app_summary'])
        self.assertTrue(any('历史分析部分失败' in warning for warning in preview['warnings']))

    def test_formula_in_data_target_and_duplicate_labels_fail_preflight(self):
        wb = load_workbook(self.src)
        wb[report.SHEET]['B4'] = '=1+1'
        wb.save(self.src)
        wb.close()
        with self.assertRaisesRegex(ValueError, 'B4.*公式'):
            report.validate_template(str(self.src))
        make_template(self.src)
        wb = load_workbook(self.src)
        wb[report.SHEET]['A5'] = wb[report.SHEET]['A4'].value
        wb.save(self.src)
        wb.close()
        with self.assertRaisesRegex(ValueError, '重复服务器'):
            report.validate_template(str(self.src))

    def test_locked_destination_keeps_existing_file_and_does_not_rename(self):
        self.out.write_bytes(b'old report')
        with mock.patch.object(report.os, 'replace', side_effect=PermissionError('locked')):
            with self.assertRaisesRegex(PermissionError, '关闭 Excel'):
                report.fill(str(self.src), str(self.out), self.data)
        self.assertEqual(self.out.read_bytes(), b'old report')
        self.assertEqual(Path(str(self.out) + '.bak').read_bytes(), b'old report')
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()), ['report.xlsx', 'report.xlsx.bak', 'template.xlsx'])

    def test_existing_output_backup_failure_prevents_replacement(self):
        self.out.write_bytes(b'previous published report')
        with mock.patch.object(report.shutil, 'copy2', side_effect=PermissionError('backup failed')):
            with self.assertRaises(PermissionError):
                report.fill(str(self.src), str(self.out), self.data)
        self.assertEqual(self.out.read_bytes(), b'previous published report')
        self.assertFalse(any(p.name.startswith('.fineops') for p in self.directory.iterdir()))

    def test_serialization_failure_keeps_existing_file(self):
        self.out.write_bytes(b'old report')
        with mock.patch('openpyxl.workbook.workbook.Workbook.save', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(OSError, '保存周报失败'):
                report.fill(str(self.src), str(self.out), self.data)
        self.assertEqual(self.out.read_bytes(), b'old report')
        self.assertFalse(any(p.name.startswith('.fineops') for p in self.directory.iterdir()))

    def test_template_aliases_are_rejected_before_write(self):
        original = self.src.read_bytes()
        os.link(self.src, self.out)
        paths = [self.src, self.out, self.directory / '..' / self.directory.name / self.src.name]
        if os.name == 'nt':
            paths.append(self.directory / self.src.name.upper())
        with mock.patch.object(report, '_open_report_template') as opened:
            for out in paths:
                with self.subTest(out=out), self.assertRaisesRegex(ValueError, '原模板'):
                    report.fill(self.src, out, self.data)
            opened.assert_not_called()
        self.assertEqual(self.src.read_bytes(), original)
        self.assertFalse(list(self.directory.glob('*.bak')))

    def test_cli_same_template_blocked_before_login_even_with_yes(self):
        with mock.patch.object(report, 'load_config', return_value={}), mock.patch.object(report, 'validate_config'), \
                mock.patch.object(report, 'FineOps') as client, self.assertRaisesRegex(SystemExit, '原模板'):
            report.cli_main(['--src', str(self.src), '--out', str(self.src), '--yes', '--no-gui',
                             '--start', '2026-12-05', '--end', '2026-12-11'])
        client.assert_not_called()

    def test_suggest_output_separates_desktop_template_and_previous_results(self):
        src = self.directory / '2026-W50-周报（12.5-12.11）.xlsx'
        src.write_bytes(self.src.read_bytes())
        start, end = dt.datetime(2026, 12, 5), dt.datetime(2026, 12, 11)
        with mock.patch.object(report, '_desktop', return_value=str(self.directory)):
            self.assertEqual(Path(report.suggest_output(self.src, start, end)), src)
            first = Path(report.suggest_output(src, start, end))
            self.assertEqual(first.stem, src.stem + '-已生成')
            first.write_bytes(b'previous')
            second = Path(report.suggest_output(src, start, end))
            self.assertEqual(second.stem, src.stem + '-已生成-2')
            report.fill(src, second, self.data)
            self.assertEqual(first.read_bytes(), b'previous')
            self.assertEqual(src.read_bytes(), self.src.read_bytes())
            self.assertTrue(second.is_file())

    def test_output_becoming_template_alias_during_save_is_blocked(self):
        wb = mock.Mock()
        wb.save.side_effect = lambda _: os.link(self.src, self.out)
        original = self.src.read_bytes()
        with self.assertRaisesRegex(ValueError, '原模板'):
            report._save(wb, self.src, self.out)
        self.assertEqual(self.src.read_bytes(), original)
        self.assertTrue(os.path.samefile(self.src, self.out))
        self.assertFalse(list(self.directory.glob('.fineops-*')))

    def test_preview_and_dry_run_are_read_only_and_template_change_rejected(self):
        original = self.src.read_bytes()
        preview = report.preview_report(str(self.src), self.data)
        real, thresholds = report.fill(str(self.src), str(self.out), self.data, dry=True)
        self.assertIsNone(real)
        self.assertEqual(thresholds, preview['thresholds'])
        self.assertFalse(self.out.exists())
        self.assertEqual(self.src.read_bytes(), original)
        os.utime(self.src, ns=(1, 1))
        with self.assertRaisesRegex(ValueError, '预览后已被修改'):
            report.fill(str(self.src), str(self.out), self.data, expected_signature=preview['template_signature'])

    def test_same_size_same_timestamp_template_replacement_is_rejected(self):
        import zipfile
        with zipfile.ZipFile(self.src, 'a') as archive:
            archive.comment = b'first'
        signature = report.preview_report(self.src, self.data)['template_signature']
        stat = self.src.stat()
        with zipfile.ZipFile(self.src, 'a') as archive:
            archive.comment = b'other'
        os.utime(self.src, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual([self.src.stat().st_size, self.src.stat().st_mtime_ns], signature[:2])
        with self.assertRaisesRegex(ValueError, '预览后已被修改'):
            report.fill(self.src, self.out, self.data, expected_signature=signature)
        self.assertFalse(self.out.exists())

    def test_cancelled_report_does_not_create_output(self):
        event = threading.Event()
        event.set()
        with self.assertRaises(runtime.TaskCancelled):
            with runtime.cancellation(event):
                report.fill(str(self.src), str(self.out), self.data)
        self.assertFalse(self.out.exists())

    def test_cross_year_period_timezone_and_invalid_ranges(self):
        start, end = report.parse_week('2026-W1-周报（12.29-1.4）.xlsx', None, None)
        self.assertEqual(start.date(), dt.date(2025, 12, 29))
        self.assertEqual(end.date(), dt.date(2026, 1, 4))
        self.assertEqual(start.utcoffset(), dt.timedelta(hours=8))
        self.assertEqual(end.hour, 23)
        with self.assertRaisesRegex(ValueError, '不能晚于'):
            report.parse_week('', '2026-12-12', '2026-12-11')
        with self.assertRaisesRegex(ValueError, '同时填写'):
            report.parse_week('', '2026-12-12', None)
        with self.assertRaisesRegex(ValueError, '不一致'):
            report.parse_week('2026-W1-周报（9.1-9.7）.xlsx', None, None)


if __name__ == '__main__':
    unittest.main()
