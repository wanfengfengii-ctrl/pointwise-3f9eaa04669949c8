import unittest
from tempfile import TemporaryDirectory

from desks.repository import DeskAction
from examples.correction_day import (
    correction_first_chain, prepare, receipt_first_chain, replay_baseline,
)
from tests.http_fixture import LiveService, RecitalTestCase


CASE = {'round_id': 'R', 'correction_id': 'C1', 'seat': 'lead', 'pause_id': 'L1', 'resume_id': 'L2'}


class CorrectionTestCase(RecitalTestCase):
    def register(self, expected=202, **overrides):
        return self.live.post('/pause_correction', expected, **{**CASE, **overrides})

    def query(self, expected=202, correction_id='C1'):
        return self.live.get('/pause_correction', expected, correction_id=correction_id)


class CorrectionFirstTests(CorrectionTestCase):
    def test_duty_sample_chain(self):
        first = prepare(self.live)
        self.assert_receipt(first, 'on_time', 4, 1, 2)
        pending = self.register()
        self.assertEqual(pending, {**CASE, 'policy': 'correction_first', 'status': 'pending'})
        self.assertEqual(self.query(), pending)
        held = self.live.draft('B', 'R', 'GB')
        self.assertEqual(held, {'submission_id': 'B', 'received_beat': 7, 'status': 'pending'})
        closing = self.live.post('/seal_round', round_id='R')
        self.assertEqual(closing, {'round_id': 'R', 'status': 'pending', 'pending_ids': ['B'],
                                   'pending_correction_id': 'C1'})
        self.assertEqual(self.live.get('/read_book', 404, book_id='book-R')['error'], 'unknown_book')
        self.assertEqual(self.live.draft('NEW', expected_status=409)['error'], 'intake_stopped')
        self.live.checkpoint('R', 'sound')
        self.assertEqual(self.query(), pending)
        applied = self.register(expected=200)
        self.assertEqual(applied, {**CASE, 'policy': 'correction_first', 'status': 'applied'})
        self.assertEqual(self.query(expected=200), applied)
        self.assert_receipt(self.live.draft('B', 'R', 'GB', resume=True), 'late', 7, 6, 6)
        self.assertEqual(self.live.draft('A', 'R', 'GA', resume=True), first)
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual(book['pause_correction'], applied)
        self.assertEqual([entry['submission_id'] for entry in book['entries']], ['A', 'B'])
        self.live.restart()
        self.assertEqual(self.live.get('/read_book', book_id='book-R'), book)
        self.assertEqual(self.live.post('/seal_round', round_id='R'), book)
        self.assertEqual(self.register(expected=200), applied)
        resumed = self.live.draft('B', 'R', 'GB', resume=True)
        self.assertEqual(resumed['receipt'], book['entries'][1]['receipt'])
        self.assertEqual(self.live.judgment('B'), resumed)

    def test_close_before_unsigned_draft(self):
        prepare(self.live)
        self.register()
        self.live.checkpoint('R', 'sound')
        self.assertEqual(self.register(expected=200)['status'], 'applied')
        self.assert_receipt(self.live.draft('B', 'R', 'GB'), 'late', 7, 6, 6)

    def test_covering_range_while_pending(self):
        prepare(self.live)
        self.register()
        self.assertEqual(self.live.draft('B', 'R', 'GB')['status'], 'pending')
        self.live.advance('R', 8)
        self.live.checkpoint('R', 'sound')
        signed = self.live.draft('C', 'R', 'GC')
        self.assert_receipt(signed, 'late', 8, 4, 7)
        self.assertEqual(self.live.draft('B', 'R', 'GB', resume=True),
                         {'submission_id': 'B', 'received_beat': 7, 'status': 'pending'})
        self.assertEqual(self.register(expected=200)['status'], 'applied')
        self.assert_receipt(self.live.draft('B', 'R', 'GB', resume=True), 'late', 7, 6, 6)
        self.assertEqual(self.live.draft('C', 'R', 'GC', resume=True), signed)
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual([entry['submission_id'] for entry in book['entries']], ['A', 'B', 'C'])
        self.assertEqual(book['entries'][2]['receipt'], signed['receipt'])

    def test_all_running_report_rejects(self):
        first = prepare(self.live, sound_pauses=False)
        self.register()
        self.live.checkpoint('R', 'sound')
        rejected = self.register(expected=200)
        self.assertEqual(rejected['status'], 'rejected')
        self.assertEqual(self.live.draft('A', 'R', 'GA', resume=True), first)
        self.assert_receipt(self.live.draft('D', 'R', 'GD'), 'on_time', 7, 3, 3)

    def test_rejection_releases_pending_draft(self):
        prepare(self.live, sound_pauses=False)
        self.register()
        self.assertEqual(self.live.draft('B', 'R', 'GB')['status'], 'pending')
        self.live.checkpoint('R', 'sound')
        self.assertEqual(self.register(expected=200)['status'], 'rejected')
        self.assert_receipt(self.live.draft('B', 'R', 'GB', resume=True), 'on_time', 7, 3, 3)

    def test_draft_signed_before_case_is_protected(self):
        prepare(self.live)
        second = self.live.draft('B', 'R', 'GB')
        self.assert_receipt(second, 'on_time', 7, 1, 3)
        self.register()
        self.live.checkpoint('R', 'sound')
        self.assertEqual(self.register(expected=200)['status'], 'rejected')
        self.assertEqual(self.live.draft('B', 'R', 'GB', resume=True), second)

    def test_seal_blocked_only_by_review(self):
        prepare(self.live)
        self.register()
        closing = self.live.post('/seal_round', round_id='R')
        self.assertEqual(closing, {'round_id': 'R', 'status': 'pending', 'pending_ids': [],
                                   'pending_correction_id': 'C1'})
        self.live.checkpoint('R', 'sound')
        self.register(expected=200)
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual(book['pause_correction']['status'], 'applied')
        self.assertEqual([entry['submission_id'] for entry in book['entries']], ['A'])

    def test_original_report_still_accepted_after_applied(self):
        prepare(self.live)
        self.register()
        self.live.checkpoint('R', 'sound')
        self.register(expected=200)
        again = self.live.capture('R', 'lead')
        self.assertEqual(self.live.deliver(again), again)
        lead = self.live.status('R', 'lead')
        self.assertEqual([action['button_id'] for action in lead['actions']], ['L1', 'L2'])
        self.assertEqual(lead['delivered_through'], 7)

    def test_pending_case_survives_restart(self):
        prepare(self.live)
        self.register()
        self.live.restart()
        self.assertEqual(self.query()['status'], 'pending')
        self.live.checkpoint('R', 'sound')
        self.assertEqual(self.register(expected=200)['status'], 'applied')


class ReceiptFirstTests(CorrectionTestCase):
    policy = 'receipt_first'

    def test_duty_sample_chain(self):
        first = prepare(self.live)
        pending = self.register()
        self.assertEqual(pending, {**CASE, 'policy': 'receipt_first', 'status': 'pending'})
        self.assertEqual(self.query(), pending)
        second = self.live.draft('B', 'R', 'GB')
        self.assert_receipt(second, 'on_time', 7, 1, 3)
        self.live.checkpoint('R', 'sound')
        rejected = self.register(expected=200)
        self.assertEqual(rejected, {**CASE, 'policy': 'receipt_first', 'status': 'rejected'})
        self.assertEqual(self.live.draft('B', 'R', 'GB', resume=True), second)
        self.assertEqual(self.live.draft('A', 'R', 'GA', resume=True), first)
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual(book['pause_correction'], rejected)
        self.assertEqual([entry['receipt'] for entry in book['entries']],
                         [first['receipt'], second['receipt']])
        self.live.restart()
        self.assertEqual(self.live.get('/read_book', book_id='book-R'), book)
        self.assertEqual(self.register(expected=200), rejected)

    def test_close_before_unsigned_draft(self):
        prepare(self.live)
        self.register()
        self.live.checkpoint('R', 'sound')
        self.assertEqual(self.register(expected=200)['status'], 'applied')
        self.assert_receipt(self.live.draft('B', 'R', 'GB'), 'late', 7, 6, 6)


class CorrectionRequestTests(CorrectionTestCase):
    def test_unknown_references(self):
        prepare(self.live)
        self.assertEqual(self.query(expected=404, correction_id='ZZ')['error'], 'unknown_correction')
        self.assertEqual(self.register(expected=404, round_id='X')['error'], 'unknown_round')
        self.assertEqual(self.register(expected=404, seat='stage')['error'], 'unknown_seat')
        self.assertEqual(self.register(expected=404, pause_id='L9')['error'], 'unknown_button')
        self.assertEqual(self.register(expected=404, pause_id='S1')['error'], 'unknown_button')

    def test_notice_only_and_unpaired_buttons(self):
        prepare(self.live)
        notice = DeskAction('R', 'lead', 'N1', 5, 'pause')
        self.assertEqual(self.live.service.deliver_notice(notice), notice)
        self.assertEqual(self.register(expected=409, pause_id='N1')['error'], 'unconfirmed_button')
        self.assertEqual(self.register(expected=409, pause_id='L2', resume_id='L1')['error'],
                         'unpaired_buttons')
        self.assertEqual(self.register(expected=409, resume_id='L1')['error'], 'unpaired_buttons')

    def test_non_adjacent_pair(self):
        self.live.open_round('R', limit=3)
        for beat, button_id, kind in ((2, 'L1', 'pause'), (6, 'L2', 'resume'),
                                      (8, 'L3', 'pause'), (9, 'L4', 'resume')):
            self.live.advance('R', beat)
            self.live.press('R', 'lead', button_id, beat, kind)
        self.live.advance('R', 10)
        self.live.checkpoint('R', 'lead')
        self.assertEqual(self.register(expected=409, resume_id='L4')['error'], 'unpaired_buttons')
        applied = self.register(expected=200, pause_id='L3', resume_id='L4')
        self.assertEqual(applied['status'], 'applied')

    def test_case_conflicts(self):
        prepare(self.live)
        self.register()
        self.assertEqual(self.register(expected=409, correction_id='C2')['error'],
                         'correction_conflict')
        self.assertEqual(self.register(expected=409, pause_id='L2', resume_id='L1')['error'],
                         'correction_conflict')
        self.live.open_round('R2', limit=3)
        self.assertEqual(self.register(expected=409, round_id='R2')['error'],
                         'correction_conflict')
        self.live.checkpoint('R', 'sound')
        self.register(expected=200)
        self.assertEqual(self.register(expected=409, correction_id='C2')['error'],
                         'correction_conflict')

    def test_new_case_after_intake_stopped(self):
        self.live.open_round('R', limit=3)
        self.live.post('/seal_round', round_id='R')
        self.assertEqual(self.register(expected=409)['error'], 'intake_stopped')

    def test_invalid_identifiers(self):
        prepare(self.live)
        for fields in ({'correction_id': ''}, {'pause_id': '  '}, {'resume_id': '\n'}):
            with self.subTest(fields=fields):
                self.assertEqual(self.register(expected=400, **fields)['error'], 'invalid_request')
        self.assertEqual(self.live.post('/pause_correction', 400, round_id='R')['error'],
                         'invalid_request')


class CorrectionDayExampleTests(unittest.TestCase):
    def test_example_chains(self):
        with TemporaryDirectory(prefix='recital-example-') as directory, LiveService(directory) as live:
            replay_baseline(live)
        with TemporaryDirectory(prefix='recital-example-') as directory, LiveService(directory) as live:
            correction_first_chain(live)
        with TemporaryDirectory(prefix='recital-example-') as directory, \
                LiveService(directory, 'receipt_first') as live:
            receipt_first_chain(live)
