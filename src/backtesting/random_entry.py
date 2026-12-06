"""Versioned deterministic random-entry control primitives.

This module creates a reproducible unique chronological candidate-time sample. It does not
create H1 signals, inspect market outcomes, or execute trades.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Literal, Sequence

Side = Literal["LONG", "SHORT"]
RNG_ALGORITHM = "splitmix64-v1"
SAMPLING_ALGORITHM = "partial-fisher-yates-sorted-v1"
DEFAULT_SAMPLE_SIZE = 1000
_MASK_64 = (1 << 64) - 1
_MODULUS_64 = 1 << 64
_GOLDEN_GAMMA = 0x9E3779B97F4A7C15
_MIX_1 = 0xBF58476D1CE4E5B9
_MIX_2 = 0x94D049BB133111EB


class SplitMix64:
    """Specified PRNG whose output is independent of Python's random module."""

    def __init__(self, seed: int) -> None:
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValueError("seed must be an integer")
        if not 0 <= seed <= _MASK_64:
            raise ValueError("seed must fit in an unsigned 64-bit integer")
        self._state = seed

    @property
    def state(self) -> int:
        return self._state

    def next_u64(self) -> int:
        self._state = (self._state + _GOLDEN_GAMMA) & _MASK_64
        value = self._state
        value = ((value ^ (value >> 30)) * _MIX_1) & _MASK_64
        value = ((value ^ (value >> 27)) * _MIX_2) & _MASK_64
        return (value ^ (value >> 31)) & _MASK_64

    def randbelow(self, upper_bound: int) -> int:
        """Return an unbiased integer in [0, upper_bound) using rejection sampling."""
        if isinstance(upper_bound, bool) or not isinstance(upper_bound, int):
            raise ValueError("upper_bound must be an integer")
        if not 1 <= upper_bound <= _MODULUS_64:
            raise ValueError("upper_bound must be in [1, 2**64]")
        limit = _MODULUS_64 - (_MODULUS_64 % upper_bound)
        while True:
            value = self.next_u64()
            if value < limit:
                return value % upper_bound


@dataclass(frozen=True, slots=True)
class RandomEntryPathPlan:
    path_index: int
    path_seed: int
    rng_algorithm: str
    candidate_order_ms: tuple[int, ...]
    sample_size: int
    sampling_algorithm: str
    candidate_universe_sha256: str
    selected_timestamps_sha256: str
    rng_state_after_sampling: int


def derive_path_seed(master_seed: int, path_index: int) -> int:
    """Derive a path seed from a canonical SHA-256 domain-separated label."""
    if isinstance(master_seed, bool) or not isinstance(master_seed, int):
        raise ValueError("master_seed must be an integer")
    if not 0 <= master_seed <= _MASK_64:
        raise ValueError("master_seed must fit in an unsigned 64-bit integer")
    if isinstance(path_index, bool) or not isinstance(path_index, int) or path_index < 0:
        raise ValueError("path_index must be a non-negative integer")
    label = f"{RNG_ALGORITHM}:{master_seed}:{path_index}".encode("ascii")
    return int.from_bytes(sha256(label).digest()[:8], byteorder="big", signed=False)


def _timestamps_sha256(timestamps: Sequence[int]) -> str:
    digest = sha256()
    for timestamp in timestamps:
        digest.update(timestamp.to_bytes(8, byteorder="big", signed=False))
    return digest.hexdigest()

def build_random_entry_path_plan(
    candidate_timestamps_ms: Sequence[int],
    *,
    master_seed: int,
    path_index: int,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
) -> RandomEntryPathPlan:
    """Uniformly sample unique candidate times without replacement, then sort.

    Partial Fisher-Yates selects exactly sample_size items from the frozen
    ascending candidate universe. Sorting restores market chronology before
    lifecycle processing. The RNG state continues into balanced side draws.
    """
    timestamps = tuple(candidate_timestamps_ms)
    previous = -1
    for timestamp in timestamps:
        if isinstance(timestamp, bool) or not isinstance(timestamp, int):
            raise ValueError("candidate timestamps must be integer epoch milliseconds")
        if timestamp < 0 or timestamp <= previous:
            raise ValueError("candidate timestamps must be non-negative and strictly increasing")
        previous = timestamp
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 1:
        raise ValueError("sample_size must be a positive integer")
    if sample_size > len(timestamps):
        raise ValueError("sample_size cannot exceed the candidate universe size")
    seed = derive_path_seed(master_seed, path_index)
    rng = SplitMix64(seed)
    selected = list(timestamps)
    for index in range(sample_size):
        swap_index = index + rng.randbelow(len(selected) - index)
        selected[index], selected[swap_index] = selected[swap_index], selected[index]
    chronological_sample = tuple(sorted(selected[:sample_size]))
    return RandomEntryPathPlan(
        path_index=path_index, path_seed=seed, rng_algorithm=RNG_ALGORITHM,
        candidate_order_ms=chronological_sample, sample_size=sample_size,
        sampling_algorithm=SAMPLING_ALGORITHM,
        candidate_universe_sha256=_timestamps_sha256(timestamps),
        selected_timestamps_sha256=_timestamps_sha256(chronological_sample),
        rng_state_after_sampling=rng.state,
    )

def next_candidate_after(
    plan: RandomEntryPathPlan,
    *,
    cursor: int,
    strictly_after_ms: int,
    previous_candidate_ms: int | None = None,
) -> tuple[int, int] | None:
    """Return a candidate later than both prior processing and prior exit.

    The sampled candidate list is already chronological. A rejected candidate
    still advances the chronological floor; previous_candidate_ms remains an
    explicit defensive guard for separate processing state.
    """
    if isinstance(cursor, bool) or not isinstance(cursor, int):
        raise ValueError("cursor must be an integer")
    if not 0 <= cursor <= len(plan.candidate_order_ms):
        raise ValueError("cursor is outside the candidate sample")
    if isinstance(strictly_after_ms, bool) or not isinstance(strictly_after_ms, int):
        raise ValueError("strictly_after_ms must be an integer")
    if strictly_after_ms < -1:
        raise ValueError("strictly_after_ms must be at least -1")
    if previous_candidate_ms is not None and (
        isinstance(previous_candidate_ms, bool)
        or not isinstance(previous_candidate_ms, int)
        or previous_candidate_ms < 0
    ):
        raise ValueError("previous_candidate_ms must be a non-negative integer")
    chronological_floor = max(
        strictly_after_ms,
        previous_candidate_ms if previous_candidate_ms is not None else -1,
    )
    while cursor < len(plan.candidate_order_ms):
        timestamp = plan.candidate_order_ms[cursor]
        cursor += 1
        if timestamp > chronological_floor:
            return timestamp, cursor
    return None


def next_balanced_side(
    rng: SplitMix64,
    *,
    long_count: int,
    short_count: int,
) -> Side:
    """Randomize when balanced; otherwise select the currently underrepresented side."""
    for name, count in (("long_count", long_count), ("short_count", short_count)):
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(f"{name} must be a non-negative integer")
    if long_count == short_count:
        return "LONG" if rng.randbelow(2) == 0 else "SHORT"
    return "LONG" if long_count < short_count else "SHORT"
