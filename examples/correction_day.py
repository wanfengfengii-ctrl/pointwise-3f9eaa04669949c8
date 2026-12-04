import json
from tempfile import TemporaryDirectory

from examples.replay import require_equal
from tests.http_fixture import LiveService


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
    require_equal("issued receipts in book", [entry["receipt"] for entry in book["entries"]],
                  [first["receipt"], second["receipt"]])
    live.restart()
    require_equal("book after restart", live.get("/read_book", book_id=book["book_id"]), book)
    require_equal("A after restart", live.draft("A", "R", "GA", resume=True), first)
    require_equal("B after restart", live.draft("B", "R", "GB", resume=True), second)
    return {"A": first, "B": second, "book": book}


def main():
    with TemporaryDirectory(prefix="recital-correction-input-") as directory, LiveService(directory) as live:
        print(json.dumps(replay_baseline(live), ensure_ascii=False))


if __name__ == "__main__":
    main()
