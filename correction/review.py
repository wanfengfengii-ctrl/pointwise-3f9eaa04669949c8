from correction.repository import CorrectionRecord, CorrectionRepository
from desks.repository import DeliveredEvidenceRepository, require_seat
from intake.repository import SubmissionRepository
from judging.coverage import collect_coverage
from judging.decision import classify_time_range
from judging.receipts import find_first_receipt
from judging.timing import effective_time_range
from rounds.config import require_identifier
from rounds.lifecycle import require_accepting
from rounds.repository import RoundRecord, RoundRepository


POLICIES = ('correction_first', 'receipt_first')


class UnknownCorrection(LookupError):
    pass


class UnknownButton(LookupError):
    pass


class UnconfirmedButton(ValueError):
    pass


class UnpairedButtons(ValueError):
    pass


class CorrectionConflict(ValueError):
    pass


def correction_view(record: CorrectionRecord, policy: str) -> dict:
    return {
        'round_id': record.round_id,
        'correction_id': record.correction_id,
        'seat': record.seat,
        'pause_id': record.pause_id,
        'resume_id': record.resume_id,
        'policy': policy,
        'status': record.status,
    }


def _require_confirmed_pair(connection, record: RoundRecord, seat: str, pause_id: str, resume_id: str):
    round_id = record.config.round_id
    checkpoint = DeliveredEvidenceRepository.find(connection, round_id, seat)
    actions = () if checkpoint is None else checkpoint.actions
    confirmed = {action.button_id: action for action in actions}
    for button_id in (pause_id, resume_id):
        if button_id in confirmed:
            continue
        notice = DeliveredEvidenceRepository.find_notice(connection, round_id, seat, button_id)
        if notice is not None:
            raise UnconfirmedButton(f'button {button_id} is only known by an isolated notice')
        raise UnknownButton(f'the center has not confirmed button {button_id}')
    pause = confirmed[pause_id]
    resume = confirmed[resume_id]
    order = [action.button_id for action in actions]
    adjacent = (pause.kind == 'pause' and resume.kind == 'resume'
                and order.index(pause_id) + 1 < len(order)
                and order[order.index(pause_id) + 1] == resume_id)
    if not adjacent:
        raise UnpairedButtons('the confirmed buttons are not an adjacent pause and resume')
    return pause, resume


def _process(connection, record: RoundRecord, correction: CorrectionRecord) -> CorrectionRecord:
    if correction.status != 'pending':
        return correction
    guaranteed = True
    for submission in SubmissionRepository.list_for_round(connection, record.config.round_id):
        receipt = find_first_receipt(connection, submission.request.submission_id)
        if receipt is None:
            continue
        coverage = collect_coverage(connection, record, submission.received_beat, correction)
        status = classify_time_range(effective_time_range(coverage), record.config.limit)
        if status == 'pending':
            guaranteed = False
        elif status != receipt.status:
            return CorrectionRepository.set_status(connection, correction.correction_id, 'rejected')
    if guaranteed:
        return CorrectionRepository.set_status(connection, correction.correction_id, 'applied')
    return correction


def register_or_process(connection, round_id, correction_id, seat, pause_id, resume_id) -> CorrectionRecord:
    require_identifier(correction_id, 'correction_id')
    require_identifier(pause_id, 'pause_id')
    require_identifier(resume_id, 'resume_id')
    require_seat(seat)
    record = RoundRepository.require(connection, round_id)
    existing = CorrectionRepository.find(connection, correction_id)
    if existing is not None:
        if (existing.round_id != record.config.round_id or existing.seat != seat
                or existing.pause_id != pause_id or existing.resume_id != resume_id):
            raise CorrectionConflict('this correction ID already identifies another request')
        return _process(connection, record, existing)
    require_accepting(record)
    if CorrectionRepository.find_by_round(connection, record.config.round_id) is not None:
        raise CorrectionConflict('this round already has a pause correction review')
    pause, resume = _require_confirmed_pair(connection, record, seat, pause_id, resume_id)
    correction = CorrectionRepository.insert(connection, CorrectionRecord(
        correction_id, record.config.round_id, seat, pause_id, resume_id,
        pause.beat, resume.beat, 'pending',
    ))
    return _process(connection, record, correction)


def read_correction(connection, correction_id) -> CorrectionRecord:
    require_identifier(correction_id, 'correction_id')
    record = CorrectionRepository.find(connection, correction_id)
    if record is None:
        raise UnknownCorrection(f'unknown correction {correction_id}')
    return record
