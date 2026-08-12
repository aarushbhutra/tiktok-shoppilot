from scripts.read_rps_smoke import percentile


def test_percentile_uses_the_upper_rank_for_capacity_reporting() -> None:
    assert percentile([], 0.95) == 0
    assert percentile([1, 2, 3, 4, 5], 0.95) == 5
    assert percentile([5, 1, 3, 2, 4], 0.5) == 3
