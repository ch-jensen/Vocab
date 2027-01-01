from fsrs import Rating

from vocab.answers import (AnswerResult, check_answer, edit_distance, normalize,
                           ms_per_letter, rating_for, reference_time, split_glosses)


def test_split_glosses():
    assert split_glosses("say; speak, tell") == ["say", "speak", "tell"]
    assert split_glosses("") == []


def test_normalize():
    assert normalize("god(s)") == "god"
    assert normalize("  To Say! ") == "say"
    assert normalize("<object marker>") == "object marker"
    assert normalize("the") == "the"          # a gloss that is only an article stays
    assert normalize("the man") == "man"


def test_edit_distance():
    assert edit_distance("kitten", "sitting") == 3
    assert edit_distance("house", "huose") == 1   # transposition
    assert edit_distance("", "abc") == 3


def test_check_answer_exact_and_variants():
    glosses = split_glosses("say; speak")
    assert check_answer("speak", glosses) == AnswerResult(True, False, "speak")
    assert check_answer("to say", glosses).correct
    assert not check_answer("", glosses).correct
    assert not check_answer("go", glosses).correct


def test_check_answer_typos():
    r = check_answer("hosue", ["house"])
    assert r.correct and r.typo
    assert not check_answer("hat", ["cat"]).correct     # too short for a typo
    assert check_answer("brothre", ["brother"]).typo


def test_rating_for():
    ok = AnswerResult(True)
    ref = 6000
    assert rating_for(AnswerResult(False), 1000, ref) == Rating.Again
    assert rating_for(AnswerResult(True, True), 1000, ref) == Rating.Hard
    assert rating_for(ok, 20000, ref) == Rating.Hard
    assert rating_for(ok, 5000, ref) == Rating.Good
    assert rating_for(ok, 2000, ref) == Rating.Easy
    assert rating_for(ok, 2000, ref, is_new=True) == Rating.Good


def test_reference_time():
    assert reference_time([(1000, 5)] * 5, 5) == 6000        # too little history: default
    assert reference_time([], 9) == 7000 and reference_time([], 1) == 5000
    assert reference_time([(3000, 4)] * 20, 4) == 3000
    assert reference_time([(3000, 4)] * 20, 8) == 4000       # time per letter: default so far
    assert reference_time([(100, 5)] * 20, 5) == 2000        # clamped
    assert reference_time([(3000, 4)] * 20, 500) == 20000


def test_long_answers_get_more_time():
    """The time each letter takes is learned from the answers; long pauses don't disturb it."""
    history = [(1500 + 300 * n + wait, n) for n in range(2, 16) for wait in (0, 400, 800, 30000)]
    assert abs(ms_per_letter(history) - 300) < 20
    short, long = reference_time(history, 3), reference_time(history, 14)
    assert abs((long - short) - 11 * 300) < 250
    ok = AnswerResult(True)
    # As slow as 2 x a short answer's time is normal for a long one, and as fast is quick.
    assert rating_for(ok, int(2.1 * short), short) == Rating.Hard
    assert rating_for(ok, int(2.1 * short), long) == Rating.Good
    assert rating_for(ok, int(0.55 * long), long) == Rating.Easy
    assert rating_for(ok, int(0.55 * long), short) != Rating.Easy
