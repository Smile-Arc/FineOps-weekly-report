"""Exact sample clipping, periodic execution and failure recovery using isolated data."""
import copy
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from sqlalchemy.pool import NullPool
from apscheduler.triggers.cron import CronTrigger

import test_support
import fineops_peaks as peaks
import fineops_schedule as schedule
import weekly_load_report as core


def ms(text):
    return int(dt.datetime.fromisoformat(text).replace(tzinfo=peaks.TZ).timestamp()*1000)


def cfg():
    return {**copy.deepcopy(core.DEFAULT_CONFIG), "username":"synthetic-user", "password":"synthetic-password",
            "host":"https://example.invalid", "autostart_enabled":True, "peak_schedule":schedule.DEFAULTS.copy()}


class PeakSampleTests(unittest.TestCase):
    def test_online_pressure_clips_outside_peak_in_short_report_window(self):
        from test_collection import FakeSource
        start=ms('2026-12-02T00:00:00')//1000
        end=ms('2026-12-02T12:00:00')//1000
        rows=[[start*1000-1000,99],[start*1000,0],[(start+300)*1000,25]]
        source=FakeSource();source.schedule_pressure=Mock(return_value=peaks.PressureResult(99,3,rows[0][0],rows[-1][0],rows))
        with patch.object(core,'load_pressure_store',return_value={}),patch.object(core,'load_usercnt_store',return_value={}),patch.object(core,'log'):
            result=core.collect(source,start,end,{'BI':300,'FR':200},'5m',.99)
        pressure=result['apps']['BI']['调度压力百分比']
        self.assertEqual(pressure['peak'],.25)
        self.assertEqual(pressure['status'],'partial')

    def test_midnight_split_duplicate_merge_and_precise_subrange(self):
        store={}
        rows=[[ms("2026-12-01T23:55:00"),99], [ms("2026-12-02T00:00:00"),0],
              [ms("2026-12-02T00:05:00"),12.4], [ms("2026-12-02T00:10:00"),40]]
        peaks.merge_samples(store,"BI",rows,"2026-12-02T00:15:00+08:00",300)
        peaks.merge_samples(store,"BI",rows[:-1],"2026-12-02T00:16:00+08:00",300)
        self.assertEqual(len(store["2026-12-02"]["BI"]["samples"]),3)
        self.assertEqual(store["2026-12-02"]["BI"]["v"],40)
        self.assertEqual(store["2026-12-01"]["BI"]["v"],99)
        result=core.store_coverage(store,dt.datetime(2026,12,2),dt.datetime(2026,12,2,0,5))['BI']
        self.assertEqual(result['max_strict'],12)
        self.assertEqual(result['max_loose'],None)
        self.assertTrue(result['coverage_complete'])
        self.assertEqual(result['observed']['peak_at'],'2026-12-02T00:05:00+08:00')

    def test_missing_interior_samples_do_not_claim_full_coverage(self):
        store={}
        rows=[[ms('2026-12-01T00:00:00'),0],[ms('2026-12-01T23:59:00'),0]]
        peaks.merge_samples(store,'BI',rows,'2026-12-02T00:00:00+08:00',300)
        info=peaks.describe_day(store,'2026-12-01','BI')
        self.assertEqual(info['max'],0)
        self.assertFalse(info['complete'])
        self.assertEqual(len(info['gaps']),1)
        self.assertGreater(info['missing_seconds'],23*3600)

    def test_legacy_preserved_separately_and_never_used_as_exact_sample(self):
        store={'2026-12-01':{'BI':{'v':95,'t':'2026-12-01T09:00:00+08:00'}}}
        peaks.merge_samples(store,'BI',[[ms('2026-12-01T12:00:00'),20]],'2026-12-01T12:05:00+08:00',300)
        core.store_daily_max(store,'2026-12-01',{'FR':0})
        self.assertEqual(store['2026-12-01']['BI']['legacy']['v'],95)
        self.assertEqual(len(store['2026-12-01']['BI']['samples']),1)
        info=core.store_coverage(store,dt.datetime(2026,12,1,12),dt.datetime(2026,12,1,13))['BI']
        self.assertEqual(info['max_strict'],20)
        self.assertEqual(info['max_loose'],95)
        self.assertFalse(info['coverage_complete'])

    def test_manual_partial_result_keeps_samples_and_redacts_errors(self):
        now = ms('2026-12-02T01:00:00')
        rows = [[now-1800000, 10], [now, 20]]
        source = Mock()
        source.schedule_pressure.return_value = peaks.PressureResult(20, 2, rows[0][0], now, rows)
        source.user_count_peak.side_effect = [RuntimeError('token=synthetic-private'), {'max':20, 'samples':rows}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(core, 'PRESSURE_FILE', tmp+'/p.json'), \
                patch.object(core, 'USERCNT_FILE', tmp+'/u.json'), patch.object(core.time, 'time', return_value=now/1000), patch.object(core,'log'):
            partial = core.collect_daily(source, cfg())
            self.assertEqual(partial, {'BI':20, 'FR':20})
            self.assertEqual(len(partial.failures), 1)
            self.assertIn('并发用户/BI', partial.failures[0])
            self.assertNotIn('synthetic-private', partial.failures[0])
            self.assertEqual(core.load_usercnt_store()['2026-12-02']['FR']['v'], 20)
            source.user_count_peak.side_effect = None
            source.user_count_peak.return_value = {'max':20, 'samples':rows}
            self.assertEqual(core.collect_daily(source, cfg()).failures, ())
            self.assertEqual(len(core.load_usercnt_store()['2026-12-02']['FR']['samples']), 2)

    def test_manual_all_failed_does_not_write_stores(self):
        source = Mock()
        source.schedule_pressure.side_effect = RuntimeError('unavailable')
        source.user_count_peak.return_value = {'max':None, 'samples':[]}
        with patch.object(core, 'save_pressure_store') as save_p, patch.object(core, 'save_usercnt_store') as save_u, patch.object(core,'log'):
            with self.assertRaisesRegex(RuntimeError, '全部来源无有效数据'):
                core.collect_daily(source, cfg())
            save_p.assert_not_called()
            save_u.assert_not_called()

    def test_partial_source_retry_keeps_successful_raw_samples(self):
        now=ms('2026-12-02T01:00:00')
        rows=[[now-3600000,0],[now-1800000,25],[now,10]]
        source=Mock()
        source.schedule_pressure.return_value=peaks.PressureResult(25,3,rows[0][0],now,rows)
        source.user_count_peak.side_effect=[RuntimeError('synthetic outage'),{'max':25,'samples':rows}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(core,'PRESSURE_FILE',tmp+'/p.json'), \
             patch.object(core,'USERCNT_FILE',tmp+'/u.json'),patch.object(core.time,'time',return_value=now/1000),patch.object(core,'log'):
            with self.assertRaisesRegex(RuntimeError,'部分失败'):
                core.collect_daily(source,{**cfg(),'_scheduled_run':True})
            pressure=json.loads(Path(tmp+'/p.json').read_text(encoding='utf-8'))
            users=json.loads(Path(tmp+'/u.json').read_text(encoding='utf-8'))
            self.assertEqual(len(pressure['2026-12-02']['BI']['samples']),3)
            self.assertNotIn('BI',users['2026-12-02'])
            self.assertEqual(users['2026-12-02']['FR']['v'],25)


class PeriodicScheduleTests(unittest.TestCase):
    def test_cron_supports_seconds_year_weekdays_once_and_legacy_interval_migration(self):
        now=dt.datetime(2026,12,14,0,0,0,tzinfo=schedule.TZ)
        plan={'mode':'cron','spec':'15 30 9 * * 1-5','catch_up':True}
        runs=schedule.next_runs(plan,3,now)
        self.assertEqual([item.strftime('%Y-%m-%d %H:%M:%S') for item in runs],
                         ['2026-12-14 09:30:15','2026-12-15 09:30:15','2026-12-16 09:30:15'])
        year=schedule.next_runs({'mode':'cron','spec':'15 30 9 * * 1 2027'},2,now)
        self.assertTrue(all(item.year==2027 and item.second==15 for item in year))
        once=schedule.settings({'peak_schedule':{'mode':'once','spec':'2026-12-14 00:00:01'}})
        self.assertEqual(schedule.next_runs(once,3,now),[dt.datetime(2026,12,14,0,0,1,tzinfo=schedule.TZ)])
        old=schedule.settings({'peak_schedule':{'interval_min':60,'all_day':True}})
        self.assertEqual((old['mode'],old['spec']),('interval','3600'))
        with self.assertRaisesRegex(ValueError,'Cron'):
            schedule.settings({'peak_schedule':{'mode':'cron','spec':'61 * * * *'}})

    def test_xml_starts_persistent_daemon_at_logon_without_clearing_application_task(self):
        config=cfg()
        text=schedule.task_xml(r'C:\a&b\FineOps.exe',r'--schedule-daemon --data-dir "C:\x&y"',r'TEST\user',r'C:\a&b')
        root=ET.fromstring(text);ns={'t':schedule.NS}
        self.assertIsNotNone(root.find('.//t:LogonTrigger',ns))
        self.assertIsNone(root.find('.//t:Repetition',ns))
        self.assertEqual(root.findtext('.//t:RestartOnFailure/t:Count',namespaces=ns),'3')
        self.assertEqual(root.findtext('.//t:Exec/t:Command',namespaces=ns),r'C:\a&b\FineOps.exe')
        self.assertEqual(root.findtext('.//t:Exec/t:Arguments',namespaces=ns),r'--schedule-daemon --data-dir "C:\x&y"')
        self.assertNotIn(config['password'],text)
        self.assertEqual(root.findtext('.//t:StartWhenAvailable',namespaces=ns),'true')

    def test_sqlite_job_store_recovers_cron_seconds_after_scheduler_restart(self):
        now=dt.datetime.now(schedule.TZ)+dt.timedelta(days=1)
        plan={'mode':'cron','spec':f'{now.second} {now.minute} {now.hour} * * *','catch_up':True}
        with tempfile.TemporaryDirectory() as tmp:
            options={'poolclass':NullPool}
            first=BackgroundScheduler(jobstores={'default':SQLAlchemyJobStore(url=schedule.job_store_url(tmp),engine_options=options)},timezone=schedule.TZ)
            first.start(paused=True)
            first.add_job(core._scheduled_peak_job, schedule.trigger_for(plan), id='persisted-cron')
            first.shutdown(wait=True)
            second=BackgroundScheduler(jobstores={'default':SQLAlchemyJobStore(url=schedule.job_store_url(tmp),engine_options=options)},timezone=schedule.TZ)
            second.start(paused=True)
            recovered=second.get_job('persisted-cron')
            self.assertIsNotNone(recovered)
            self.assertIsInstance(recovered.trigger,CronTrigger)
            self.assertEqual(recovered.func,core._scheduled_peak_job)
            second.shutdown(wait=True)

    def test_unreadable_config_preserves_schedule_retry_and_explicit_disable(self):
        from apscheduler.events import EVENT_JOB_ERROR
        from types import SimpleNamespace
        config = cfg()
        read, log = Mock(return_value={"_config_error": "busy"}), Mock()
        scheduler = BackgroundScheduler(timezone=schedule.TZ)
        scheduler.start(paused=True)
        self.addCleanup(scheduler.shutdown)
        controller = schedule.PersistentSchedule(scheduler, core._scheduled_peak_job, read, Mock(), log)
        self.assertIsNone(controller.sync())
        self.assertEqual(controller.state, {})
        read.return_value = config
        self.assertTrue(controller.sync())
        main, retry = controller.ids(schedule.plan_signature(config))
        read.return_value = {"_config_error": "busy", "autostart_enabled": False}
        controller.on_event(SimpleNamespace(job_id=main, code=EVENT_JOB_ERROR, exception=OSError()))
        before = {job.id: job.next_run_time for job in scheduler.get_jobs()}
        self.assertEqual(set(before), {main, retry})
        for bad in (read.return_value, {**config, "peak_schedule": {"mode": "invalid"}}):
            read.return_value = bad
            self.assertIsNone(controller.sync())
        read.side_effect = PermissionError("busy")
        self.assertIsNone(controller.sync())
        read.side_effect = None
        read.return_value = config
        self.assertTrue(controller.sync())
        self.assertEqual({job.id: job.next_run_time for job in scheduler.get_jobs()}, before)
        self.assertEqual(controller.state["retry_attempts"], 1)
        read.return_value = {**config, "autostart_enabled": False}
        self.assertFalse(controller.sync())
        self.assertEqual(scheduler.get_jobs(), [])

    def test_once_completion_during_read_failure_survives_recovery(self):
        from apscheduler.events import EVENT_JOB_EXECUTED
        from types import SimpleNamespace
        config = cfg()
        fire = dt.datetime.now(schedule.TZ) + dt.timedelta(hours=1)
        config["peak_schedule"].update(mode="once", spec=fire.strftime("%Y-%m-%d %H:%M:%S"))
        read = Mock(return_value=config)
        scheduler = BackgroundScheduler(timezone=schedule.TZ)
        scheduler.start(paused=True)
        self.addCleanup(scheduler.shutdown)
        controller = schedule.PersistentSchedule(scheduler, core._scheduled_peak_job, read, Mock(), Mock())
        controller.sync()
        main, _ = controller.ids(schedule.plan_signature(config))
        scheduler.remove_job(main)
        read.return_value = {"_config_error": "busy"}
        controller.on_event(SimpleNamespace(job_id=main, code=EVENT_JOB_EXECUTED))
        read.return_value = config
        self.assertTrue(controller.sync())
        self.assertTrue(controller.state["once_completed"])
        self.assertEqual(scheduler.get_jobs(), [])

    def test_scheduled_job_never_reports_unreadable_config_as_success(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(core, "CONFIG_FILE", str(Path(tmp, "config.json"))), \
                patch.object(core, "do_scheduled_run") as run, patch.object(core, "log"):
            self.assertNotIn("_config_error", core.load_config())
            for data in (None, "{broken"):
                if data:
                    Path(core.CONFIG_FILE).write_text(data, encoding="utf8")
                with self.assertRaisesRegex(RuntimeError, "配置"):
                    core._scheduled_peak_job(schedule.plan_signature(cfg()))
            run.assert_not_called()

    def test_daemon_pauses_on_invalid_config_then_resumes_and_stops(self):
        healthy = cfg()
        bad = {"_config_error": "busy"}
        states = [bad, healthy, bad, healthy, {**healthy, "autostart_enabled": False}]
        with (tempfile.TemporaryDirectory() as tmp,
              patch.dict(os.environ, {"FINEOPS_DATA_DIR": tmp}),
              patch.object(core, "load_config", side_effect=states), patch.object(core, "log"),
              patch.object(core.time, "sleep") as delay,
              patch("apscheduler.schedulers.background.BackgroundScheduler") as factory):
            scheduler = factory.return_value
            scheduler.get_jobs.return_value = []
            scheduler.get_job.return_value = None
            core._run_schedule_daemon()
            scheduler.start.assert_called_once_with(paused=True)
            self.assertEqual(scheduler.resume.call_count, 2)
            scheduler.pause.assert_called_once()
            scheduler.shutdown.assert_called_once_with(wait=True)
            self.assertEqual([call.args[0] for call in delay.call_args_list], [5, 1, 5, 1])

    def test_once_failure_retries_survive_refresh_and_success_is_not_rescheduled(self):
        from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED
        from types import SimpleNamespace
        now=dt.datetime.now(schedule.TZ)
        config=cfg();config['peak_schedule'].update(mode='once',spec=(now+dt.timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S'))
        scheduler=BackgroundScheduler(timezone=schedule.TZ)
        scheduler.start(paused=True)
        try:
            state=[]
            controller=schedule.PersistentSchedule(scheduler,core._scheduled_peak_job,lambda:config,
                lambda value:state.append(value),lambda text:None,now=lambda:now)
            controller.sync();main,retry=controller.ids(schedule.plan_signature(config))
            scheduler.remove_job(main) # APS removes one-shot jobs before execution.
            controller.sync()
            self.assertIsNone(scheduler.get_job(main))
            controller.on_event(SimpleNamespace(code=EVENT_JOB_ERROR,job_id=main,exception=RuntimeError('synthetic')))
            self.assertIsNotNone(scheduler.get_job(retry))
            self.assertFalse(controller.state['once_completed'])
            controller.sync();self.assertIsNotNone(scheduler.get_job(retry))
            scheduler.remove_job(retry)
            controller.on_event(SimpleNamespace(code=EVENT_JOB_EXECUTED,job_id=retry))
            controller.sync()
            self.assertTrue(controller.state['once_completed'])
            self.assertEqual(scheduler.get_jobs(),[])
            self.assertNotIn('once_completed',config['peak_schedule'])
        finally:scheduler.shutdown(wait=True)

    def test_interval_retry_exhaustion_preserves_cadence_and_restart_timestamp(self):
        from apscheduler.events import EVENT_JOB_ERROR
        from types import SimpleNamespace
        config=cfg();config['peak_schedule']['retry_count']=1
        with tempfile.TemporaryDirectory() as tmp:
            def create():
                instance=BackgroundScheduler(jobstores={'default':SQLAlchemyJobStore(url=schedule.job_store_url(tmp),engine_options={'poolclass':NullPool})},timezone=schedule.TZ)
                instance.start(paused=True);return instance
            first=create();saved=[]
            controller=schedule.PersistentSchedule(first,core._scheduled_peak_job,lambda:config,lambda state:saved.append(state),lambda text:None)
            controller.sync();main,retry=controller.ids(schedule.plan_signature(config))
            expected=first.get_job(main).next_run_time
            controller.on_event(SimpleNamespace(code=EVENT_JOB_ERROR,job_id=main,exception=RuntimeError('synthetic')))
            self.assertEqual(first.get_job(main).next_run_time,expected)
            retry_time=first.get_job(retry).next_run_time
            first.shutdown(wait=True)
            second=create()
            try:
                recovered=schedule.PersistentSchedule(second,core._scheduled_peak_job,lambda:config,lambda state:None,lambda text:None,saved[-1])
                recovered.sync()
                self.assertEqual(second.get_job(main).next_run_time,expected)
                self.assertEqual(second.get_job(retry).next_run_time,retry_time)
                second.remove_job(retry)
                recovered.on_event(SimpleNamespace(code=EVENT_JOB_ERROR,job_id=retry,exception=RuntimeError('synthetic')))
                recovered.sync()
                self.assertIsNone(second.get_job(retry))
                self.assertEqual(second.get_job(main).next_run_time,expected)
            finally:second.shutdown(wait=True)

    def test_once_expiry_and_superseded_configuration_do_not_run(self):
        config=cfg();now=dt.datetime.now(schedule.TZ)
        config['peak_schedule'].update(mode='once',spec=(now-dt.timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S'))
        scheduler=BackgroundScheduler(timezone=schedule.TZ);scheduler.start(paused=True)
        try:
            controller=schedule.PersistentSchedule(scheduler,core._scheduled_peak_job,lambda:config,lambda state:None,lambda text:None)
            controller.sync()
            self.assertTrue(controller.state['once_completed']);self.assertEqual(scheduler.get_jobs(),[])
            with patch.object(core,'load_config',return_value=config),patch.object(core,'do_scheduled_run') as run:
                core._scheduled_peak_job('superseded');run.assert_not_called()
        finally:scheduler.shutdown(wait=True)

    def test_cross_midnight_window_and_validation(self):
        now=dt.datetime(2026,12,1,21,tzinfo=schedule.TZ)
        plan=schedule.settings({'peak_schedule':{'mode':'cron','spec':'0 22-23,0-6 * * *'}})
        runs=schedule.next_runs(plan,4,now)
        self.assertEqual([item.strftime('%H:%M') for item in runs],['22:00','23:00','00:00','01:00'])
        with self.assertRaisesRegex(ValueError,'lookback_hours'):
            schedule.settings({'peak_schedule':{'lookback_hours':169}})
        for value in ('61 * * * *','* * * * * 61','0 0 31 2 *'):
            with self.assertRaises(ValueError):schedule.settings({'peak_schedule':{'mode':'cron','spec':value}})

    def test_atrust_discovery_rejects_login_assistant_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper=Path(tmp,'aTrust Login Assistant.exe');helper.write_text('synthetic',encoding='utf-8')
            shortcut=Path(tmp,'aTrust.lnk');shortcut.write_text('synthetic',encoding='utf-8')
            with (patch.object(core,'_atrust_desktop_lnks',return_value=[str(shortcut)]),
                  patch.object(core,'_resolve_lnk',return_value=(str(helper),'')),
                  patch.object(core,'_reg_atrust_texts',return_value=[]),
                  patch.object(core,'_scan_for_exe',return_value=[])):
                path,reason=core.find_atrust({'atrust_exe':str(helper)},save=False)
            self.assertEqual(path,'')
            self.assertIn('已排除登录助手',reason)

    def test_network_failure_returns_error_records_result_and_does_not_collect(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'FINEOPS_DATA_DIR':tmp}), \
             patch.object(core,'env_check',return_value={'network':{'ok':False}}),patch.object(core,'FineOps') as source,patch.object(core,'log'):
            with self.assertRaisesRegex(RuntimeError,'内网不可达'):core.do_scheduled_run(cfg())
            source.assert_not_called()
            proof=json.loads(Path(tmp,'peak-task-result.json').read_text(encoding='utf-8'))
            self.assertEqual(proof['status'],'失败/部分完成')

    def test_periodic_mode_does_not_sleep_for_legacy_boot_delay(self):
        config=cfg();config['boot_delay_min']=120
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'FINEOPS_DATA_DIR':tmp}), \
             patch.object(core,'env_check',return_value={'network':{'ok':True}}),patch.object(core,'FineOps'), \
             patch.object(core,'collect_daily') as collect,patch.object(core,'interruptible_wait') as wait,patch.object(core,'log'):
            core.do_scheduled_run(config)
            wait.assert_not_called();collect.assert_called_once()
            self.assertTrue(collect.call_args.args[1]['_scheduled_run'])

    def test_registration_failure_does_not_delete_existing_task(self):
        failed=subprocess.CompletedProcess([],1,b'',b'policy rejected')
        with patch.object(core.subprocess,'run',return_value=failed) as run:
            self.assertFalse(core._schtasks_create('isolated.xml')[0])
            self.assertEqual(run.call_count,1)
            self.assertNotIn('/Delete',run.call_args.args[0])


if __name__=='__main__':unittest.main()
