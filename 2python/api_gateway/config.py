"""api-gateway settings from the environment (Tasks 5.1)."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    router_strategy: str
    lb_strategy: str
    upstreams: list[str]  # GATEWAY_UPSTREAMS (comma separated), else [GATEWAY_UPSTREAM_URL]
    upstream_url: str | None  # GATEWAY_UPSTREAM_URL: the one address behind an ALB
    rl_store: str  # GATEWAY_RL_STORE
    local_cache_url: str | None  # LOCAL_CACHE_URL
    redis_url: str | None  # REDIS_URL
    policy_file: str | None  # GATEWAY_RL_POLICY_FILE; None means the packaged sequoia_common/policies.json


def load_settings() -> Settings:
    url = os.environ.get("GATEWAY_UPSTREAM_URL", "").strip().rstrip("/") or None
    listed = [u.strip().rstrip("/") for u in os.environ.get("GATEWAY_UPSTREAMS", "").split(",") if u.strip()]
    return Settings(
        router_strategy=os.environ.get("GATEWAY_ROUTER_STRATEGY", "naive_prefix"),
        lb_strategy=os.environ.get("GATEWAY_LB_STRATEGY", "naive_round_robin"),
        upstreams=listed or ([url] if url else []),
        upstream_url=url,
        rl_store=os.environ.get("GATEWAY_RL_STORE", "local_cache"),
        local_cache_url=os.environ.get("LOCAL_CACHE_URL", "").strip() or None,
        redis_url=os.environ.get("REDIS_URL", "").strip() or None,
        policy_file=os.environ.get("GATEWAY_RL_POLICY_FILE", "").strip() or None,
    )
