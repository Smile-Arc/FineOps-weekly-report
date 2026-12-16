"""Real Tk windows with isolated synthetic workbooks; never call live services."""
import copy
import gc
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

from openpyxl import load_workbook

import test_support  # isolated default application state
import fineops_gui as gui
import fineops_runtime as runtime
import weekly_load_report as core


EVIDENCE = {'kind': 'real Tk widget/layout and task integration',
            'scope': 'Tk/CTk scaling values are application typography/layout scaling; Windows system DPI was not changed',
            'fixtures': 'isolated temporary directory; synthetic demo workbook and metrics; network disabled',
            'layouts': [], 'tasks': []}


class GuiTests(unittest.TestCase):
    def setUp(self):
        # Repeated Tk interpreters leave image cycles; collect them on the UI thread,
        # never incidentally during a background workbook task.
        gc.collect()
        gc.disable()
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.patches = []
        for patcher in (
            mock.patch.object(gui.ctk.ScalingTracker, 'deactivate_automatic_dpi_awareness', True),
            mock.patch.dict(os.environ, {'FINEOPS_DATA_DIR': str(self.directory)}),
            mock.patch.object(core, 'load_config', side_effect=lambda: copy.deepcopy(core.DEFAULT_CONFIG)),
            mock.patch.object(core, 'load_tasks', return_value=[]),
            mock.patch.object(core, 'LOG_FILE', str(self.directory / 'run.log')),
            mock.patch.object(core, 'THRESH_FILE', str(self.directory / 'thresholds.json')),
            mock.patch.object(core, 'CONFIG_FILE', str(self.directory / 'config.json')),
            mock.patch.object(core, 'FineOps', side_effect=AssertionError('GUI tests must not access real FineOps')),
            mock.patch.object(core, 'log'),
            mock.patch.object(gui.messagebox, 'showinfo'),
            mock.patch.object(gui.messagebox, 'showwarning'),
            mock.patch.object(gui.messagebox, 'showerror'),
            mock.patch.object(gui.messagebox, 'askyesno', return_value=True),
        ):
            patcher.start()
            self.patches.append(patcher)
        self.app = None

    def tearDown(self):
        if self.app:
            if self.app.controller.busy:
                self.app.controller.cancel()
                self.pump(lambda: not self.app.controller.busy)
            try:
                for token in self.app.tk.splitlist(self.app.tk.call('after', 'info')):
                    self.app.after_cancel(token)
                self.app.destroy()
            except tk.TclError:
                pass
        for patcher in reversed(self.patches):
            patcher.stop()
        self.temp.cleanup()
        gc.collect()
        gc.enable()

    @classmethod
    def tearDownClass(cls):
        default = Path(__file__).resolve().parents[1] / 'test-results'
        path = Path(os.environ.get('FINEOPS_TEST_RESULTS', default)) / 'gui-layout.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(EVIDENCE, ensure_ascii=False, indent=2), encoding='utf-8')

    def create(self, factor=1):
        gui.ctk.set_widget_scaling(factor)
        gui.ctk.set_window_scaling(1)
        style = gui.App._style
        def scaled_style(app):
            app.tk.call('tk', 'scaling', (96 / 72) * factor)
            style(app)
        with mock.patch.object(gui.App, '_style', scaled_style):
            self.app = gui.App(core, demo=True)
        self.app.update()
        return self.app

    def pump(self, condition, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update()
            if condition():
                return
            time.sleep(.01)
        self.fail('Tk task did not reach expected state before timeout')

    def bounds(self, widget):
        self.app.update_idletasks()
        return {'x': widget.winfo_rootx() - self.app.winfo_rootx(),
                'y': widget.winfo_rooty() - self.app.winfo_rooty(),
                'width': widget.winfo_width(), 'height': widget.winfo_height(),
                'mapped': bool(widget.winfo_ismapped())}

    def assert_visible(self, widget):
        box = self.bounds(widget)
        self.assertTrue(box['mapped'],msg=(f"widget is not mapped: {widget} type={type(widget).__name__} text={getattr(widget,'_text','')} "
            f"parent={widget.master} parent_bounds={self.bounds(widget.master)} manager={widget.winfo_manager()} bounds={box}"))
        self.assertGreater(box['width'], 1)
        self.assertGreater(box['height'], 1)
        self.assertGreaterEqual(box['x'], 0)
        self.assertGreaterEqual(box['y'], 0)
        self.assertLessEqual(box['x'] + box['width'], self.app.winfo_width())
        self.assertLessEqual(box['y'] + box['height'], self.app.winfo_height())
        return box

    def test_layout_100_percent_800_600(self):
        self.check_layout(1, 800, 600)

    def test_layout_125_percent_1000_700(self):
        self.check_layout(1.25, 1000, 700)

    def test_layout_150_percent_1200_800(self):
        self.check_layout(1.5, 1200, 800)

    def check_layout(self, factor, width, height):
        app = self.create(factor)
        app.geometry(f'{width}x{height}+20+20')
        app.update()
        result = {'requested': [width, height], 'actual': [app.winfo_width(), app.winfo_height()],
                  'tk_scaling': float(app.tk.call('tk', 'scaling')), 'factor': factor, 'pages': []}
        EVIDENCE['layouts'].append(result)
        self.assertEqual(result['actual'], [width, height])
        for index in range(app.tabs.index('end')):
            app.tabs.select(index)
            app.update()
            page = {'index': index, 'cancel': self.assert_visible(app.cancel_button),
                    'retry': self.assert_visible(app.retry_button),
                    'status': self.assert_visible(app.status_label)}
            if index == 1:
                page['generate'] = self.assert_visible(app.generate_button)
                page['empty'] = self.assert_visible(app.empty_action)
                self.assertFalse(app.tree.winfo_ismapped())
                app.preview = {'rows': [{'metric': 'CPU'}, {'metric': '内存'}]}
                app.render_results(); app.update()
                self.assertFalse(app.result_empty.winfo_ismapped())
                page['results_table'] = self.assert_visible(app.tree)
                page['details'] = self.assert_visible(app.detail_button)
                # At least two complete rows, headings and the scrollbar fit.
                row_height = int(gui.ttk.Style(app).lookup('Treeview', 'rowheight'))
                self.assertGreaterEqual(page['results_table']['height'], 2 * row_height + round(30 * factor))
            if index == 0:
                canvas = app.report_tab.canvas
                controls = [*(field.entry for field in app.report_fields.values()),
                            *app.period_buttons, app.threshold_check, app.threshold_button, app.daily_button, app.schedule_button]
                page['report_controls'] = [self.assert_visible(widget) for widget in controls]
                for widget in controls:
                    self.assertGreaterEqual(widget.winfo_rooty(), canvas.winfo_rooty())
                    self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                         canvas.winfo_rooty() + canvas.winfo_height())
                for key in ('start', 'end'):
                    entry=app.report_fields[key].entry
                    self.assertGreaterEqual(entry.winfo_width(), round(90 * factor),
                        msg=f"{key} entry={self.bounds(entry)} dates={self.bounds(entry.master.master)} card={self.bounds(app.report_form)}")
                fields=app.report_fields
                self.assertEqual(fields['src'].entry.winfo_rootx(), fields['start'].entry.winfo_rootx())
                self.assertEqual(fields['src'].entry.winfo_rootx(), fields['out'].entry.winfo_rootx())
                right_edges=[]
                for key, field in fields.items():
                    self.assertEqual(field.browse_button.winfo_height(), field.entry.winfo_height())
                    self.assertEqual(field.browse_button.winfo_rooty(), field.entry.winfo_rooty())
                    self.assertEqual(field.browse_button.winfo_width(), fields['src'].browse_button.winfo_width())
                    if key != 'start':
                        right_edges.append(field.browse_button.winfo_rootx()+field.browse_button.winfo_width())
                self.assertEqual(len(set(right_edges)), 1)
                self.assertEqual(app.preflight_button.winfo_rooty(), app.collect_button.winfo_rooty())
                self.assertEqual(app.preflight_button.winfo_height(), app.collect_button.winfo_height())
                page['report_scroll'] = canvas.yview()
                history=app.daily_history_tree
                history_top,history_bottom=history.winfo_rooty(),history.winfo_rooty()+history.winfo_height()
                canvas_top,canvas_bottom=canvas.winfo_rooty(),canvas.winfo_rooty()+canvas.winfo_height()
                self.assertTrue(history.winfo_ismapped())
                if min(history_bottom,canvas_bottom)-max(history_top,canvas_top)<=0:
                    self.assertLess(canvas.yview()[1],1)
                    self.assertTrue(app.report_tab.vertical_scrollbar.winfo_ismapped())
                    canvas.yview_moveto(1); app.update()
                    history_top,history_bottom=history.winfo_rooty(),history.winfo_rooty()+history.winfo_height()
                    canvas_top,canvas_bottom=canvas.winfo_rooty(),canvas.winfo_rooty()+canvas.winfo_height()
                self.assertGreater(min(history_bottom,canvas_bottom)-max(history_top,canvas_top),0,
                                   msg='scrollable history viewport must intersect the visible report area')
                self.assertLess(history.yview()[1],1,
                                msg='synthetic demo history should be independently scrollable')
                self.assertLessEqual(app.report_tab.actions.winfo_rooty()+app.report_tab.actions.winfo_height(),
                                     app.report_tab.winfo_rooty()+app.report_tab.winfo_height())
                page['history_bounds']=self.bounds(app.daily_history_card)
                self.assertGreater(app.daily_history_tree.winfo_height(),1)
                self.assertLessEqual(app.report_tab.actions.winfo_rooty()+app.report_tab.actions.winfo_height(),
                                     app.report_tab.winfo_rooty()+app.report_tab.winfo_height())
                page['report_layout']='single-column'
                page['form_bounds']=self.bounds(app.report_form)
                page['daily_bounds']=self.bounds(app.daily_frame)
                form_right=app.report_form.winfo_rootx()+app.report_form.winfo_width()
                for key in ('src','start','end','out'):
                    field=app.report_fields[key]
                    self.assertLessEqual(field.browse_button.winfo_rootx()+field.browse_button.winfo_width(),form_right-8,
                        msg=f"{key} chooser extends beyond the full-width report card")
                self.assertEqual(app.report_fields['start'].entry.winfo_rooty(),app.report_fields['end'].entry.winfo_rooty(),
                    msg='date range fields must stay on one row')
                self.assertTrue(all(button.winfo_ismapped() for button in app.period_buttons),
                    msg='all date range shortcuts must remain visible at this width')
            result['pages'].append(page)
        app.tabs.select(app.settings_tab)
        app.update()
        canvas = next(child for child in app.settings_tab.winfo_children() if isinstance(child, tk.Canvas))
        canvas.yview_moveto(0)
        app.update()
        top = canvas.yview()
        canvas.yview_moveto(1)
        app.update()
        bottom = canvas.yview()
        self.assertGreater(bottom[0], top[0])
        self.assertAlmostEqual(bottom[1], 1, places=4)
        page_body = app.settings_tab.body
        self.assertLessEqual(page_body.winfo_width(), canvas.winfo_width() + 1)
        result['settings_scroll'] = {'top': top, 'bottom': bottom,
                                     'canvas_width': canvas.winfo_width(), 'body_width': page_body.winfo_width()}
        app.tabs.select(0)
        app.update()
        result['collect_button'] = self.assert_visible(app.collect_button)
        for button in app.nav_buttons:
            self.assert_visible(button)

    def test_all_tables_align_heading_and_data_and_hide_unused_horizontal_bar(self):
        app=self.create()
        app.geometry('1120x680+20+20')
        app.update()
        app.preview = {'rows': [{'metric': 'CPU'}]}
        app.render_results()
        app.tasks = [{'id': 'demo', 'name': '测试'}]
        app.refresh_tasks()
        for index,tree in ((1,app.tree),(2,app.task_tree)):
            app.tabs.select(index); app.update()
            for key in tree['columns']:
                expected='e' if key=='value' else 'center' if key in ('status','warn','scale','rows','on') else 'w'
                self.assertEqual(str(tree.heading(key,'anchor')),expected)
                self.assertEqual(str(tree.column(key,'anchor')),expected)
            self.assertFalse(tree.horizontal_scrollbar.winfo_ismapped())
        result_widths=[int(app.tree.column(key,'width')) for key in app.tree['columns']]
        self.assertLessEqual(max(result_widths)-min(result_widths),60)
        self.assertLessEqual(sum(result_widths),app.tree.winfo_width()+4)
        self.assert_visible(app.feishu_preview_button)
        self.assertGreater(app.task_tree.winfo_height(),80)
    def test_homepage_uses_full_width_single_column_without_squeezing_date_range(self):
        app=self.create()
        app.geometry('1120x680+20+20'); app.update()
        for widget in (app.report_form,app.daily_frame,app.collect_button):
            self.assert_visible(widget)
        self.assertFalse(hasattr(app,'report_summary_frame'))
        self.assertEqual(int(app.report_form.grid_info()['column']),0)
        self.assertAlmostEqual(app.report_form.winfo_width(),app.daily_frame.winfo_width(),delta=2)
        dates=app.report_fields
        self.assertEqual(dates['start'].entry.winfo_rooty(),dates['end'].entry.winfo_rooty())
        self.assertLessEqual(dates['start'].browse_button.winfo_rootx()+dates['start'].browse_button.winfo_width(),
                             dates['end'].entry.winfo_rootx())
        self.assertLessEqual(dates['end'].browse_button.winfo_rootx()+dates['end'].browse_button.winfo_width(),
                             app.report_form.winfo_rootx()+app.report_form.winfo_width()-8)
        self.assertLessEqual(app.report_tab.actions.winfo_rooty()+app.report_tab.actions.winfo_height(),
                             app.report_tab.winfo_rooty()+app.report_tab.winfo_height())
        app.geometry('800x600+20+20'); app.update()
        self.assert_visible(app.report_form)
        self.assert_visible(app.daily_frame); self.assert_visible(app.collect_button)
        self.assertEqual(dates['start'].entry.winfo_rooty(),dates['end'].entry.winfo_rooty())
        self.assertLessEqual(app.report_tab.actions.winfo_rooty()+app.report_tab.actions.winfo_height(),
                             app.report_tab.winfo_rooty()+app.report_tab.winfo_height())
        app.collect_report()
        self.pump(lambda:not app.controller.busy)
        self.assertIs(app.tabs.current,app.preview_tab)
        app.tabs.select(0); app.update()
        self.assertEqual(len(app.preview['rows']),50)
        self.assertFalse(hasattr(app,'report_summary_compact'))
        self.assert_visible(app.report_fields['end'].browse_button)
        app.report_tab.canvas.yview_moveto(1); app.update()
        self.assertAlmostEqual(app.report_tab.canvas.yview()[1],1,places=4)
        self.assertGreater(app.daily_history_tree.winfo_height(),1)

    def test_peak_history_is_sorted_scrollable_and_preserves_zero_vs_missing(self):
        app=self.create()
        app.geometry('1120x620+20+20'); app.update()
        history=app.daily_history_tree
        canvas=app.report_tab.canvas
        for iid in history.get_children()[:2]:
            cell=history.bbox(iid)
            self.assertTrue(cell,msg='default window must show history rows, not just headings')
            self.assertLessEqual(history.winfo_rooty()+cell[1]+cell[3],
                                 canvas.winfo_rooty()+canvas.winfo_height())
        self.assertLess(canvas.yview()[1],1)
        app.geometry('800x600+20+20'); app.update()
        app.demo=False
        pressure={}; users={}
        for day in range(1,21):
            key=f'2026-12-{day:02d}'
            pressure[key]={'BI':{'v':0 if day==20 else day,'t':key+'T09:00:00+08:00'}}
            users[key]={'BI':{'v':0 if day==20 else day*2,'t':key+'T09:00:00+08:00'}}
        with mock.patch.object(core,'load_pressure_store',return_value=pressure), \
             mock.patch.object(core,'load_usercnt_store',return_value=users):
            app.refresh_daily_history()
        children=app.daily_history_tree.get_children()
        self.assertEqual(len(children),20)
        self.assertEqual(children[0],'history-2026-12-20')
        self.assertEqual(children[-1],'history-2026-12-01')
        self.assertEqual(app.daily_history_tree.item(children[0],'values'),
                         ('2026-12-20','0%','—','0 人','—','范围待核实'))
        self.assertLess(app.daily_history_tree.yview()[1],1)
        app.daily_history_tree.yview_moveto(1)
        app.update()
        self.assertAlmostEqual(app.daily_history_tree.yview()[1],1,places=3)
        self.assert_visible(app.collect_button)
        self.assertGreaterEqual(app.report_tab.actions.winfo_rooty(),
                                app.report_tab.winfo_rooty()+app.report_tab.winfo_height()-55)

    def test_peak_schedule_dialog_scrolls_and_keeps_apply_visible_at_each_scale(self):
        app=self.create()
        for factor in (1,1.25,1.5):
            gui.ctk.set_widget_scaling(factor);gui.ctk.set_window_scaling(factor)
            dialog=app.show_peak_schedule();app.update()
            dialog.geometry('520x440+20+20');app.update()
            button=dialog.save_button
            self.assertTrue(button.winfo_ismapped())
            self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),dialog.winfo_rooty()+dialog.winfo_height())
            self.assertIn('spec',dialog.schedule_fields)
            self.assertEqual(dialog.schedule_mode.get(),'interval')
            self.assertTrue(dialog.schedule_flags['catch_up'].get())
            dialog.schedule_fields['spec'].set('0');app.update()
            self.assertIn('31536000',dialog.schedule_error.get())
            dialog.destroy();app.update()
        self.assertEqual(app.daily_button.cget('text'),'立即统计')
        self.assertEqual(len(app.settings_cards),3)

    def test_schedule_save_failure_restores_previous_task_and_keeps_window_open(self):
        import fineops_schedule
        app=self.create();app.demo=False
        app.vars['username'].set('synthetic');app.vars['password'].set('synthetic-password')
        app.remember.set(True)
        with (mock.patch.object(core,'enable_autostart',return_value=(True,'registered','task')) as enable,
              mock.patch.object(core,'disable_autostart',return_value=(True,'restored')) as disable,
              mock.patch.object(core,'save_config',return_value=False),
              mock.patch.object(core,'_launch_schedule_daemon')):
            self.assertTrue(app.apply_peak_schedule(fineops_schedule.DEFAULTS,True))
            self.pump(lambda:not app.controller.busy)
            enable.assert_called_once();disable.assert_called_once()
            self.assertFalse(app.cfg['autostart_enabled'])
            self.assertIn('失败',app.status.get())

    def test_settings_sections_keep_unsaved_values_and_save_visible(self):
        app = self.create()
        app.tabs.select(app.settings_tab)
        for geometry in ('1120x680+20+20', '800x600+20+20'):
            app.geometry(geometry)
            for index, title in enumerate(('平台连接', '采集参数', '网络与本机')):
                app.settings_section.set(title)
                app.update()
                cards = app.settings_cards
                self.assertEqual([bool(card.winfo_ismapped()) for card in cards],
                                 [item == index for item in range(len(cards))])
                self.assertLessEqual(cards[index].winfo_width(), app.settings_tab.canvas.winfo_width())
                self.assert_visible(app.save_settings_button)
                if index == 0:
                    app.vars['host'].set('https://synthetic.example.invalid')
                if index == 1:
                    app.vars['cpu_window'].set('10m')
        app.settings_section.set('平台连接')
        app.update()
        self.assertEqual(app.vars['host'].get(), 'https://synthetic.example.invalid')
        self.assertEqual(app.vars['cpu_window'].get(), '10m')

    def test_cron_editor_preserves_other_fields_and_updates_preview(self):
        app = self.create()
        dialog = app.show_peak_schedule()
        try:
            dialog.schedule_mode_display.set('Cron')
            spec = dialog.schedule_fields['spec']
            spec.set('30 9 * * 1-5')
            editor = dialog.cron_editor
            editor.rule.set('指定值')
            editor.field_value.set('15,45')
            editor.apply_field.invoke()
            self.assertEqual(spec.get(), '15,45 30 9 * * 1-5')
            self.assertEqual(len(dialog.schedule_preview.get().splitlines()), 5)
            self.assertTrue(all(line.endswith((':15', ':45')) for line in dialog.schedule_preview.get().splitlines()))
            editor.field_value.set('60')
            editor.apply_field.invoke()
            self.assertEqual(spec.get(), '15,45 30 9 * * 1-5')
            self.assertIn('无效', editor.hint.get())
            editor.field_tab.set('年')
            editor.rule.set('指定值')
            editor.field_value.set('2099')
            editor.apply_field.invoke()
            self.assertEqual(spec.get(), '15,45 30 9 * * 1-5 2099')
            dialog.schedule_mode_display.set('固定间隔')
            self.assertEqual(spec.get(), '3600')
            dialog.schedule_mode_display.set('Cron')
            self.assertEqual(spec.get(), '15,45 30 9 * * 1-5 2099')
        finally:
            dialog.destroy()

    def test_report_scrolls_in_short_window_and_returns_to_single_screen(self):
        app = self.create()
        app.geometry('760x520+20+20')
        app.update()
        canvas = app.report_tab.canvas
        if canvas.yview()[1] < 1:
            self.assertTrue(app.report_tab.natural_height)
            self.assertTrue(app.report_tab.body.winfo_reqheight()>canvas.winfo_height())
        else:
            for widget in (app.report_fields['src'].entry,app.report_fields['out'].entry,app.daily_button):
                self.assert_visible(widget)
        self.assert_visible(app.collect_button)
        canvas.yview_moveto(1)
        app.update()
        self.assertLessEqual(app.daily_button.winfo_rooty() + app.daily_button.winfo_height(),
                             canvas.winfo_rooty() + canvas.winfo_height())
        app.geometry('1000x700+20+20')
        app.update()
        canvas.yview_moveto(0)
        app.update()
        self.assertAlmostEqual(canvas.yview()[0],0,places=3)
        self.assert_visible(app.report_fields['src'].entry)
        self.assert_visible(app.report_fields['out'].entry)
        self.assert_visible(app.collect_button)

    def test_task_editor_minimum_scroll_edit_undo_and_dirty_close(self):
        app = self.create()
        task = dict(name="测试", base_url="https://demo.feishu.cn/base/baseDemo?table=tblDemo&view=vewDemo",
                    schema={"fields": {f"字段{i}": {"type": 1} for i in range(5)}},
                    records=[dict(id="first", name="首行", values={}), dict(id="last", name="末行", values={})])
        for factor in (1, 1.5):
            gui.ctk.set_widget_scaling(factor)
            gui.ctk.set_window_scaling(factor)
            editor = core.TaskEditor(app, task)
            editor.geometry('700x480+10+20'); app.update()
            self.assertFalse(editor.target_panel.winfo_ismapped())
            self.assertTrue(editor.lb.winfo_ismapped())
            editor.lb.selection_clear(0,'end'); editor.lb.selection_set(1); editor.on_pick()
            self.assertEqual(editor.cur,1)
            self.assertEqual(editor._initial,editor._draft())
            editor.add_record()
            editor.del_record()
            editor.undo_button.invoke()
            self.assertEqual(len(editor.records),3)
            editor.del_record()
            editor.f_canvas.yview_moveto(1); app.update()
            entry=editor._rows['字段4']['widgets']['entry']
            self.assertGreaterEqual(entry.winfo_rooty(),editor.f_canvas.winfo_rooty())
            self.assertLessEqual(entry.winfo_rooty()+entry.winfo_height(),editor.save_button.winfo_rooty())
            editor._rows['字段4']['vars']['mode'].set('manual')
            entry.insert(0,'最后一个值')
            self.assertEqual(entry.get(),'最后一个值')
            editor.del_record(); editor.undo_button.invoke()
            self.assertEqual(editor.records[editor.cur]['id'],'last')
            self.assertEqual(entry.get(),'最后一个值')
            with mock.patch.object(gui.messagebox, 'askyesno', return_value=False) as prompt:
                editor._request_close(); prompt.assert_called_once()
            self.assertTrue(editor.winfo_exists())
            editor.save_button.invoke()
            self.assertEqual(editor.result['records'][0]['values']['字段4']['value'],'最后一个值')
            self.assertEqual(task['records'][1]['values'],{})
            gui.ctk.set_window_scaling(1)
            gui.ctk.set_widget_scaling(1)

    def test_threshold_layout_preserves_edited_platform_when_resized(self):
        from fineops_dialogs import show_threshold_editor
        import fineops_thresholds
        app=self.create()
        data=fineops_thresholds.load_editor_data(core,app.vars['src'].get())
        window=show_threshold_editor(app,data)
        name=next(k for k in data['thresholds']['notes'] if 'CodeCache' in k)
        bi,fr=(window.threshold_fields['notes',name,i] for i in range(2))
        original=fr.get('1.0','end-1c')
        bi.insert('end','edited')
        for width,height in ((520,430),(360,300),(900,660)):
            window.geometry(f'{width}x{height}+10+20');app.update()
            self.assertEqual(window.threshold_wide,width==900)
            self.assertEqual(bi.winfo_rooty()==fr.winfo_rooty(),width==900)
            for platform,widget in [('BI',bi),('FR',fr)]:
                title=widget.master.pack_slaves()[0]
                self.assertEqual(title.cget('text'),f'{platform} · {name}')
                self.assertGreaterEqual(title.winfo_width(),title.winfo_reqwidth())
            self.assertTrue(bi.get('1.0','end-1c').endswith('edited'))
            self.assertEqual(fr.get('1.0','end-1c'),original)
        window.destroy()

    def test_empty_filter_compact_columns_and_demo_guards(self):
        app=self.create();app.geometry('760x520+10+20');app.update()
        self.assertIn('部分覆盖',app.history_title.cget('text'))
        self.assertLessEqual(app.history_title.winfo_rooty()+app.history_title.winfo_height(),
                             app.report_tab.canvas.winfo_rooty()+app.report_tab.canvas.winfo_height())
        for tree in (app.daily_history_tree,app.tree):
            if tree is app.tree:
                app.tabs.select(1);app.update()
                self.assert_visible(app.empty_action)
                app.preview={'rows':[{'target':'10.13.16.183','metric':'CPU','warn':'是','scale':'是'}]}
                app.render_results();app.update()
            self.assertLessEqual(sum(int(tree.column(k,'width')) for k in tree['columns']),tree.winfo_width())
        app.result_search.set('不存在的指标');app.update()
        self.assertEqual(app.empty_action.cget('text'),'清除筛选')
        self.assertFalse(app.tree.winfo_ismapped())
        app.empty_action.invoke();app.update()
        self.assertEqual(app.tree.get_children(),('0',))
        app.tabs.select(2);app.update()
        self.assert_visible(app.task_empty)
        self.assertFalse(app.task_tree.winfo_ismapped())
        self.assertTrue(app.daily_button.instate(['disabled']))
        self.assertTrue(app.feishu_preview_button.instate(['disabled']))
        dialog=app.show_peak_schedule();app.update()
        self.assertTrue(dialog.save_button.instate(['disabled']))
        dialog.destroy()

    def test_preview_scope_uses_same_undo_validation_and_blocks_incomplete_rows(self):
        from fineops_dialogs import inspection_scope,inspection_dialog
        app=self.create();app.demo=False
        target=core._feishu_target({'base_url':'https://demo.feishu.cn/base/baseDemo?table=tblDemo&view=vewDemo'})
        row=dict(target=target,task_id='id',record_name='行',record_id='rec1',state='confirmed')
        preview=dict(date='2026-12-13',rows=[row])
        summary,reason=inspection_scope(core,preview,True)
        self.assertFalse(reason);self.assertIn('tblDemo',summary);self.assertIn('撤销 1 条',summary)
        for undo,extra in [(True,{'record_id':''}),(True,{'state':'unknown'}),
                           (False,{'status':'待填报','missing':['峰值']}),(False,{'status':'待核对'}),
                           (False,{'status':'今日已登记'})]:
            preview['rows']=[dict(row,**extra)]
            command=mock.Mock()
            dialog=inspection_dialog(app,preview,command,undo)
            self.assertTrue(dialog.commit_button.instate(['disabled']))
            dialog.commit_button.invoke(); command.assert_not_called();dialog.destroy()
        preview['rows']=[dict(status='待填报',table_id='tblA'),dict(status='今日已登记',table_id='tblB')]
        summary,reason=inspection_scope(core,preview)
        self.assertFalse(reason);self.assertIn('tblA',summary);self.assertNotIn('tblB',summary)
        preview['rows']=[row]
        with mock.patch.object(core,'preview_undo_inspection_web',return_value=preview), \
             mock.patch.object(app,'config_snapshot',return_value={}), \
             mock.patch.object(gui.messagebox,'askyesno',return_value=False) as ask, \
             mock.patch.object(app,'start') as start:
            dialog=app.undo_feishu(); dialog.commit_button.invoke()
            self.assertIn('tblDemo',ask.call_args.args[1]); self.assertIn('撤销 1 条',ask.call_args.args[1])
            start.assert_not_called();dialog.destroy()

    def test_history_time_log_search_and_button_restore(self):
        import fineops_dialogs
        from fineops_ui import PRIMARY
        app=self.create();app.update()
        day=app.daily_history_tree.get_children()[0].removeprefix('history-')
        with mock.patch.object(fineops_dialogs,'show_metric_details') as show:
            fineops_dialogs.show_peak_history_details(app,day,app.history_stores)
            _,text,title=show.call_args.args
            self.assertIn('峰值历史',title);self.assertNotIn(day+'T',text)
            self.assertIn('BI',text);self.assertIn('FR',text)
        app.log_text.configure(state='normal');app.log_text.insert('end','查询样本');app.log_text.configure(state='disabled')
        app.log_filter.set('查询');app.find_log();self.assertTrue(app.log_text.tag_ranges('sel'))
        app.log_filter.set('无此关键字');app.find_log()
        self.assertFalse(app.log_text.tag_ranges('sel'));self.assertIn('未找到',app.log_feedback.get())
        app.start('模拟',lambda:None)
        self.assertNotEqual(app.collect_button.cget('fg_color'),PRIMARY)
        self.assertFalse(app.cancel_button.instate(['disabled']))
        self.pump(lambda:not app.controller.busy)
        self.assertEqual(app.collect_button.cget('fg_color'),PRIMARY)
        self.assertTrue(app.daily_button.instate(['disabled']))

    def test_filters_keep_row_identity_and_details_match_selected_metric(self):
        app = self.create()
        app.collect_report()
        self.pump(lambda: not app.controller.busy)
        rows = app.preview['rows']
        app.result_filter.set('缺失或不完整')
        app.render_results()
        shown = app.tree.get_children()
        self.assertTrue(shown)
        self.assertTrue(all(rows[int(i)]['status'] != 'ok' for i in shown))
        app.tree.selection_set(shown[0])
        app.show_detail()
        self.assertIn(rows[int(shown[0])]['metric'], app.detail_text)
        details = app.open_metric_detail()
        app.update()
        self.assertTrue(details.winfo_ismapped())
        self.assertLessEqual(details.winfo_rooty() + details.winfo_height(), app.winfo_screenheight())
        details.destroy()
        app.result_filter.set('全部指标')
        app.result_search.set('CPU')
        self.assertTrue(app.tree.get_children())
        self.assertTrue(all('CPU' in rows[int(i)]['metric'] for i in app.tree.get_children()))
        app.result_search.set('no-such-synthetic-metric')
        self.assertEqual(app.tree.get_children(), ())
        app.result_search.set('')
        self.assertEqual(len(app.tree.get_children()), len(rows))
        self.assertEqual(app.stat_vars[0].get(), str(len(rows)))

    def test_calendar_and_threshold_dialog_keep_actions_on_screen(self):
        from fineops_dialogs import show_threshold_editor
        import fineops_thresholds
        app = self.create(1.5)
        app.geometry('1200x800+20+20')
        app.update()
        calendar = app.pick_date('start')
        app.update()
        self.assertGreaterEqual(calendar.winfo_rootx(), 0)
        self.assertGreaterEqual(calendar.winfo_rooty(), 0)
        self.assertLessEqual(calendar.winfo_rooty() + calendar.winfo_height(), app.winfo_screenheight())
        calendar.destroy()
        data = fineops_thresholds.load_editor_data(core, app.vars['src'].get())
        window = show_threshold_editor(app, data)
        app.update()
        def buttons(widget):
            for child in widget.winfo_children():
                if isinstance(child, gui.ctk.CTkButton): yield child
                yield from buttons(child)
        save = next(w for w in buttons(window) if w.cget('text') == '保存阈值快照')
        self.assertTrue(save.winfo_ismapped())
        self.assertLessEqual(save.winfo_rooty() + save.winfo_height(), app.winfo_screenheight())
        self.assertGreaterEqual(save.winfo_rootx(), 0)
        save.invoke()
        self.assertTrue(app.saved_thresholds.get())
        self.assertEqual(app.report_args()[5], data["thresholds"])
        self.assertFalse(Path(core.THRESH_FILE).exists())

    def test_feishu_preview_presents_actual_target_values_and_unknown_state(self):
        from fineops_dialogs import inspection_text
        target = 'https://demo.feishu.cn/base/synthetic?table=tblSynthetic'
        preview = {'date': '2026-12-12', 'rows': [{
            'task_name': '巡检', 'record_name': 'BI', 'target': target,
            'table_id': 'tblSynthetic', 'status': '待核对',
            'fields': {'并发': {'kind': 'number', 'value': 0},
                       '调度压力': {'kind': 'number', 'value': .72}}, 'missing': []}]}
        text = inspection_text(preview)
        self.assertIn(target, text)
        self.assertIn('并发：0', text)
        self.assertIn('调度压力：0.72', text)
        self.assertIn('待核对', text)
        undo = {'rows': [{'target': {'url': target}, 'record_id': 'recSynthetic', 'state': 'unknown'}]}
        text = inspection_text(undo, undo=True)
        self.assertIn(target, text)
        self.assertIn('recSynthetic', text)
        self.assertIn('结果待核对', text)

    def test_duplicate_start_cancel_and_main_thread_restore(self):
        app = self.create()
        entered = threading.Event()
        calls = []
        main_thread = threading.get_ident()
        def worker():
            calls.append(threading.get_ident())
            entered.set()
            runtime.interruptible_wait(10)
        self.assertTrue(app.start('隔离取消测试', worker, lambda _: self.fail('cancelled task invoked success')))
        self.assertTrue(entered.wait(2))
        self.assertFalse(app.start('重复任务', lambda: self.fail('duplicate task executed')))
        self.assertTrue(all(widget.instate(['disabled']) for widget in app.actions + app.inputs))
        self.assertFalse(app.cancel_button.instate(['disabled']))
        app.cancel()
        self.pump(lambda: not app.controller.busy)
        self.assertIn('任务已取消', app.status.get())
        self.assertTrue(all(not widget.instate(['disabled']) for widget in app.inputs))
        self.assertTrue(all(not widget.instate(['disabled']) for widget in app.actions if widget not in (app.generate_button, app.reveal_button)))
        self.assertTrue(app.cancel_button.instate(['disabled']))
        self.assertEqual(len(calls), 1)
        self.assertNotEqual(calls[0], main_thread)
        callbacks = []
        self.assertTrue(app.start('正常恢复测试', lambda: 42,
                                  lambda value: callbacks.append((value, threading.get_ident()))))
        self.pump(lambda: not app.controller.busy)
        self.assertEqual(callbacks, [(42, main_thread)])
        EVIDENCE['tasks'].append({'case': 'duplicate/cancel/recovery', 'passed': True,
                                  'work_off_main_thread': True, 'completion_on_main_thread': True})

    def test_failure_recovers_controls_and_enables_explicit_retry(self):
        app = self.create()
        retry = mock.Mock()
        def fail():
            raise TimeoutError('isolated timeout')
        self.assertTrue(app.start('超时测试', fail, retry=retry))
        self.pump(lambda: not app.controller.busy)
        self.assertIn('失败', app.status.get())
        self.assertFalse(app.retry_button.instate(['disabled']))
        self.assertTrue(all(not widget.instate(['disabled']) for widget in app.inputs))
        self.assertTrue(all(not widget.instate(['disabled']) for widget in app.actions if widget not in (app.generate_button, app.reveal_button)))
        gui.messagebox.showerror.assert_called_once()
        app.retry_task()
        retry.assert_called_once()
        EVIDENCE['tasks'].append({'case': 'error/control restoration/retry', 'passed': True})

    def test_close_during_work_cancels_and_waits_before_destroy(self):
        app = self.create()
        entered = threading.Event()
        def work():
            entered.set()
            runtime.interruptible_wait(10)
            self.fail('cancelled close task continued')
        self.assertTrue(app.start('关闭取消测试', work))
        self.assertTrue(entered.wait(2))
        app.close()
        self.assertTrue(app.closing)
        self.assertTrue(app.controller.cancel_event.is_set())
        self.pump(lambda: not app.tk.call('info', 'commands', '.'))
        self.assertFalse(app.controller.thread.is_alive())
        self.app = None
        EVIDENCE['tasks'].append({'case': 'close waits for cancellation before destroying Tk', 'passed': True})

    def test_same_output_rejected_before_collecting(self):
        app = self.create()
        app.vars['out'].set(app.vars['src'].get())
        with self.assertRaisesRegex(ValueError, '原模板'):
            app.collect_report()
        self.assertFalse(app.controller.busy)

    def test_daily_partial_then_retry_success_and_all_failed(self):
        app = self.create()
        app.demo = False
        outcomes = [core.DailyResult({}, ['并发用户/BI: token=synthetic-private']),
                    core.DailyResult({}, []), RuntimeError('全部来源无有效数据')]
        with mock.patch.object(app, 'config_snapshot', return_value={}), mock.patch.object(core, 'FineOps'), \
                mock.patch.object(core, 'collect_daily', side_effect=outcomes), mock.patch.object(app, 'refresh_daily_history') as refresh:
            app.daily()
            self.pump(lambda: not app.controller.busy)
            self.assertIn('部分完成', app.status.get())
            self.assertFalse(app.retry_button.instate(['disabled']))
            warning = gui.messagebox.showwarning.call_args.args[1]
            self.assertIn('并发用户/BI', warning)
            self.assertNotIn('synthetic-private', warning)
            gui.messagebox.showinfo.assert_not_called()
            app.retry_button.invoke()
            self.pump(lambda: not app.controller.busy)
            self.assertIn('所有来源', app.status.get())
            self.assertEqual(refresh.call_count, 2)
            gui.messagebox.showinfo.assert_called_once()
            app.daily()
            self.pump(lambda: not app.controller.busy)
            self.assertIn('失败', app.status.get())
            gui.messagebox.showerror.assert_called_once()
            self.assertEqual(refresh.call_count, 2)

    def test_demo_settings_and_import_leave_normal_state_untouched(self):
        with (mock.patch.dict(os.environ, {"FINOPS_PASSWORD": "synthetic"}),
              mock.patch.object(gui.filedialog, "askopenfilename") as choose,
              mock.patch.object(core, "load_saved_thresholds") as read,
              mock.patch.object(core, "load_feishu_ledger") as ledger):
            app = self.create()
            app.save_settings()
            app.import_config()
            app.undo_feishu()
            self.assertFalse(app.cfg["password"])
            core.load_config.assert_not_called()
            core.load_tasks.assert_not_called()
            choose.assert_not_called()
            ledger.assert_not_called()
            app.saved_thresholds.set(True)
            with self.assertRaisesRegex(ValueError, "阈值"):
                app.report_args()
            read.assert_not_called()
            self.assertFalse(Path(core.CONFIG_FILE).exists())

    def test_preview_generation_same_values_and_duplicate_commit_blocked(self):
        app = self.create()
        app.collect_report()
        self.pump(lambda: not app.controller.busy)
        self.assertIsNotNone(app.preview)
        preview = copy.deepcopy(app.preview)
        self.assertEqual(len(app.tree.get_children()), len(preview['rows']))
        self.assertFalse(Path(app.vars['out'].get()).exists())
        app.generate()
        self.pump(lambda: not app.controller.busy)
        self.assertTrue(Path(app.result_file).is_file())
        self.assertFalse(Path(core.CONFIG_FILE).exists())
        self.assertFalse(Path(core.THRESH_FILE).exists())
        self.assertTrue(Path(app.result_file).parent.samefile(self.directory / "demo"))
        wb = load_workbook(app.result_file)
        ws = wb[core.SHEET]
        for row in preview['rows']:
            self.assertEqual(ws[row['warn_cell']].value, row['warn'])
            self.assertEqual(ws[row['scale_cell']].value, row['scale'])
            for address in row['cell'].split(' / '):
                value = ws[address].value
                expected = row['value']
                if expected is None:
                    self.assertIsNone(value)
                elif row['unit'] == 's':
                    self.assertEqual(value, f'{expected:.2f}s')
                else:
                    self.assertAlmostEqual(value, round(expected, 1 if row['section'] == '服务器' else 4))
        wb.close()
        gui.messagebox.askyesno.assert_called_once()
        with self.assertRaisesRegex(ValueError, '重新采集预览'):
            app.generate()
        self.assertFalse(app.controller.busy)
        EVIDENCE['tasks'].append({'case': 'preview/generate synthetic workbook/duplicate commit',
                                  'passed': True, 'rows_checked': len(preview['rows'])})

    def test_quick_query_without_template_preserves_report(self):
        app = self.create()
        app.geometry("760x520+0+0")
        app.tabs.select(1)
        app.select_results("即时查询")
        panel = app.quick_panel
        src = app.vars["src"].get()
        app.vars["src"].set("")
        panel.cpu.set("30s")
        panel.duration.set("15s")
        panel.run_button.invoke()
        self.pump(lambda: not app.controller.busy)
        self.assertEqual(len(panel.tree.get_children()), 50)
        self.assertIsNone(app.preview)
        core.FineOps.assert_not_called()
        self.assert_visible(panel.run_button)
        self.assert_visible(panel.tree)
        self.assertGreaterEqual(panel.tree.xview()[1], .999)
        panel.filter_button.toggle()
        self.assertEqual(len(panel.tree.get_children()), 1)
        with mock.patch("fineops_query_view.show_metric_details") as details:
            panel.details()
            self.assertIn("503", details.call_args.args[1])
            self.assertIn("FR", details.call_args.args[2])
        panel.duration.set("2h")
        self.assertFalse(panel.tree.get_children())
        self.assertIn("重新查询", panel.empty.cget("text"))
        self.assertIn("重新查询", app.status.get())
        self.assertTrue(panel.detail_button.instate(["disabled"]))
        self.assertEqual(app.vars["cpu_window"].get(), "5m")
        app.vars["src"].set(src)
        app.collect_report()
        self.pump(lambda: not app.controller.busy)
        self.assertEqual(app.result_mode.get(), "周报预览")
        original, key = app.preview, app.preview_key
        self.assertTrue(key)
        app.select_results("即时查询")
        self.assertTrue(app.generate_button.instate(["disabled"]))
        panel.mode.set("起止时间")
        panel.start_at.set("2025-01-01 12:45:00")
        panel.end_at.set("2025-01-01 12:47:00")
        panel.run()
        self.pump(lambda: not app.controller.busy)
        self.assertIn("12:45:00", panel.summary.get())
        with self.assertRaisesRegex(ValueError, "即时查询"):
            app.generate()
        app.select_results("周报预览")
        self.assertIs(app.preview, original)
        self.assertEqual(app.preview_key, key)
        self.assertFalse(app.generate_button.instate(["disabled"]))
        self.assertFalse(Path(app.vars["out"].get()).exists())
        gui.messagebox.showerror.assert_not_called()

    def test_quick_query_all_sources_failed(self):
        app = self.create()
        app.tabs.select(1)
        app.select_results("即时查询")
        panel = app.quick_panel
        client = mock.Mock()
        for method in (client.q, client.user_count_peak, client.schedule_pressure):
            method.side_effect = OSError("offline")
        factory = mock.Mock()
        factory.return_value.login.return_value = client
        with mock.patch.object(app, "demo", False), mock.patch.object(core, "FineOps", factory), \
                mock.patch.object(app, "config_snapshot", return_value=core.DEFAULT_CONFIG):
            panel.run()
            self.pump(lambda: not app.controller.busy)
            self.assertEqual(len(panel.rows), 50)
            self.assertTrue(all(r["status"] == "失败" for r in panel.rows))
            self.assertIn("全部失败", app.status.get())
            self.assertFalse(app.retry_button.instate(["disabled"]))
            app.retry_button.invoke()
            self.pump(lambda: not app.controller.busy)
            self.assertEqual(factory.call_count, 2)
            panel.duration.set("30m")
            self.assertTrue(app.retry_button.instate(["disabled"]))
            self.assertIn("重新查询", app.status.get())
        gui.messagebox.showerror.assert_not_called()

    def test_quick_query_busy_cancel_retry_and_changed_settings(self):
        app = self.create()
        panel = app.quick_panel
        app.vars["cpu_window"].set("1m")
        self.assertEqual(panel.cpu.get(), "1m")
        panel.cpu.set("30s")
        app.vars["cpu_window"].set("2m")
        self.assertEqual(panel.cpu.get(), "30s")
        app.select_results("即时查询")
        with mock.patch("fineops_query.demo_rows", side_effect=lambda _: runtime.interruptible_wait(10)):
            panel.run()
            app.select_results("周报预览")
            app.select_results("即时查询")
            self.assertTrue(panel.period.instate(["disabled"]))
            self.assertTrue(panel.run_button.instate(["disabled"]))
            app.cancel()
            self.pump(lambda: not app.controller.busy)
        self.assertIn("取消", panel.empty.cget("text"))
        self.assertFalse(panel.period.instate(["disabled"]))
        with mock.patch("fineops_query.demo_rows", side_effect=TimeoutError("test")):
            panel.run()
            self.pump(lambda: not app.controller.busy)
        self.assertIs(app.tabs.current, app.log_tab)
        self.assertIn("失败", panel.empty.cget("text"))
        app.retry_button.invoke()
        self.pump(lambda: not app.controller.busy)
        self.assertIs(app.tabs.current, app.preview_tab)
        self.assertEqual(len(panel.rows), 50)
        app.vars["conc_limit_bi"].set("500")
        self.assertFalse(panel.rows)

    def test_changed_template_after_preview_cannot_generate(self):
        app = self.create()
        app.collect_report()
        self.pump(lambda: not app.controller.busy)
        src = Path(app.vars['src'].get())
        wb = load_workbook(src)
        wb[core.SHEET]['A1'] = 'Changed after preview'
        wb.save(src)
        wb.close()
        app.generate()
        self.pump(lambda: not app.controller.busy)
        self.assertFalse(Path(app.vars['out'].get()).exists())
        self.assertIn('失败', app.status.get())
        args = gui.messagebox.showerror.call_args
        self.assertIn('模板在预览后已被修改', args.args[1])
        self.assertTrue(all(not widget.instate(['disabled']) for widget in app.inputs))
        self.assertTrue(all(not widget.instate(['disabled']) for widget in app.actions if widget not in (app.generate_button, app.reveal_button)))
        EVIDENCE['tasks'].append({'case': 'template drift refuses output', 'passed': True})


if __name__ == '__main__':
    unittest.main()
