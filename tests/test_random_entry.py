from src.backtesting.random_entry import (
    DEFAULT_SAMPLE_SIZE,
    RNG_ALGORITHM,
    SAMPLING_ALGORITHM,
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


def test_path_plan_samples_without_replacement_and_sorts_chronologically():
    candidates = [1000, 2000, 3000, 4000, 5000]
    plan = build_random_entry_path_plan(
        candidates, master_seed=20261206, path_index=0, sample_size=3
    )
    assert plan.rng_algorithm == RNG_ALGORITHM == "splitmix64-v1"
    assert plan.sampling_algorithm == SAMPLING_ALGORITHM == "partial-fisher-yates-sorted-v1"
    assert plan.path_seed == 5363765248365439843
    assert plan.candidate_order_ms == (1000, 3000, 4000)
    assert plan.sample_size == 3
    assert len(plan.candidate_universe_sha256) == 64
    assert len(plan.selected_timestamps_sha256) == 64
    assert plan.rng_state_after_sampling == 2672421558915932066
    assert plan == build_random_entry_path_plan(
        candidates, master_seed=20261206, path_index=0, sample_size=3
    )


def test_default_path_sample_size_is_exactly_one_thousand():
    plan = build_random_entry_path_plan(list(range(1, 2001)), master_seed=20261206, path_index=7)
    assert plan.sample_size == DEFAULT_SAMPLE_SIZE == 1000
    assert len(plan.candidate_order_ms) == 1000
    assert len(set(plan.candidate_order_ms)) == 1000
    assert tuple(sorted(plan.candidate_order_ms)) == plan.candidate_order_ms


def test_each_path_has_a_distinct_reproducible_random_sample():
    candidates = list(range(1, 1001))
    first = build_random_entry_path_plan(candidates, master_seed=20261206, path_index=0, sample_size=100)
    second = build_random_entry_path_plan(candidates, master_seed=20261206, path_index=1, sample_size=100)
    assert first.candidate_order_ms != second.candidate_order_ms
    assert first.selected_timestamps_sha256 != second.selected_timestamps_sha256
    assert first.candidate_universe_sha256 == second.candidate_universe_sha256


def test_path_seeds_are_deterministic_and_distinct():
    assert derive_path_seed(20261206, 0) == 5363765248365439843
    assert derive_path_seed(20261206, 1) == 1943434238514878011
    assert derive_path_seed(20261206, 1) != derive_path_seed(20261206, 0)
    assert derive_path_seed(20261206, 1) == derive_path_seed(20261206, 1)


def test_next_candidate_skips_timestamps_not_after_previous_exit():
    plan = build_random_entry_path_plan(
        [1000, 2000, 3000, 4000, 5000], master_seed=20261206, path_index=0, sample_size=5
    )
    selected = next_candidate_after(plan, cursor=0, strictly_after_ms=2500)
    assert selected == (3000, 3)
    assert next_candidate_after(
        plan, cursor=selected[1], strictly_after_ms=4000
    ) == (5000, 5)


def test_next_candidate_returns_none_when_no_later_timestamp_exists():
    plan = build_random_entry_path_plan(
        [1000, 2000, 3000], master_seed=20261206, path_index=0, sample_size=3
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
                timestamps, master_seed=20261206, path_index=0, sample_size=1
            )


def test_invalid_seeds_and_cursors_fail_closed():
    import pytest

    with pytest.raises(ValueError):
        derive_path_seed(-1, 0)
    with pytest.raises(ValueError):
        derive_path_seed(1, -1)
    plan = build_random_entry_path_plan([1000], master_seed=20261206, path_index=0, sample_size=1)
    with pytest.raises(ValueError):
        next_candidate_after(plan, cursor=2, strictly_after_ms=0)



def test_candidates_are_processed_chronologically_even_after_rejection():
    plan = build_random_entry_path_plan(
        [1000, 2000, 3000, 4000, 5000], master_seed=20261206,
        path_index=0, sample_size=3,
    )
    first = next_candidate_after(plan, cursor=0, strictly_after_ms=0)
    assert first is not None
    second = next_candidate_after(
        plan, cursor=first[1], strictly_after_ms=0,
        previous_candidate_ms=first[0],
    )
    assert second is not None and second[0] > first[0]
    third = next_candidate_after(
        plan, cursor=second[1], strictly_after_ms=0,
        previous_candidate_ms=second[0],
    )
    assert third is not None and third[0] > second[0]
    assert next_candidate_after(
        plan, cursor=third[1], strictly_after_ms=0,
        previous_candidate_ms=third[0],
    ) is None


def test_sample_size_larger_than_universe_fails_closed():
    import pytest
    with pytest.raises(ValueError, match="cannot exceed"):
        build_random_entry_path_plan([1000, 2000], master_seed=20261206, path_index=0, sample_size=3)


def test_default_sample_size_requires_at_least_one_thousand_candidates():
    import pytest
    with pytest.raises(ValueError, match="cannot exceed"):
        build_random_entry_path_plan(list(range(999)), master_seed=20261206, path_index=0)


def test_selected_timestamp_hash_matches_exact_sorted_selection():
    from hashlib import sha256
    plan = build_random_entry_path_plan(list(range(1000, 11000, 1000)), master_seed=20261206, path_index=0, sample_size=5)
    expected = sha256(b"".join(x.to_bytes(8, "big") for x in plan.candidate_order_ms)).hexdigest()
    assert plan.selected_timestamps_sha256 == expected



def test_sampling_is_not_systematically_biased_to_late_timestamps():
    candidates = tuple(range(10_000, 20_000, 1_000))
    counts = {timestamp: 0 for timestamp in candidates}
    for path_index in range(1000):
        plan = build_random_entry_path_plan(
            candidates,
            master_seed=20261206,
            path_index=path_index,
            sample_size=1,
        )
        counts[plan.candidate_order_ms[0]] += 1
    assert all(70 <= count <= 130 for count in counts.values())
