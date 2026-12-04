from dataclasses import dataclass


@dataclass(frozen=True)
class CorrectionRecord:
    correction_id: str
    round_id: str
    seat: str
    pause_id: str
    resume_id: str
    pause_beat: int
    resume_beat: int
    status: str


def _correction_from_row(row) -> CorrectionRecord | None:
    if row is None:
        return None
    return CorrectionRecord(
        row['correction_id'], row['round_id'], row['seat'], row['pause_id'], row['resume_id'],
        int(row['pause_beat']), int(row['resume_beat']), row['status'],
    )


class CorrectionRepository:
    @staticmethod
    def initialize(connection) -> None:
        connection.execute('''
            CREATE TABLE IF NOT EXISTS corrections (
                correction_id TEXT PRIMARY KEY NOT NULL,
                round_id TEXT UNIQUE NOT NULL REFERENCES rounds (round_id),
                seat TEXT NOT NULL CHECK (seat IN ('lead', 'sound')),
                pause_id TEXT NOT NULL,
                resume_id TEXT NOT NULL,
                pause_beat TEXT NOT NULL,
                resume_beat TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('pending', 'applied', 'rejected'))
            )
        ''')

    @staticmethod
    def find(connection, correction_id: str) -> CorrectionRecord | None:
        row = connection.execute('''
            SELECT * FROM corrections WHERE correction_id = ?
        ''', (correction_id,)).fetchone()
        return _correction_from_row(row)

    @staticmethod
    def find_by_round(connection, round_id: str) -> CorrectionRecord | None:
        row = connection.execute('''
            SELECT * FROM corrections WHERE round_id = ?
        ''', (round_id,)).fetchone()
        return _correction_from_row(row)

    @staticmethod
    def insert(connection, record: CorrectionRecord) -> CorrectionRecord:
        connection.execute('''
            INSERT INTO corrections
                (correction_id, round_id, seat, pause_id, resume_id, pause_beat, resume_beat, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            record.correction_id, record.round_id, record.seat, record.pause_id, record.resume_id,
            str(record.pause_beat), str(record.resume_beat), record.status,
        ))
        return record

    @staticmethod
    def set_status(connection, correction_id: str, status: str) -> CorrectionRecord:
        connection.execute('''
            UPDATE corrections SET status = ? WHERE correction_id = ?
        ''', (status, correction_id))
        return CorrectionRepository.find(connection, correction_id)
