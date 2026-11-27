from app.services.rate_limit import DomainRateLimiter


class FakeTime:
    def __init__(self):
        self.now = 100.0
        self.sleeps: list[float] = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def make():
    t = FakeTime()
    return t, DomainRateLimiter(clock=t.clock, sleep=t.sleep)


def test_second_call_waits_remainder():
    t, limiter = make()
    limiter.wait("a.mock", 5)
    assert t.sleeps == []
    t.now += 2
    limiter.wait("a.mock", 5)
    assert t.sleeps == [3]


def test_no_wait_after_interval_elapsed():
    t, limiter = make()
    limiter.wait("a.mock", 5)
    t.now += 10
    limiter.wait("a.mock", 5)
    assert t.sleeps == []


def test_different_domains_independent():
    t, limiter = make()
    limiter.wait("a.mock", 5)
    limiter.wait("b.mock", 5)
    assert t.sleeps == []


def test_zero_limit_never_waits():
    t, limiter = make()
    for _ in range(3):
        limiter.wait("a.mock", 0)
    assert t.sleeps == []


def test_penalize_doubles_spacing_up_to_cap():
    t, limiter = make()
    for expected in (2, 4, 8, 8):
        limiter.penalize("a.mock")
        assert limiter.multiplier("a.mock") == expected


def test_penalized_domain_waits_longer():
    t, limiter = make()
    limiter.penalize("a.mock")
    limiter.wait("a.mock", 5)
    limiter.wait("a.mock", 5)
    assert t.sleeps == [10]


def test_penalty_is_per_domain():
    t, limiter = make()
    limiter.penalize("a.mock")
    limiter.wait("b.mock", 5)
    limiter.wait("b.mock", 5)
    assert t.sleeps == [5]
    assert limiter.multiplier("b.mock") == 1


def test_reset_penalties():
    t, limiter = make()
    limiter.penalize("a.mock")
    limiter.penalize("b.mock")
    limiter.reset_penalties()
    assert limiter.multiplier("a.mock") == limiter.multiplier("b.mock") == 1
    limiter.wait("a.mock", 5)
    limiter.wait("a.mock", 5)
    assert t.sleeps == [5]
