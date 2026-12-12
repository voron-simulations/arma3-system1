import itertools

import pytest

import sqf_mirror
from finetune import question
from finetune.scenario import Label


def test_question_is_the_sqf_one():
    instructions, options = sqf_mirror.sqf_question()
    assert question.INSTRUCTIONS == instructions
    assert question.service_questions()["choice"]["criteria"] == {
        k: options[k] for k in sorted(options)
    }
    assert list(question.criteria(reverse=True)) == sorted(options, reverse=True)
    assert question.internal_question() == {
        "t": "choice",
        "ins": instructions,
        "crit": question.criteria(),
    }


def test_label_index_follows_service_order():
    assert [
        question.label_index(label)
        for label in (Label.CONTINUE, Label.FLANK, Label.RETREAT)
    ] == [0, 1, 2]


@pytest.mark.parametrize("order", list(itertools.permutations(range(3))))
def test_marker_index_points_at_the_label(order):
    for label in Label:
        idx = question.label_index(label)
        # The marker build_sequence emits at position j introduces option order[j].
        assert order[question.marker_index(order, idx)] == idx
