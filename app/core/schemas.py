"""
UMK API Schemas (Strictly aligned with OpenAPI v2)
"""
from __future__ import annotations
from enum import Enum
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, constr, conint

# --- Enums ---

class Domain(str, Enum):
    general = "general"
    novel = "novel"
    coding = "coding"

class WorkspaceMode(str, Enum):
    interactive = "interactive"
    batch = "batch"

class SourceType(str, Enum):
    file = "file"
    text = "text"
    chat = "chat"
    url = "url"
    pdf = "pdf"

class NormStatus(str, Enum):
    pending = "pending"
    ready = "ready"
    failed = "failed"

class IngestStatus(str, Enum):
    queued = "queued"
    succeeded = "succeeded"
    failed = "failed"

class TrustLevel(str, Enum):
    untrusted = "untrusted"
    user = "user"
    system = "system"

class SearchMode(str, Enum):
    lex = "lex"
    vector = "vector"
    hybrid = "hybrid"
    deep = "deep"

class ObjectType(str, Enum):
    chunk = "chunk"
    item = "item"
    card = "card"
    entity = "entity"
    item_version = "item_version"
    card_version = "card_version"
    edge = "edge"
    temporal_event = "temporal_event"

class DecisionType(str, Enum):
    add = "add"
    update = "update"
    delete = "delete"
    noop = "noop"

class RiskLevel(str, Enum):
    low = "low"
    normal = "normal"
    high = "high"
    critical = "critical"

class CandidateType(str, Enum):
    item = "item"
    card = "card"
    entity = "entity"
    edge = "edge"
    temporal_event = "temporal_event"

class DecisionCandidate(BaseModel):
    type: CandidateType
    stable_key: str

class EvidenceRef(BaseModel):
    chunk_id: str
    weight: float = 1.0

class ConflictRef(BaseModel):
    code: str
    detail: Optional[str] = None

class CapsuleFormatVersion(str, Enum):
    v1_zip = "v1_zip"
    v2_capsule = "v2_capsule"

class ConflictPolicy(str, Enum):
    rename = "rename"
    reject = "reject"
    merge = "merge"

class CacheType(str, Enum):
    kv_cache = "kv_cache"
    prefix_cache = "prefix_cache"

class CacheStatus(str, Enum):
    active = "active"
    superseded = "superseded"
    invalidated = "invalidated"
    deleted = "deleted"

class CacheBasisKind(str, Enum):
    contextpack_digest = "contextpack_digest"
    canonical_digest = "canonical_digest"
    policy_digest = "policy_digest"

class CacheStorageBackend(str, Enum):
    file = "file"
    sqlite_blob = "sqlite_blob"

class ChangeSetStatus(str, Enum):
    draft = "draft"
    approved = "approved"
    applied = "applied"
    rejected = "rejected"
    undone = "undone"

class ReplayBasisType(str, Enum):
    run_id = "run_id"
    timestamp_ms = "timestamp_ms"

# --- Common ---

class Meta(BaseModel):
    idempotency_replayed: bool = False

class EnvelopeBase(BaseModel):
    request_id: str
    meta: Optional[Meta] = None
    error: Dict[str, Any] = Field(default_factory=dict)

class ErrorObject(BaseModel):
    code: str
    message: str
    details: Dict[str, Any]
    retryable: bool = False

class ErrorEnvelope(EnvelopeBase):
    data: Dict[str, Any] = Field(default_factory=dict)
    error: ErrorObject

class Page(BaseModel):
    limit: int
    cursor: Optional[str] = None
    next_cursor: Optional[str] = None
    has_more: bool

# --- System ---

class HealthData(BaseModel):
    status: str = "ok"
    version: str
    db: Dict[str, Any]
    storage: Dict[str, Any]

class HealthEnvelope(EnvelopeBase):
    data: HealthData

class CapabilitiesData(BaseModel):
    version: str
    local_mode: bool
    features: Dict[str, Any]

class CapabilitiesEnvelope(EnvelopeBase):
    data: CapabilitiesData

class Histogram(BaseModel):
    p50: float
    p95: float
    p99: float
    count: int

class MetricsData(BaseModel):
    counters: Dict[str, float]
    gauges: Dict[str, float]
    histograms: Dict[str, Histogram]

class MetricsEnvelope(EnvelopeBase):
    data: MetricsData

# --- Projects ---

class CreateProjectRequest(BaseModel):
    name: constr(min_length=1, max_length=200)
    domain: Domain
    default_policy_id: constr(min_length=1)

class CreateProjectData(BaseModel):
    project_id: str
    created_at: int

class CreateProjectEnvelope(EnvelopeBase):
    data: CreateProjectData

class Project(BaseModel):
    project_id: str
    name: str
    domain: Domain
    default_policy_id: str
    created_at: int

class ListProjectsData(BaseModel):
    items: List[Project]
    page: Page

class ListProjectsEnvelope(EnvelopeBase):
    data: ListProjectsData

class CreateWorkspaceRequest(BaseModel):
    name: constr(min_length=1, max_length=200)
    mode: WorkspaceMode
    branch_label: Optional[str] = None
    default_policy_id: constr(min_length=1)

class CreateWorkspaceData(BaseModel):
    workspace_id: str

class CreateWorkspaceEnvelope(EnvelopeBase):
    data: CreateWorkspaceData

class Item(BaseModel):
    item_id: str
    project_id: str
    workspace_id: str
    kind: str
    status: str
    version_id: str
    payload: Dict[str, Any]
    evidence_refs: List[str]
    created_at: int

class ListItemsAtTimeData(BaseModel):
    items: List[Item]
    at_time: int

class ListItemsAtTimeEnvelope(EnvelopeBase):
    data: ListItemsAtTimeData

# --- Policies ---

class UpsertPolicyRequest(BaseModel):
    policy_id: constr(min_length=1)
    version: constr(min_length=1)
    content: Dict[str, Any]

class UpsertPolicyData(BaseModel):
    policy_id: str
    policy_digest: str

class UpsertPolicyEnvelope(EnvelopeBase):
    data: UpsertPolicyData

class Policy(BaseModel):
    policy_id: str
    version: str
    policy_digest: str
    content: Dict[str, Any]

class GetPolicyEnvelope(EnvelopeBase):
    data: Policy

class ListPoliciesData(BaseModel):
    items: List[Policy]
    page: Page

class ListPoliciesEnvelope(EnvelopeBase):
    data: ListPoliciesData

# --- Sources ---

class AddSourceRequest(BaseModel):
    project_id: constr(min_length=1)
    workspace_id: constr(min_length=1)
    type: SourceType
    uri: constr(min_length=1)
    title: Optional[str] = None
    content_text: Optional[str] = None
    chat_messages: Optional[List[Dict[str, Any]]] = None

class AddSourceData(BaseModel):
    source_id: str
    content_hash: str
    norm_status: NormStatus

class AddSourceEnvelope(EnvelopeBase):
    data: AddSourceData

class Source(BaseModel):
    source_id: str
    project_id: str
    workspace_id: str
    type: SourceType
    uri: str
    title: Optional[str] = None
    captured_at: int
    content_hash: str
    norm_status: NormStatus

class ListSourcesData(BaseModel):
    items: List[Source]
    page: Page

class ListSourcesEnvelope(EnvelopeBase):
    data: ListSourcesData

class IngestOptions(BaseModel):
    max_chars: conint(ge=100, le=20000) = 2400
    overlap_chars: conint(ge=0, le=5000) = 200
    language_hint: str = "auto"

class IngestSourceRequest(BaseModel):
    options: IngestOptions
    async_: bool = Field(default=False, alias="async")

class IngestSourceData(BaseModel):
    run_id: Optional[str] = None
    job_id: Optional[str] = None
    status: IngestStatus
    chunks_created: Optional[int] = None

class IngestSourceEnvelope(EnvelopeBase):
    data: IngestSourceData

class Locator(BaseModel):
    pass # Flexible

class SourceRef(BaseModel):
    source_id: str
    chunk_id: str
    locator: Dict[str, Any]

class Chunk(BaseModel):
    chunk_id: str
    source_id: str
    ordinal: int
    token_estimate: int
    locator: Dict[str, Any]
    trust_level: TrustLevel

class ListChunksData(BaseModel):
    items: List[Chunk]
    page: Page

class ListChunksEnvelope(EnvelopeBase):
    data: ListChunksData

# --- Search ---

class TimeRange(BaseModel):
    from_: Optional[str] = Field(default=None, alias="from")
    to: Optional[str] = None

class SearchFilters(BaseModel):
    object_types: List[ObjectType]
    kinds: List[str]
    scope: Optional[str] = None
    time: Optional[TimeRange] = None

class SearchOptions(BaseModel):
    mode: SearchMode
    top_k: conint(ge=1, le=200) = 20
    include_debug: bool = False

class SearchRequest(BaseModel):
    project_id: constr(min_length=1)
    workspace_id: constr(min_length=1)
    query: constr(min_length=1)
    filters: SearchFilters
    options: SearchOptions

class Score(BaseModel):
    lex: float
    vec: float
    rerank: float = 0.0
    final: float

class SearchObjectRef(BaseModel):
    type: ObjectType
    id: str

class SearchResult(BaseModel):
    object: SearchObjectRef
    score: Score
    source_refs: List[SourceRef]
    snippet: str
    origin: str

class SearchDebug(BaseModel):
    degraded: bool
    degraded_reasons: List[Dict[str, Any]]
    mode_effective: str
    caps: Dict[str, Any]
    top_k_effective: Optional[int] = None

class SearchData(BaseModel):
    run_id: str
    results: List[SearchResult]
    debug: Optional[SearchDebug] = None

class SearchEnvelope(EnvelopeBase):
    data: SearchData

# --- Context ---

class ContextTask(BaseModel):
    mode: Domain
    instruction: str
    constraints: List[str]
    tooling_needed: bool

class ContextBudget(BaseModel):
    max_tokens: conint(ge=256)

class DeepRetrieveOptions(BaseModel):
    enabled: bool
    max_rounds: conint(ge=1, le=5) = 2

class GraphExpandOptions(BaseModel):
    enabled: bool
    hops: conint(ge=1, le=2) = 1

class ContextOptions(BaseModel):
    deep_retrieve: DeepRetrieveOptions
    graph_expand: GraphExpandOptions

class BuildContextPackRequest(BaseModel):
    project_id: str
    workspace_id: str
    task: ContextTask
    query: str
    policy_id: str
    budget: ContextBudget
    options: ContextOptions

class BuildContextPackData(BaseModel):
    run_id: str
    contextpack_id: str
    digest: str
    pack: Dict[str, Any]
    report: Dict[str, Any]

class BuildContextPackEnvelope(EnvelopeBase):
    data: BuildContextPackData

# --- Governance ---

class MemorizeInputs(BaseModel):
    source_ids: List[str]
    chunk_ids: List[str]
    messages: List[Dict[str, Any]]

class MemorizeRequest(BaseModel):
    project_id: str
    workspace_id: str
    inputs: MemorizeInputs
    policy_id: str
    dry_run: bool = True
    async_: bool = Field(default=False, alias="async")

class Decision(BaseModel):
    candidate: DecisionCandidate
    decision: DecisionType
    risk_level: RiskLevel
    requires_approval: bool
    evidence_refs: List[EvidenceRef]
    conflicts: List[ConflictRef] = Field(default_factory=list)
    target_ids: List[str] = Field(default_factory=list)
    result_refs: List[str] = Field(default_factory=list)
    reason: str

class MemorizeData(BaseModel):
    run_id: str
    status: str # enum [succeeded, failed]
    decisions: List[Decision]
    changeset_id: Optional[str] = None

class MemorizeEnvelope(EnvelopeBase):
    data: MemorizeData

class GetRunEnvelope(EnvelopeBase):
    data: Dict[str, Any]

class ListDecisionsData(BaseModel):
    items: List[Dict[str, Any]]
    page: Page

class ListDecisionsEnvelope(EnvelopeBase):
    data: ListDecisionsData

# --- ChangeSets ---

class CreateDraftChangeSetRequest(BaseModel):
    project_id: str
    workspace_id: str
    summary: constr(min_length=1)
    diff: Dict[str, Any]

class CreateDraftChangeSetData(BaseModel):
    changeset_id: str
    status: str # draft

class CreateDraftChangeSetEnvelope(EnvelopeBase):
    data: CreateDraftChangeSetData

class ListChangeSetsEnvelope(EnvelopeBase):
    data: Dict[str, Any]

class ApplyChangeSetEnvelope(EnvelopeBase):
    data: Dict[str, Any]

class UndoLastChangeSetEnvelope(EnvelopeBase):
    data: Dict[str, Any]

class ApproveChangeSetEnvelope(EnvelopeBase):
    data: Dict[str, Any]

# --- Capsules ---

class ExportCapsuleRequest(BaseModel):
    project_id: str
    workspace_id: str
    include: Dict[str, Any]
    security: Dict[str, Any]
    format_version: Optional[CapsuleFormatVersion] = None

class ExportCapsuleData(BaseModel):
    run_id: str
    capsule_path: str
    manifest_digest: str

class ExportCapsuleEnvelope(EnvelopeBase):
    data: ExportCapsuleData

class ImportCapsuleRequest(BaseModel):
    capsule_path: str
    conflict_policy: ConflictPolicy
    security: Dict[str, Any]

class ImportCapsuleEnvelope(EnvelopeBase):
    data: Dict[str, Any]

# --- Evaluations ---

class EvalSearchRequest(BaseModel):
    project_id: str
    workspace_id: str
    k: conint(ge=1, le=100) = 10

class EvalSearchData(BaseModel):
    recall_at_10: float
    mrr_at_10: float
    ndcg_at_10: float

class EvalSearchEnvelope(EnvelopeBase):
    data: EvalSearchData

class EvalContextPackRequest(BaseModel):
    project_id: str
    workspace_id: str

class EvalContextPackData(BaseModel):
    constraint_coverage: float
    noise_ratio: float
    never_trim_untrusted_ratio: float

class EvalContextPackEnvelope(EnvelopeBase):
    data: EvalContextPackData

class EvalWriteQualityRequest(BaseModel):
    project_id: str
    workspace_id: str

class EvalWriteQualityData(BaseModel):
    duplicate_rate: float
    conflict_unapproved: int
    no_evidence_rate: float

class EvalWriteQualityEnvelope(EnvelopeBase):
    data: EvalWriteQualityData

# --- Cache ---

class CacheBasis(BaseModel):
    kind: CacheBasisKind
    value: str

class CreateCacheArtifactRequest(BaseModel):
    project_id: str
    workspace_id: str
    model_id: str
    cache_type: CacheType
    basis: CacheBasis
    ttl_seconds: Optional[int] = None
    invalidation_policy: Dict[str, Any]

class CacheArtifact(BaseModel):
    artifact_id: str
    project_id: str
    workspace_id: str
    model_id: str
    cache_type: CacheType
    status: CacheStatus
    inputs_digest: str
    policy_digest: str
    canonical_digest: Optional[str] = None
    created_run_id: str
    created_at: int
    storage_backend: CacheStorageBackend
    storage_ref: str
    size_bytes: int
    token_savings_est: Optional[int] = None
    ttl_seconds: Optional[int] = None

class CreateCacheArtifactData(BaseModel):
    run_id: str
    artifact: CacheArtifact

class CreateCacheArtifactEnvelope(EnvelopeBase):
    data: CreateCacheArtifactData

class ListCacheArtifactsData(BaseModel):
    items: List[CacheArtifact]
    page: Page

class ListCacheArtifactsEnvelope(EnvelopeBase):
    data: ListCacheArtifactsData

class GetCacheArtifactEnvelope(EnvelopeBase):
    data: CacheArtifact

class DeleteCacheArtifactData(BaseModel):
    artifact_id: str
    status: CacheStatus

class DeleteCacheArtifactEnvelope(EnvelopeBase):
    data: DeleteCacheArtifactData

# --- Replay ---

class ReplayBasis(BaseModel):
    type: ReplayBasisType
    value: str

class ReplayInclude(BaseModel):
    items: bool = True
    cards: bool = True
    contextpacks: bool = True
    cache_refs: bool = True

class CreateReplaySnapshotRequest(BaseModel):
    project_id: str
    workspace_id: str
    basis: ReplayBasis
    include: ReplayInclude

class ReplaySnapshot(BaseModel):
    snapshot_id: str
    project_id: str
    workspace_id: str
    basis: Dict[str, Any]
    resolved_run_id: Optional[str] = None
    outputs: Dict[str, Any]
    digest: str
    created_at: int

class CreateReplaySnapshotData(BaseModel):
    run_id: str
    snapshot: ReplaySnapshot

class CreateReplaySnapshotEnvelope(EnvelopeBase):
    data: CreateReplaySnapshotData

class GetReplaySnapshotEnvelope(EnvelopeBase):
    data: ReplaySnapshot
