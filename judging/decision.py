from decimal import Decimal

from correction.repository import CorrectionRepository
from intake.repository import Submission
from judging.coverage import collect_coverage
from judging.receipts import issue_first_receipt
from judging.repository import JudgmentRecord, JudgmentRepository
from judging.timing import EffectiveTimeRange, effective_time_range
from rounds.repository import RoundRecord


def classify_time_range(bounds: EffectiveTimeRange, limit: Decimal) -> str:
    if bounds.maximum <= limit:
        return 'on_time'
    if bounds.minimum > limit:
        return 'late'
    return 'pending'


def _interpret(connection, record: RoundRecord, received_beat: int, correction=None):
    bounds = effective_time_range(collect_coverage(connection, record, received_beat, correction))
    return classify_time_range(bounds, record.config.limit), bounds


def decide_submission(connection, record: RoundRecord, submission: Submission,
                      policy: str = 'correction_first') -> JudgmentRecord:
    submission_id = submission.request.submission_id
    received_beat = submission.received_beat
    existing = JudgmentRepository.ensure_pending(connection, submission_id, received_beat)
    if existing.receipt is not None:
        return existing
    correction = CorrectionRepository.find_by_round(connection, record.config.round_id)
    if correction is not None and correction.status == 'pending' and policy == 'correction_first':
        original_status, original = _interpret(connection, record, received_beat)
        corrected_status, corrected = _interpret(connection, record, received_beat, correction)
        if original_status == 'pending' or original_status != corrected_status:
            return existing
        return issue_first_receipt(
            connection, submission_id, received_beat, original_status,
            min(original.minimum, corrected.minimum), max(original.maximum, corrected.maximum),
        )
    applied = correction if correction is not None and correction.status == 'applied' else None
    status, bounds = _interpret(connection, record, received_beat, applied)
    if status == 'pending':
        return existing
    return issue_first_receipt(connection, submission_id, received_beat, status,
                               bounds.minimum, bounds.maximum)
