from src.backtesting.random_entry import (
    RNG_ALGORITHM,
    SplitMix64,
    build_random_entry_path_plan,
    derive_path_seed,
    next_balanced_side,
    next_candidate_after,
)


def test_splitmix64_v1_matches_reference_vector():
    rng = SplitMix64(20261206)
    assert [rng.next_u64() for _ in range(5)] == [
        4170266235569831919,
        15858231677116786406,
        15507172059968204199,
        16491998818333088661,
        14184320946602196008,
    ]


def test_path_plan_uses_reproducible_fisher_yates_permutation():
    plan = build_random_entry_path_plan(
        [1000, 2000, 3000, 4000, 5000], master_seed=20261206, path_index=0
    )
    assert plan.rng_algorithm == RNG_ALGORITHM == "splitmix64-v1"
    assert plan.path_seed == 5363765248365439843
    assert plan.candidate_order_ms == (1000, 3000, 5000, 2000, 4000)
    assert plan == build_random_entry_path_plan(
        [1000, 2000, 3000, 4000, 5000], master_seed=20261206, path_index=0
    )


def test_path_seeds_are_deterministic_and_distinct():
    assert derive_path_seed(20261206, 0) == 5363765248365439843
    assert derive_path_seed(20261206, 1) == 1943434238514878011
    assert derive_path_seed(20261206, 1) != derive_path_seed(20261206, 0)
    assert derive_path_seed(20261206, 1) == derive_path_seed(20261206, 1)


def test_next_candidate_skips_timestamps_not_after_previous_exit():
    plan = build_random_entry_path_plan(
        [1000, 2000, 3000, 4000, 5000], master_seed=20261206, path_index=0
    )
    selected = next_candidate_after(plan, cursor=0, strictly_after_ms=2500)
    assert selected == (3000, 2)
    assert next_candidate_after(
        plan, cursor=selected[1], strictly_after_ms=4000
    ) == (5000, 3)


def test_next_candidate_returns_none_when_no_later_timestamp_exists():
    plan = build_random_entry_path_plan(
        [1000, 2000, 3000], master_seed=20261206, path_index=0
    )
    assert next_candidate_after(plan, cursor=0, strictly_after_ms=3000) is None


def test_balanced_side_assignment_never_exceeds_one_trade_imbalance():
    rng = SplitMix64(20261206)
    long_count = 0
    short_count = 0
    for _ in range(101):
        side = next_balanced_side(rng, long_count=long_count, short_count=short_count)
        if side == "LONG":
            long_count += 1
        else:
            short_count += 1
        assert abs(long_count - short_count) <= 1
    assert long_count + short_count == 101


def test_candidate_universe_must_be_strictly_increasing_and_unique():
    import pytest

    for timestamps in ([2, 1], [1, 1], [-1, 2], [1, True], [1, 2.0]):
        with pytest.raises(ValueError):
            build_random_entry_path_plan(
                timestamps, master_seed=20261206, path_index=0
            )


def test_invalid_seeds_and_cursors_fail_closed():
    import pytest

    with pytest.raises(ValueError):
        derive_path_seed(-1, 0)
    with pytest.raises(ValueError):
        derive_path_seed(1, -1)
    plan = build_random_entry_path_plan([1000], master_seed=20261206, path_index=0)
    with pytest.raises(ValueError):
        next_candidate_after(plan, cursor=2, strictly_after_ms=0)



def test_candidate_order_never_moves_backwards_after_rejected_candidate():
    plan = build_random_entry_path_plan(
        [1000, 2000, 3000, 4000, 5000], master_seed=20261206, path_index=0
    )
    first = next_candidate_after(plan, cursor=0, strictly_after_ms=0)
    assert first == (1000, 1)
    second = next_candidate_after(
        plan, cursor=first[1], strictly_after_ms=0,
        previous_candidate_ms=first[0],
    )
    assert second == (3000, 2)
    third = next_candidate_after(
        plan, cursor=second[1], strictly_after_ms=0,
        previous_candidate_ms=second[0],
    )
    assert third == (5000, 3)
    # The next permutation element is 2000; it must be skipped because
    # candidate 5000 was already processed, even if the previous trade exited earlier.
    fourth = next_candidate_after(
        plan, cursor=third[1], strictly_after_ms=1500,
        previous_candidate_ms=third[0],
    )
    assert fourth is None
