from closing.assemble import assemble_book
from closing.eligibility import collect_closing_entries
from closing.repository import BookRepository, book_view
from correction.repository import CorrectionRepository
from correction.review import correction_view
from rounds.lifecycle import stop_intake
from rounds.storage import write_transaction


def seal_round(connection, round_id: str, policy: str = 'correction_first') -> dict:
    with write_transaction(connection):
        stop_intake(connection, round_id)
        previous = BookRepository.find_by_round(connection, round_id)
        if previous is not None:
            return book_view(previous)
        eligibility = collect_closing_entries(connection, round_id)
        correction = CorrectionRepository.find_by_round(connection, round_id)
        if correction is not None and correction.status == 'pending':
            return {
                'round_id': round_id,
                'status': 'pending',
                'pending_ids': list(eligibility.pending_ids),
                'pending_correction_id': correction.correction_id,
            }
        if eligibility.pending_ids:
            return {'round_id': round_id, 'status': 'pending', 'pending_ids': list(eligibility.pending_ids)}
        closure = None if correction is None else correction_view(correction, policy)
        book = assemble_book(round_id, eligibility, closure)
        return book_view(BookRepository.insert(connection, book))
