"""Deterministic fictional events and an experimental unsupervised amount flag."""
import random
from datetime import timedelta
from functools import lru_cache
from .engine import now, stamp

def demo_events(asof=None, n=120, seed=42):
    asof = asof or now()
    rng = random.Random(seed)
    start = asof - timedelta(hours=48)
    rows = []
    for i in range(n):
        ref = f"DEMO-{i:04d}"
        provider = ["DemoWallet", "DemoBank", "DemoCard"][i % 3]
        amount = rng.randint(500, 20000)*100
        if i % 29 == 0:
            amount = 25000000
        t = stamp(start + timedelta(minutes=i))
        def add(source, suffix, status, value, **kw):
            rows.append(dict(event_id=f"{ref}-{suffix}", source=source, provider=provider, reference=ref,
                             timestamp=t, status=status, amount_minor=value, currency="KES", **kw))
        add("ledger", "L", "approved", amount)
        if i % 13 != 0:
            add("provider", "P", "failed" if i % 11 == 0 else "approved", amount + (15000 if i % 7 == 0 else 0))
        if i % 19 == 0:
            add("ledger", "L2", "approved", amount)
        if i % 17 == 0:
            add("staff", "A", "adjustment", 10000, actor_id=f"DEMO-STAFF-{i%5}")
        if i % 23 == 0:
            for j in range(3):
                add("support", f"S{j}", "complaint", 0)
    return rows

@lru_cache(maxsize=1)
def anomaly_model():
    from sklearn.ensemble import IsolationForest
    import numpy as np
    rng = np.random.default_rng(42)
    # Independent synthetic reference population; no fraud labels or live calibration.
    normal = rng.integers(50000, 2000001, 2000).reshape(-1, 1)
    return IsolationForest(n_estimators=80, contamination=0.01, random_state=42).fit(normal)

def demo_anomaly(amount):
    # IsolationForest saturates beyond training range and is merely a review signal.
    return bool(anomaly_model().predict([[amount]])[0] == -1)
