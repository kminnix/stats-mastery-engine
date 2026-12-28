"""Thread-safe dual-stream seeded RNG for same-prompt / same-or-different-numbers generation."""

from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import random as _stdlib_random
import secrets
from typing import Any, Dict, Iterator, Optional, Tuple


VALID_VARIATION_MODES = (
    "random",
    "same_prompt_diff_numbers",
    "same_prompt_same_numbers",
)

_MAX_SAFE_SEED = (1 << 53) - 1


def normalize_variation_mode(value: Any) -> str:
    return value if value in VALID_VARIATION_MODES else "random"


def normalize_seed(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    if 1 <= parsed <= _MAX_SAFE_SEED:
        return parsed
    return None


def fresh_seed() -> int:
    return secrets.randbelow(900_000_000) + 100_000_000


def derive_seed(base_seed: int, *parts: Any) -> int:
    payload = f"{int(base_seed)}|{'|'.join(str(p) for p in parts)}"
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    return (int.from_bytes(digest[:8], "big") % 900_000_000) + 100_000_000


def _is_pure_numeric_value(val: Any) -> bool:
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return True
    if isinstance(val, (tuple, list)) and len(val) > 0:
        return all(_is_pure_numeric_value(x) for x in val)
    return False


def _is_numeric_choice_sequence(seq: Any) -> bool:
    if isinstance(seq, range):
        return len(seq) > 0
    if isinstance(seq, (str, bytes)) or not hasattr(seq, "__len__") or len(seq) == 0:
        return False
    return all(_is_pure_numeric_value(item) for item in seq)


class _DualStreamRng:
    def __init__(self, prompt_seed: int, number_seed: int):
        self.base_prompt_seed = int(prompt_seed)
        self.base_number_seed = int(number_seed)
        self.prompt_rng = _stdlib_random.Random(self.base_prompt_seed)
        self.number_rng = _stdlib_random.Random(self.base_number_seed)
        self._phase_counts: Dict[str, int] = {}

    def enter_phase(self, phase: str) -> None:
        count = self._phase_counts.get(phase, 0) + 1
        self._phase_counts[phase] = count
        self.prompt_rng = _stdlib_random.Random(
            derive_seed(self.base_prompt_seed, "phase", phase, count)
        )

    def choice(self, seq: Any) -> Any:
        if _is_numeric_choice_sequence(seq):
            return self.number_rng.choice(seq)
        return self.prompt_rng.choice(seq)

    def random(self) -> float:
        return self.prompt_rng.random()

    def randint(self, a: int, b: int) -> int:
        return self.number_rng.randint(a, b)

    def randrange(self, *args: Any, **kwargs: Any) -> int:
        return self.number_rng.randrange(*args, **kwargs)

    def uniform(self, a: float, b: float) -> float:
        return self.number_rng.uniform(a, b)

    def gauss(self, mu: float = 0.0, sigma: float = 1.0) -> float:
        return self.number_rng.gauss(mu, sigma)

    def choices(
        self,
        population: Any,
        weights: Any = None,
        *,
        cum_weights: Any = None,
        k: int = 1,
    ) -> list[Any]:
        return self.number_rng.choices(
            population, weights=weights, cum_weights=cum_weights, k=k
        )

    def sample(self, population: Any, k: int, *, counts: Any = None) -> list[Any]:
        if counts is not None:
            return self.number_rng.sample(population, k, counts=counts)
        return self.number_rng.sample(population, k)

    def shuffle(self, x: Any) -> None:
        self.number_rng.shuffle(x)


_ACTIVE_RNG: ContextVar[Optional[_DualStreamRng]] = ContextVar(
    "stats_seeded_rng", default=None
)


def enter_prompt_phase(phase: str) -> None:
    active = _ACTIVE_RNG.get()
    if active is not None:
        active.enter_phase(phase)


class _SeededRngProxy:
    """Proxy mirroring stdlib random module; intentionally avoids __slots__ for unittest.mock.patch."""

    def choice(self, seq: Any) -> Any:
        active = _ACTIVE_RNG.get()
        if active is not None:
            return active.choice(seq)
        return _stdlib_random.choice(seq)

    def choices(
        self,
        population: Any,
        weights: Any = None,
        *,
        cum_weights: Any = None,
        k: int = 1,
    ) -> list[Any]:
        active = _ACTIVE_RNG.get()
        if active is not None:
            return active.choices(
                population, weights=weights, cum_weights=cum_weights, k=k
            )
        return _stdlib_random.choices(
            population, weights=weights, cum_weights=cum_weights, k=k
        )

    def randint(self, a: int, b: int) -> int:
        active = _ACTIVE_RNG.get()
        if active is not None:
            return active.randint(a, b)
        return _stdlib_random.randint(a, b)

    def randrange(self, *args: Any, **kwargs: Any) -> int:
        active = _ACTIVE_RNG.get()
        if active is not None:
            return active.randrange(*args, **kwargs)
        return _stdlib_random.randrange(*args, **kwargs)

    def uniform(self, a: float, b: float) -> float:
        active = _ACTIVE_RNG.get()
        if active is not None:
            return active.uniform(a, b)
        return _stdlib_random.uniform(a, b)

    def random(self) -> float:
        active = _ACTIVE_RNG.get()
        if active is not None:
            return active.random()
        return _stdlib_random.random()

    def shuffle(self, x: Any) -> None:
        active = _ACTIVE_RNG.get()
        if active is not None:
            active.shuffle(x)
            return
        _stdlib_random.shuffle(x)

    def sample(self, population: Any, k: int, *, counts: Any = None) -> list[Any]:
        active = _ACTIVE_RNG.get()
        if active is not None:
            return active.sample(population, k, counts=counts)
        if counts is not None:
            return _stdlib_random.sample(population, k, counts=counts)
        return _stdlib_random.sample(population, k)

    def gauss(self, mu: float = 0.0, sigma: float = 1.0) -> float:
        active = _ACTIVE_RNG.get()
        if active is not None:
            return active.gauss(mu, sigma)
        return _stdlib_random.gauss(mu, sigma)

    def __getattr__(self, name: str) -> Any:
        return getattr(_stdlib_random, name)


def make_module_rng() -> _SeededRngProxy:
    return _SeededRngProxy()


@contextmanager
def seeded_generation(
    variation_mode: Optional[str],
    prompt_seed: Optional[int],
    number_seed: Optional[int] = None,
) -> Iterator[Optional[Tuple[int, int]]]:
    mode = normalize_variation_mode(variation_mode)
    p_seed = normalize_seed(prompt_seed)
    if mode == "random" or p_seed is None:
        yield None
        return
    n_seed = normalize_seed(number_seed) or (
        p_seed if mode == "same_prompt_same_numbers" else fresh_seed()
    )
    token = _ACTIVE_RNG.set(_DualStreamRng(p_seed, n_seed))
    try:
        yield (p_seed, n_seed)
    finally:
        _ACTIVE_RNG.reset(token)


@contextmanager
def seeded_problem_request(
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
) -> Iterator[Optional[Tuple[int, int]]]:
    mode = normalize_variation_mode(variation_mode)
    p_seed = normalize_seed(problem_seed)
    n_seed = normalize_seed(number_seed)
    try:
        safe_slot = max(0, int(slot or 0))
    except (TypeError, ValueError):
        safe_slot = 0

    if mode == "random" or p_seed is None:
        yield None
        return

    if mode == "same_prompt_same_numbers":
        base_n = n_seed or p_seed
        eff_n = base_n if safe_slot == 0 else derive_seed(base_n, "same_numbers_slot", safe_slot)
        with seeded_generation("same_prompt_same_numbers", p_seed, eff_n) as seeds:
            yield seeds
    else:
        eff_n = n_seed or fresh_seed()
        with seeded_generation("same_prompt_diff_numbers", p_seed, eff_n) as seeds:
            yield seeds
