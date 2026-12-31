#! /usr/bin/env python3
"""Offline acceptance/regression tests for v1.4; no real SMTP connections."""
import contextlib
import csv
import importlib.util
import io
import json
import os
import smtplib
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock

SOURCE = Path(__file__).with_name('JobSchedulingandManagementSystem_v1_4.py')
spec = importlib.util.spec_from_file_location('job_app', SOURCE)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class Tests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for name, filename in [('DATA_FILE','job_management.json'), ('BACKUPS_DIR','job_backups'),
                               ('EXPORTS_DIR','job_exports'), ('REPORTS_DIR','job_reports'),
                               ('SMTP_SETTINGS','settings.json'), ('EMAIL_LOG','activity.json')]:
            self.stack.enter_context(patch.object(app,name,self.root/filename))
        self.stdout = self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.smtp = self.stack.enter_context(patch.object(app.smtplib,'SMTP'))
        self.ssl = self.stack.enter_context(patch.object(app.smtplib,'SMTP_SSL'))
        self.server = self.smtp.return_value
        self.server.send_message.return_value = {}
        self.ssl.return_value.send_message.return_value = {}
        self.stack.enter_context(patch.dict(os.environ, {app.SMTP_PASSWORD_ENV:'mock-secret'}))
        self.data = app.empty_data()
        self.customer = app.new_record(self.data,'customers',dict(name='Example Co', contact='Alex', phone='0123', email='customer@example.invalid', address='Example site',notes='Private notes'))
        self.staff = app.new_record(self.data,'staff',dict(name='Sam',role='Engineer',phone='',email='staff@example.invalid'))
        self.job = app.new_record(self.data,'jobs',dict(customer_id=1,title='Repair',description='Fix equipment',address='Example site',start='2026-12-01 09:00',end='2026-12-01 10:00',status='Booked',staff_ids=[1],history=[],materials=[],completion=None,created_at=app.now()))
        app.save_data(self.data, app.DATA_FILE)
        self.settings = dict(app.EMAIL_DEFAULTS,enabled=True,username='sender@example.invalid',sender='sender@example.invalid')

    def menu(self, fn, inputs):
        with patch('builtins.input',side_effect=inputs) as inp:
            fn(self.data)
            self.assertEqual(inp.call_count,len(inputs))

    def enable(self):
        app.write_json(self.settings,app.SMTP_SETTINGS)

    def entry(self,event='booking'):
        return next(app.notification_entries(self.data,self.job,event))

    def send(self,entry,records,answers=('y',)):
        with patch('builtins.input',side_effect=answers):
            return app.send_email(self.settings,entry,records)

    def test_01_legacy_json_and_disabled_default(self):
        self.assertEqual(app.load_data(app.DATA_FILE),self.data)
        self.assertFalse(app.read_email_settings()['enabled'])
        app.offer_notification(self.data,self.job,'booking')
        self.smtp.assert_not_called(); self.ssl.assert_not_called()
        self.assertFalse(app.EMAIL_LOG.exists()); self.assertFalse(app.SMTP_SETTINGS.exists())

    def test_02_booking_edit_and_cancellation_menus(self):
        self.menu(app.bookings_menu,['1','1','Inspection','Check','', '2026-12-01 10:00','2026-12-01 11:00','0'])
        job=self.data['jobs'][1]
        self.menu(app.bookings_menu,['4','2','','','','2026-12-01 11:00','2026-12-01 12:00','0'])
        self.assertEqual(job['start'],'2026-12-01 11:00')
        self.menu(app.bookings_menu,['5','2','y','No longer required','0'])
        self.assertEqual(job['status'],'Cancelled')
        self.assertEqual(app.load_data(app.DATA_FILE),self.data)
        self.smtp.assert_not_called()

    def test_03_staff_conflicts_and_adjacent_slots(self):
        self.assertEqual(app.conflicts(self.data,[1],'2026-12-01 09:30','2026-12-01 10:30'),[self.job])
        self.assertFalse(app.conflicts(self.data,[1],'2026-12-01 10:00','2026-12-01 11:00'))
        self.assertFalse(app.conflicts(self.data,[1],self.job['start'],self.job['end'],1))
        self.menu(app.bookings_menu,['1','1','Overlap','Check','','2026-12-01 09:30','2026-12-01 10:30','0'])
        self.menu(app.staff_menu,['4','2','1','0'])
        self.assertEqual(self.data['jobs'][1]['staff_ids'],[])
        self.menu(app.staff_menu,['5','1','1','0'])
        self.menu(app.staff_menu,['4','2','1','0'])
        self.assertEqual(self.data['jobs'][1]['staff_ids'],[1])

    def test_04_progress_materials_completion_reports(self):
        self.menu(app.progress_menu,['1','1','2','Started','0'])
        self.menu(app.materials_menu,['1','1','Bolt','each','2','1.25','0'])
        self.assertEqual(str(app.material_total(self.job)),'2.50')
        self.menu(app.completion_menu,['1','1','2026-12-01 10:00','Fixed','None','Sam','Alex','y','0'])
        self.assertEqual(self.job['status'],'Completed')
        self.assertIn('£2.50',app.make_report(self.data,self.job,True))
        report=app.make_report(self.data,self.job)
        self.assertNotIn('£2.50',report); self.assertNotIn('PROGRESS HISTORY',report)
        self.menu(app.reports_menu,['2','1','1','0'])
        self.assertEqual(len(list(app.REPORTS_DIR.glob('*.txt'))),1)
        self.assertEqual(app.load_data(app.DATA_FILE),self.data)

    def test_05_four_csv_exports(self):
        paths=app.export_csv(self.data,('customers','jobs','staff_allocations','materials'))
        self.assertEqual(len(paths),4)
        for path in paths:
            with path.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.reader(f))
            self.assertTrue(rows[0]); self.assertTrue(all(len(r)==len(rows[0]) for r in rows))
        self.assertEqual(app.csv_cell('=1+2'),"'=1+2")

    def test_06_backups_retention_and_restore(self):
        manual=app.manual_backup(self.data)
        old=app.BACKUPS_DIR/f'daily_{date.today()-timedelta(days=30)}.json'
        keep=app.BACKUPS_DIR/f'daily_{date.today()-timedelta(days=29)}.json'
        app.write_json(self.data,old); app.write_json(self.data,keep)
        app.automatic_backup(self.data)
        self.assertFalse(old.exists()); self.assertTrue(keep.exists()); self.assertTrue(manual.exists())
        self.job['title']='Changed'; app.save_data(self.data,app.DATA_FILE)
        number=str(app.backup_history().index(manual)+1)
        original=app.DATA_FILE.read_bytes()
        with patch('builtins.input',side_effect=[number,'n']): self.assertIsNone(app.restore_backup(self.data))
        self.assertEqual(original,app.DATA_FILE.read_bytes())
        with patch('builtins.input',side_effect=[number,'y']): self.assertIsNotNone(app.restore_backup(self.data))
        self.assertEqual(self.data['jobs'][0]['title'],'Repair')
        self.assertTrue(any(p.read_bytes()==original for p in app.BACKUPS_DIR.glob('pre_restore_*.json')))

    def test_07_settings_no_password_and_missing_password(self):
        self.enable(); self.assertEqual(app.read_email_settings(),self.settings)
        self.assertNotIn('mock-secret',app.SMTP_SETTINGS.read_text())
        with patch.dict(os.environ,{},clear=True):
            self.assertFalse(app.connection_test(self.settings))
        self.smtp.assert_not_called()
        with self.assertRaises(ValueError): app.validate_email_settings(dict(self.settings,security='plain'))
        with self.assertRaises(ValueError): app.mailbox('a@example.invalid\nBcc: x@example.invalid')

    def test_08_connection_test_starttls_then_login(self):
        self.assertTrue(app.connection_test(self.settings))
        methods=[call[0] for call in self.server.method_calls]
        self.assertLess(methods.index('starttls'),methods.index('login'))
        self.server.login.assert_called_once_with(self.settings['username'],'mock-secret')
        self.server.send_message.assert_not_called(); self.server.close.assert_called_once()

    def test_09_ssl_connection(self):
        self.assertTrue(app.connection_test(dict(self.settings,security='ssl',port=465)))
        self.smtp.assert_not_called(); self.ssl.assert_called_once()
        self.ssl.return_value.starttls.assert_not_called()
        self.ssl.return_value.send_message.assert_not_called()

    def test_10_all_event_recipients_and_content(self):
        for event,expected in [('booking',1),('reschedule',2),('cancellation',2),('completion',1)]:
            entries=list(app.notification_entries(self.data,self.job,event,old_slot=('old start','old end')))
            self.assertEqual(len(entries),expected)
            self.assertEqual(entries[0]['recipient'],self.customer['email'])
            if expected==2: self.assertEqual(entries[1]['recipient'],self.staff['email'])
        for event in ['allocation','removal']:
            self.assertEqual(next(app.notification_entries(self.data,self.job,event,self.staff))['recipient'],self.staff['email'])
        self.job['materials']=[dict(name='Bolt',unit='each',quantity='2',unit_cost='999',recorded_at=app.now())]
        self.job['history']=[dict(at=app.now(),note='PRIVATE HISTORY')]
        body=self.entry('completion')['body']
        self.assertNotIn('999',body); self.assertNotIn('PRIVATE HISTORY',body)
        self.customer['email']=''; self.assertFalse(list(app.notification_entries(self.data,self.job,'booking')))

    def test_11_preview_decline_and_accept(self):
        entry=self.entry(); records=[]
        self.assertFalse(self.send(entry,records,['n'])); self.smtp.assert_not_called()
        self.assertFalse(app.EMAIL_LOG.exists())
        self.assertTrue(self.send(entry,records))
        self.assertEqual(app.read_email_log()[0]['status'],'accepted')
        msg=self.server.send_message.call_args.args[0]
        self.assertEqual(str(msg['To']),self.customer['email']); self.assertIn('Booking confirmation',msg['Subject'])
        self.assertNotIn('mock-secret',app.EMAIL_LOG.read_text())

    def test_12_failed_auth_retry(self):
        self.server.login.side_effect=smtplib.SMTPAuthenticationError(535,b'mock-secret')
        entry=self.entry(); records=[]
        self.assertFalse(self.send(entry,records)); self.assertEqual(entry['status'],'failed')
        self.server.send_message.assert_not_called()
        self.assertNotIn('mock-secret',app.EMAIL_LOG.read_text())
        self.server.login.side_effect=None
        self.assertTrue(self.send(entry,records))
        self.assertEqual([a['status'] for a in app.read_email_log()[0]['attempts']],['failed','accepted'])

    def test_13_uncertain_send_no_automatic_retry(self):
        self.server.send_message.side_effect=smtplib.SMTPServerDisconnected('lost connection')
        entry=self.entry(); records=[]
        self.assertFalse(self.send(entry,records)); self.assertEqual(entry['status'],'uncertain')
        self.assertFalse(self.send(entry,records,['y','n']))
        self.assertEqual(self.server.send_message.call_count,1)
        self.server.send_message.side_effect=None
        self.assertTrue(self.send(entry,records,['y','y']))
        self.assertEqual(self.server.send_message.call_count,2)

    def test_14_logging_failure_blocks_network(self):
        with patch.object(app,'write_json',side_effect=OSError('disk error')):
            with self.assertRaises(OSError): self.send(self.entry(),[])
        self.smtp.assert_not_called()

    def test_15_enabled_booking_hook_and_persistence(self):
        self.enable()
        self.menu(app.bookings_menu,['1','1','Second','Work','','2026-12-02 10:00','2026-12-02 11:00','y','0'])
        self.assertEqual(app.load_data(app.DATA_FILE)['jobs'][1]['title'],'Second')
        self.assertEqual(app.read_email_log()[0]['event'],'booking')
        self.menu(app.staff_menu,['4','2','1','y','0'])
        self.menu(app.bookings_menu,['4','2','','','','2026-12-02 12:00','2026-12-02 13:00','y','y','0'])
        self.menu(app.staff_menu,['5','2','1','y','0'])
        self.menu(app.bookings_menu,['5','2','y','Changed plans','y','0'])
        self.menu(app.completion_menu,['1','1','2026-12-01 10:00','Fixed','None','Sam','Alex','y','y','0'])
        self.assertEqual([e['event'] for e in app.read_email_log()],['booking','allocation','reschedule','reschedule','removal','cancellation','completion'])
        self.assertEqual(self.server.send_message.call_count,7)

    def test_16_email_failure_does_not_undo_booking(self):
        self.enable(); self.server.login.side_effect=smtplib.SMTPAuthenticationError(535,b'bad')
        self.menu(app.bookings_menu,['1','1','Second','Work','','2026-12-02 10:00','2026-12-02 11:00','y','0'])
        self.assertEqual(app.load_data(app.DATA_FILE)['jobs'][1]['title'],'Second')
        self.assertEqual(app.read_email_log()[0]['status'],'failed')

    def test_17_menu_configuration_and_main(self):
        self.menu(app.email_menu,['1','','','1','sender@example.invalid','sender@example.invalid','y','y','0'])
        self.assertEqual(app.read_email_settings(),self.settings)
        self.menu(app.email_menu,['2','y','0']); self.assertFalse(app.read_email_settings()['enabled'])
        with patch('builtins.input',side_effect=['bad','10','0','0']): self.assertEqual(app.main(),0)
        self.assertIn('10. Email management',self.stdout.getvalue())

    def test_18_customer_staff_create_edit_search(self):
        self.menu(app.customers_menu,['1','Other Co','Pat','01234','other@example.invalid','Other site','Note','3','2','Updated Co','','','','','','2','Updated','2','0'])
        self.assertEqual(self.data['customers'][1]['name'],'Updated Co')
        self.menu(app.staff_menu,['1','Taylor','Technician','01234','taylor@example.invalid','3','2','Taylor Updated','','','','2','0'])
        self.assertEqual(self.data['staff'][1]['name'],'Taylor Updated')
        self.assertEqual(app.load_data(app.DATA_FILE),self.data)

    def test_19_restore_corrupt_main_data_without_email(self):
        backup=app.manual_backup(self.data)
        original=b'{corrupted json'
        app.DATA_FILE.write_bytes(original)
        number=str(app.backup_history().index(backup)+1)
        with patch('builtins.input',side_effect=['2',number,'y','0']): self.assertEqual(app.main(),0)
        self.assertEqual(app.load_data(app.DATA_FILE),self.data)
        self.assertTrue(any(p.read_bytes()==original for p in app.BACKUPS_DIR.glob('pre_restore_*.json')))
        self.smtp.assert_not_called()

    def test_20_retry_menu_and_refusal(self):
        self.enable()
        self.server.send_message.side_effect=smtplib.SMTPDataError(550,b'mock-secret')
        self.assertFalse(self.send(self.entry(),[]))
        self.assertEqual(app.read_email_log()[0]['status'],'failed')
        self.server.send_message.side_effect=None
        self.menu(app.email_menu,['4','5','1','y','0'])
        self.assertEqual(app.read_email_log()[0]['status'],'accepted')
        self.menu(app.email_menu,['5','0'])
        self.assertEqual(self.server.send_message.call_count,2)

    def test_21_corrupt_email_settings_and_log_fail_closed(self):
        app.SMTP_SETTINGS.write_text('{broken')
        app.offer_notification(self.data,self.job,'booking')
        self.smtp.assert_not_called()
        self.enable()
        app.EMAIL_LOG.write_text('{broken')
        app.offer_notification(self.data,self.job,'booking')
        self.smtp.assert_not_called()
        self.assertEqual(app.load_data(app.DATA_FILE),self.data)
        self.assertEqual(app.EMAIL_LOG.read_text(),'{broken')



    def test_22_manual_customer_staff_custom_email(self):
        self.enable()
        self.menu(app.email_menu,['6','1','1','Customer message','Line one','Line two','.','y',
                                  '6','2','1','Staff message','Hello Sam','.','y',
                                  '6','3','other@example.invalid','Other message','Hello','.','y','0'])
        entries=app.read_email_log()
        self.assertEqual([e['recipient'] for e in entries],
                         ['customer@example.invalid','staff@example.invalid','other@example.invalid'])
        self.assertTrue(all(e['event']=='manual' and e['job_id']==0 and e['status']=='accepted' for e in entries))
        self.assertEqual(entries[0]['body'],'Line one\nLine two\n')
        self.assertEqual(self.server.send_message.call_count,3)

    def test_23_test_email_and_existing_report(self):
        self.enable()
        self.menu(app.email_menu,['7','','y','8','1','y','0'])
        entries=app.read_email_log()
        self.assertEqual([e['event'] for e in entries],['test','report'])
        self.assertEqual(entries[0]['recipient'],self.settings['sender'])
        self.assertEqual(entries[1]['job_id'],1)
        self.assertNotIn('Private notes',entries[1]['body'])
        self.assertNotIn('PROGRESS HISTORY',entries[1]['body'])
        self.assertNotIn('Total materials cost',entries[1]['body'])
        self.server.send_message.assert_called()
        self.assertEqual(self.server.send_message.call_count,2)

    def test_24_send_disabled_declined_invalid_or_empty(self):
        self.menu(app.email_menu,['6','7','8','0'])
        self.enable()
        self.menu(app.email_menu,['6','3','not an address','6','3','other@example.invalid','Subject','.',
                                  '6','3','other@example.invalid','Subject','Body','.','n','7','','n','0'])
        self.smtp.assert_not_called()
        self.assertFalse(app.EMAIL_LOG.exists())

    def test_25_manual_failed_retry(self):
        self.enable()
        self.server.login.side_effect=smtplib.SMTPAuthenticationError(535,b'bad')
        self.menu(app.email_menu,['6','3','other@example.invalid','Subject','Body','.','y','0'])
        self.assertEqual(app.read_email_log()[0]['status'],'failed')
        self.server.login.side_effect=None
        self.menu(app.email_menu,['5','1','y','0'])
        self.assertEqual(app.read_email_log()[0]['status'],'accepted')
        self.assertEqual(app.read_email_log()[0]['job_id'],0)

    def test_26_calendar_day_boundaries_and_status(self):
        overnight=app.new_record(self.data,'jobs',dict(self.job, id=2, title='Overnight',start='2026-11-30 22:00',end='2026-12-01 01:00'))
        midnight=app.new_record(self.data,'jobs',dict(self.job, id=3, title='Midnight',start='2026-11-30 22:00',end='2026-12-01 00:00'))
        closed=app.new_record(self.data,'jobs',dict(self.job,id=4,title='Cancelled',status='Cancelled'))
        start=date(2026,12,1); end=start+timedelta(days=1)
        self.assertEqual(app.jobs_in_window(self.data,start,end),[overnight,self.job,closed])
        self.assertEqual(app.jobs_in_window(self.data,start,end,staff=1,open_only=True),[overnight,self.job])
        self.assertEqual(app.jobs_in_window(self.data,start,end,staff=99),[])
        self.assertNotIn(midnight,app.jobs_in_window(self.data,start,end))

    def test_27_calendar_menu_views_and_no_data_mutation(self):
        original=json.dumps(self.data)
        self.menu(app.calendar_menu,['1','2','invalid','2026-12-01','3','2026-12-01','4','2026-12-01',
                                    '5','6','7','8','1','2','0','0'])
        output=self.stdout.getvalue()
        self.assertIn('WEEK:',output)
        self.assertIn('December 2026',output)
        self.assertIn('Monthly job list',output)
        self.assertIn('OVERDUE OPEN JOBS',output)
        self.assertIn('STAFF SCHEDULE: Sam',output)
        self.assertEqual(json.dumps(self.data),original)
        self.assertEqual(app.load_data(app.DATA_FILE),self.data)

    def test_28_calendar_main_menu_and_empty_month(self):
        with patch('builtins.input',side_effect=['11','0','0']): self.assertEqual(app.main(),0)
        self.assertIn('11. Calendar and scheduling',self.stdout.getvalue())
        app.show_month(app.empty_data(),date(2028,2,29))
        self.assertIn('29(  0)',self.stdout.getvalue())
        self.smtp.assert_not_called()



    def test_29_malformed_numeric_menu_input(self):
        with patch('builtins.input',side_effect=['²','9'*5000,'2']):
            self.assertEqual(app.choice(['One','Two']),2)
        with patch('builtins.input',side_effect=['²','9'*5000,'1']):
            self.assertEqual(app.choose_record(self.data['customers'],'customer',lambda r:r['name']),self.customer)

    def test_30_new_report_private_permissions(self):
        self.menu(app.reports_menu,['2','1','1','0'])
        report,=app.REPORTS_DIR.glob('*.txt')
        if os.name=='posix':
            self.assertEqual(report.stat().st_mode & 0o777,0o600)
            self.assertEqual(app.REPORTS_DIR.stat().st_mode & 0o777,0o700)

    def test_31_malformed_email_header_blocks_retry(self):
        entry=self.entry()
        entry['id']='malformed\nheader'
        app.write_json([entry],app.EMAIL_LOG)
        self.enable()
        self.menu(app.email_menu,['5','0'])
        self.smtp.assert_not_called()
        self.ssl.assert_not_called()
        with self.assertRaises(ValueError):
            app.read_email_log()
        entry=self.entry()
        entry['subject']='Unsafe\nheader'
        app.write_json([entry],app.EMAIL_LOG)
        with self.assertRaises(ValueError):
            app.read_email_log()


if __name__=='__main__':
    unittest.main(verbosity=2)
