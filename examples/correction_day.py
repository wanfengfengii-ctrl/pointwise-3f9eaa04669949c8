import json
from tempfile import TemporaryDirectory

from examples.replay import require_equal
from tests.http_fixture import LiveService


CASE = {"round_id": "R", "correction_id": "C1", "seat": "lead", "pause_id": "L1", "resume_id": "L2"}


def prepare(live, sound_pauses=True):
    """Reach beat 7 with A signed and the sound report delayed."""
    live.open_round("R", limit=3)
    live.hold("R", "sound")
    live.advance("R", 2)
    live.checkpoint("R", "sound", through=1)
    live.press("R", "lead", "L1", 2, "pause")
    if sound_pauses:
        live.press("R", "sound", "S1", 2, "pause")
        live.advance("R", 3)
        live.press("R", "sound", "S2", 3, "resume")
    live.advance("R", 4)
    first = live.draft("A", "R", "GA")
    live.advance("R", 6)
    live.press("R", "lead", "L2", 6, "resume")
    live.advance("R", 7)
    live.checkpoint("R", "lead")
    return first


def replay_baseline(live):
    first = prepare(live)
    second = live.draft("B", "R", "GB")
    for result, beat, bounds in ((first, 4, (1, 2)), (second, 7, (1, 3))):
        require_equal("intake beat", result["received_beat"], beat)
        require_equal("ordinary decision", result["status"], "on_time")
        receipt = result["receipt"]
        require_equal("issued bounds", (receipt["minimum_beats"], receipt["maximum_beats"]), bounds)
    live.checkpoint("R", "sound")
    require_equal("sound arrival", live.status("R", "sound")["delivered_through"], 7)
    book = live.post("/seal_round", round_id="R")
    require_equal("ordinary book has no review", "pause_correction" in book, False)
    require_equal("issued receipts in book", [entry["receipt"] for entry in book["entries"]],
                  [first["receipt"], second["receipt"]])
    live.restart()
    require_equal("book after restart", live.get("/read_book", book_id=book["book_id"]), book)
    require_equal("A after restart", live.draft("A", "R", "GA", resume=True), first)
    require_equal("B after restart", live.draft("B", "R", "GB", resume=True), second)
    return {"A": first, "B": second, "book": book}


def _receipt_bounds(result):
    receipt = result["receipt"]
    return result["status"], receipt["minimum_beats"], receipt["maximum_beats"]


def correction_first_chain(live):
    """The PAUSE_CORRECTION.md duty sample under the correction-first policy."""
    first = prepare(live)
    pending = live.post("/pause_correction", 202, **CASE)
    require_equal("registered case", pending, {**CASE, "policy": "correction_first", "status": "pending"})
    require_equal("read-only query", live.get("/pause_correction", 202, correction_id="C1"), pending)
    held = live.draft("B", "R", "GB")
    require_equal("B held while the review is pending", held,
                  {"submission_id": "B", "received_beat": 7, "status": "pending"})
    closing = live.post("/seal_round", round_id="R")
    require_equal("closing lists the pending review", closing,
                  {"round_id": "R", "status": "pending", "pending_ids": ["B"],
                   "pending_correction_id": "C1"})
    live.checkpoint("R", "sound")
    require_equal("a late report does not close the case",
                  live.get("/pause_correction", 202, correction_id="C1"), pending)
    applied = live.post("/pause_correction", 200, **CASE)
    require_equal("review applied", applied, {**pending, "status": "applied"})
    second = live.draft("B", "R", "GB", resume=True)
    require_equal("B judged with the corrected deduction", _receipt_bounds(second), ("late", 6, 6))
    require_equal("A re-issued as-is", live.draft("A", "R", "GA", resume=True), first)
    book = live.post("/seal_round", round_id="R")
    require_equal("book keeps the review closure", book["pause_correction"], applied)
    require_equal("book order", [entry["submission_id"] for entry in book["entries"]], ["A", "B"])
    live.restart()
    require_equal("book after restart", live.get("/read_book", book_id=book["book_id"]), book)
    require_equal("closed case re-claimed after restart", live.post("/pause_correction", 200, **CASE),
                  applied)
    return {"A": first, "B": second, "case": applied, "book": book}


def receipt_first_chain(live):
    """The PAUSE_CORRECTION.md duty sample under the receipt-first policy."""
    first = prepare(live)
    pending = live.post("/pause_correction", 202, **CASE)
    require_equal("registered case", pending, {**CASE, "policy": "receipt_first", "status": "pending"})
    second = live.draft("B", "R", "GB")
    require_equal("B signed with the original deduction", _receipt_bounds(second), ("on_time", 1, 3))
    live.checkpoint("R", "sound")
    rejected = live.post("/pause_correction", 200, **CASE)
    require_equal("review rejected", rejected, {**pending, "status": "rejected"})
    require_equal("B re-issued as-is", live.draft("B", "R", "GB", resume=True), second)
    require_equal("A re-issued as-is", live.draft("A", "R", "GA", resume=True), first)
    book = live.post("/seal_round", round_id="R")
    require_equal("book keeps the review closure", book["pause_correction"], rejected)
    require_equal("book order", [entry["submission_id"] for entry in book["entries"]], ["A", "B"])
    live.restart()
    require_equal("book after restart", live.get("/read_book", book_id=book["book_id"]), book)
    return {"A": first, "B": second, "case": rejected, "book": book}


def main():
    with TemporaryDirectory(prefix="recital-correction-") as directory, LiveService(directory) as live:
        ordinary = replay_baseline(live)
    with TemporaryDirectory(prefix="recital-correction-") as directory, LiveService(directory) as live:
        correction_first = correction_first_chain(live)
    with TemporaryDirectory(prefix="recital-correction-") as directory, \
            LiveService(directory, "receipt_first") as live:
        receipt_first = receipt_first_chain(live)
    print(json.dumps({
        "ordinary_round": ordinary,
        "correction_first": correction_first,
        "receipt_first": receipt_first,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
