from tools.research_results.run_h1_validation import (
    FOLD_BOUNDARIES_MS,
    VALIDATION_END_MS,
    VALIDATION_START_MS,
)


def test_walk_forward_boundaries_match_frozen_utc_calendar_schedule():
    assert FOLD_BOUNDARIES_MS == (
        1_764_979_200_000,  # 2025-12-06T00:00:00Z
        1_767_657_600_000,  # 2026-01-06T00:00:00Z
        1_770_336_000_000,  # 2026-02-06T00:00:00Z
        1_772_755_200_000,  # 2026-03-06T00:00:00Z
        1_775_433_600_000,  # 2026-04-06T00:00:00Z
        1_778_025_600_000,  # 2026-05-06T00:00:00Z
        1_780_704_000_000,  # 2026-06-06T00:00:00Z
    )
    assert FOLD_BOUNDARIES_MS[0] == VALIDATION_START_MS
    assert FOLD_BOUNDARIES_MS[-1] == VALIDATION_END_MS
    assert all(
        right > left and left % 900_000 == 0 and right % 900_000 == 0
        for left, right in zip(FOLD_BOUNDARIES_MS, FOLD_BOUNDARIES_MS[1:])
    )
