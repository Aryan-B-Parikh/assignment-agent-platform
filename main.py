from collections import defaultdict
import re
from typing import Dict, Set

from fastapi import FastAPI, HTTPException, Query
from pydantic import AnyHttpUrl, BaseModel, Field

app = FastAPI(
    title="Agent Discovery + Usage Platform",
    description="Mini platform for registering, discovering, and tracking agent usage.",
    version="0.1.0",
)


class AgentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(..., min_length=1, max_length=500)
    endpoint: AnyHttpUrl


class Agent(BaseModel):
    name: str
    description: str
    endpoint: AnyHttpUrl
    tags: list[str] = Field(default_factory=list)


class UsageCreate(BaseModel):
    caller: str = Field(..., min_length=1, max_length=100)
    target: str = Field(..., min_length=1, max_length=100)
    units: int = Field(..., gt=0)
    request_id: str = Field(..., min_length=1, max_length=100)


class UsageResponse(BaseModel):
    status: str
    request_id: str
    message: str
    target_total: int | None = None


class UsageSummary(BaseModel):
    totals: dict[str, int]


agents_by_key: Dict[str, Agent] = {}
usage_totals: Dict[str, int] = defaultdict(int)
processed_request_ids: Set[str] = set()

STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}

NORMALIZATION_MAP = {
    "extract": "extraction",
    "extracts": "extraction",
    "extracted": "extraction",
    "extracting": "extraction",
    "pdfs": "pdf",
    "summarize": "summarization",
    "summarizes": "summarization",
    "summarized": "summarization",
}

PRIORITY_TAGS = [
    "pdf",
    "extraction",
    "summarization",
    "search",
    "classification",
    "translation",
    "ocr",
    "data",
]


def name_key(name: str) -> str:
    return name.strip().lower()


def normalize_token(token: str) -> str:
    token = token.lower().strip()
    if token in NORMALIZATION_MAP:
        return NORMALIZATION_MAP[token]
    if token.endswith("s") and len(token) > 3:
        singular = token[:-1]
        if singular in NORMALIZATION_MAP:
            return NORMALIZATION_MAP[singular]
        return singular
    return token


def extract_tags(description: str, max_tags: int = 3) -> list[str]:
    raw_tokens = re.findall(r"[A-Za-z0-9]+", description.lower())
    if not raw_tokens:
        return []

    normalized_tokens: list[str] = []
    for token in raw_tokens:
        normalized = normalize_token(token)
        if len(normalized) < 3:
            continue
        if normalized in STOP_WORDS:
            continue
        normalized_tokens.append(normalized)

    if not normalized_tokens:
        return []

    frequencies: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    for index, token in enumerate(normalized_tokens):
        frequencies[token] = frequencies.get(token, 0) + 1
        first_seen.setdefault(token, index)

    tags: list[str] = []
    for tag in PRIORITY_TAGS:
        if tag in frequencies and tag not in tags:
            tags.append(tag)
            if len(tags) == max_tags:
                return tags

    remaining = sorted(
        frequencies.keys(),
        key=lambda token: (-frequencies[token], first_seen[token], token),
    )
    for token in remaining:
        if token in tags:
            continue
        tags.append(token)
        if len(tags) == max_tags:
            break

    return tags


def get_agent_or_none(name: str) -> Agent | None:
    return agents_by_key.get(name_key(name))


@app.post("/agents", response_model=Agent, status_code=201)
def add_agent(agent_in: AgentCreate) -> Agent:
    key = name_key(agent_in.name)
    if key in agents_by_key:
        raise HTTPException(status_code=409, detail="Agent with this name already exists")

    agent = Agent(
        name=agent_in.name.strip(),
        description=agent_in.description.strip(),
        endpoint=agent_in.endpoint,
        tags=extract_tags(agent_in.description),
    )
    agents_by_key[key] = agent
    return agent


@app.get("/agents", response_model=list[Agent])
def list_agents() -> list[Agent]:
    return sorted(agents_by_key.values(), key=lambda agent: agent.name.lower())


@app.get("/search", response_model=list[Agent])
def search_agents(q: str = Query(..., min_length=1)) -> list[Agent]:
    query = q.strip().lower()
    matches = [
        agent
        for agent in agents_by_key.values()
        if query in agent.name.lower() or query in agent.description.lower()
    ]
    return sorted(matches, key=lambda agent: agent.name.lower())


@app.post("/usage", response_model=UsageResponse)
def log_usage(usage_in: UsageCreate) -> UsageResponse:
    if usage_in.request_id in processed_request_ids:
        return UsageResponse(
            status="ignored",
            request_id=usage_in.request_id,
            message="Duplicate request_id ignored",
        )

    caller_agent = get_agent_or_none(usage_in.caller)
    target_agent = get_agent_or_none(usage_in.target)

    unknown_roles: list[str] = []
    if caller_agent is None:
        unknown_roles.append("caller")
    if target_agent is None:
        unknown_roles.append("target")

    if unknown_roles:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown agent for field(s): {', '.join(unknown_roles)}",
        )

    processed_request_ids.add(usage_in.request_id)
    usage_totals[target_agent.name] += usage_in.units

    return UsageResponse(
        status="logged",
        request_id=usage_in.request_id,
        message="Usage recorded",
        target_total=usage_totals[target_agent.name],
    )


@app.get("/usage-summary", response_model=UsageSummary)
def usage_summary() -> UsageSummary:
    ordered = dict(sorted(usage_totals.items(), key=lambda item: item[0].lower()))
    return UsageSummary(totals=ordered)


@app.get("/")
def health() -> dict[str, str]:
    return {"status": "ok"}
