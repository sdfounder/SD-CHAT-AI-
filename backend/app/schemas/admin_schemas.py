from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class AdminLoginRequest(BaseModel):
    email: str
    password: str


class AdminGoogleLoginRequest(BaseModel):
    access_token: Optional[str] = None
    id_token: Optional[str] = None
    email: Optional[str] = None
    full_name: Optional[str] = None
    user_id: Optional[str] = None


class AdminRegisterRequest(BaseModel):
    email: str
    password: str
    full_name: Optional[str] = "Administrateur SD"
    supabase_token: Optional[str] = None
    user_id: Optional[str] = None


class AdminStatusResponse(BaseModel):
    has_admin: bool
    registration_open: bool
    admin_email_masked: Optional[str] = None
    admin_name: Optional[str] = None


class AdminLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    admin: Dict[str, Any]


class AdminStatsResponse(BaseModel):
    total_users: int
    active_users_24h: int
    active_users_7d: int
    active_users_30d: int = 0
    new_users_24h: int = 0
    new_users_7d: int = 0
    new_users_30d: int = 0
    online_users_count: int = 0
    total_conversations: int
    total_messages: int
    total_attachments: int
    free_users_count: int
    premium_users_count: int
    vip_users_count: int = 0
    black_users_count: int = 0
    suspended_users_count: int
    blocked_users_count: int = 0
    pending_feedback_count: int = 0
    unread_alerts_count: int = 0
    total_tokens_estimated: int
    total_gemini_requests_today: int
    stripe_active_subscriptions: int
    stripe_mrr_eur: float
    db_latency_ms: float = 0.0
    backend_status: str = "online"
    database_status: str = "connected"
    ai_provider_status: str = "operational"
    backup_status: str = "Supabase Cloud WAL (PITR)"
    server_time_utc: str = ""


class AdminUserItem(BaseModel):
    id: str
    email: Optional[str] = None
    full_name: Optional[str] = None
    role: str = "user"
    tier: str = "free"
    status: str = "active"
    is_suspended: bool = False
    is_online: bool = False
    last_active_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None
    suspended_until: Optional[datetime] = None
    suspension_reason: Optional[str] = None
    device_name: Optional[str] = None
    device_platform: Optional[str] = None
    created_at: Optional[datetime] = None
    today_messages_used: int = 0
    today_attachments_used: int = 0
    total_conversations: int = 0
    total_messages: int = 0
    stripe_subscription_status: Optional[str] = None


class AdminUsersListResponse(BaseModel):
    users: List[AdminUserItem]
    total_count: int
    page: int
    limit: int


class UpdateUserStatusRequest(BaseModel):
    is_suspended: bool
    status: Optional[str] = None # active, suspended, blocked
    duration_hours: Optional[int] = None
    reason: Optional[str] = None


class SuspendUserRequest(BaseModel):
    duration_hours: Optional[int] = None
    reason: str = Field(..., min_length=3)


class BlockUserRequest(BaseModel):
    reason: str = Field(..., min_length=3)


class UpdateUserTierRequest(BaseModel):
    tier: str = Field(..., pattern="^(free|premium|pro|vip|black)$")


class AdminFeedbackItem(BaseModel):
    id: str
    user_id: Optional[str] = None
    email: Optional[str] = None
    category: str
    subject: str
    description: str
    device_info: Optional[Dict[str, Any]] = None
    screenshot_url: Optional[str] = None
    status: str = "pending"
    admin_reply: Optional[str] = None
    replied_at: Optional[datetime] = None
    replied_by: Optional[str] = None
    created_at: datetime


class AdminFeedbackListResponse(BaseModel):
    feedback: List[AdminFeedbackItem]
    total_count: int
    page: int
    limit: int


class UpdateFeedbackStatusRequest(BaseModel):
    status: str = Field(..., pattern="^(pending|in_progress|resolved|closed)$")


class ReplyFeedbackRequest(BaseModel):
    reply: str = Field(..., min_length=3)


class AdminAlertItem(BaseModel):
    id: str
    type: str
    priority: str
    title: str
    message: str
    details: Optional[Dict[str, Any]] = None
    created_at: datetime


class AdminAlertsResponse(BaseModel):
    alerts: List[AdminAlertItem]
    total_unread: int


class SystemSettingsResponse(BaseModel):
    settings: Dict[str, Any]


class UpdateSystemSettingRequest(BaseModel):
    key: str = Field(..., pattern="^(maintenance_mode|registrations_open|min_app_version|global_announcement)$")
    value: Dict[str, Any]


class UpdatePlanRequest(BaseModel):
    price_monthly_cents: Optional[int] = None
    ai_queries_limit: Optional[int] = None
    ocr_pages_limit: Optional[int] = None
    is_active: Optional[bool] = None
    features: Optional[Dict[str, Any]] = None


class AdminSubscriptionItem(BaseModel):
    id: str
    user_id: str
    user_email: Optional[str] = None
    plan_id: str
    status: str
    stripe_customer_id: Optional[str] = None
    stripe_subscription_id: Optional[str] = None
    current_period_end: Optional[datetime] = None
    cancel_at_period_end: bool = False


class AiProviderConfig(BaseModel):
    id: str
    name: str
    provider_type: str
    is_active: bool
    model_name: str
    status: str
    masked_api_key: Optional[str] = None
    description: str


class QuotaSettings(BaseModel):
    free_messages_limit: int = 20
    free_attachments_limit: int = 3
    premium_messages_limit: int = 500
    premium_attachments_limit: int = 50
    max_attachment_size_mb: int = 10


class SystemErrorLogItem(BaseModel):
    id: str
    source: str
    error_type: str
    message: str
    user_id: Optional[str] = None
    created_at: datetime


class AdminAuditLogItem(BaseModel):
    id: str
    admin_id: str
    action: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    details: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


# ====================================================================
# MISSION 10 — SCHÉMAS D'ANALYTICS & USAGE IA
# ====================================================================

class AnalyticsSummary(BaseModel):
    total_requests: int
    success_requests: int
    error_requests: int
    streaming_interrupted: int
    success_rate_pct: float
    total_messages: int
    user_messages: int
    assistant_messages: int
    total_conversations: int
    total_prompt_tokens: int
    total_completion_tokens: int
    total_tokens: int
    avg_latency_ms: float
    median_latency_ms: float
    p95_latency_ms: float
    avg_ttft_ms: float
    estimated_cost_usd: float
    estimated_cost_eur: float
    total_attachments: int
    total_attachments_bytes: int


class AnalyticsTimeSeriesPoint(BaseModel):
    period_label: str
    requests: int
    messages: int
    tokens: int
    cost_usd: float
    avg_latency_ms: float
    errors: int


class TierAnalyticsItem(BaseModel):
    tier: str
    users_count: int
    messages_count: int
    requests_count: int
    tokens_count: int
    avg_messages_per_user: float
    quota_limit_per_user: int
    quota_used_today: int
    quota_remaining_today: int
    attachments_count: int
    estimated_cost_usd: float


class QuotaAnalytics(BaseModel):
    free_quota_consumed_today: int
    free_quota_pool_limit: int
    premium_quota_consumed_today: int
    premium_quota_pool_limit: int
    users_above_80_percent: int
    users_exhausted_quota: int
    top_quota_consumers: List[Dict[str, Any]]


class ErrorAnalyticsItem(BaseModel):
    error_type: str
    count: int
    percentage: float
    last_occurred: Optional[datetime] = None


class ErrorAnalytics(BaseModel):
    total_errors: int
    error_rate_pct: float
    by_type: List[ErrorAnalyticsItem]
    by_source: List[Dict[str, Any]]
    recent_errors: List[SystemErrorLogItem]


class PerformanceAnalytics(BaseModel):
    avg_latency_ms: float
    median_latency_ms: float
    p90_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    avg_ttft_ms: float
    streaming_reliability_pct: float
    streaming_issues_count: int
    by_model: List[Dict[str, Any]]


class ConversationsAndAttachmentsAnalytics(BaseModel):
    total_conversations: int
    avg_messages_per_conversation: float
    max_messages_in_conversation: int
    total_attachments: int
    total_storage_bytes: int
    total_storage_mb: float
    mime_types: List[Dict[str, Any]]


class ProviderAnalyticsItem(BaseModel):
    provider: str
    model: str
    requests_count: int
    attempts_count: int = 0
    success_count: int = 0
    error_count: int = 0
    interrupted_count: int = 0
    timeout_count: int = 0
    success_rate_pct: float = 100.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tokens_count: int = 0
    avg_latency_ms: float = 0.0
    median_latency_ms: float = 0.0
    avg_ttft_ms: float = 0.0
    fallbacks_count: int = 0
    estimated_cost_usd: float = 0.0
    cost_status: str = "estimated" # "estimated", "insufficient_data"
    pricing_effective_date: Optional[str] = None
    input_rate_per_million: Optional[float] = None
    output_rate_per_million: Optional[float] = None
    last_activity_at: Optional[datetime] = None
    health_status: str = "unknown" # "available", "degraded", "unavailable", "unknown"
    last_error: Optional[str] = None
    is_active: bool = True


class AiObservabilityThresholds(BaseModel):
    max_failure_rate_pct: float = Field(default=10.0, ge=0.0, le=100.0)
    max_latency_ms: int = Field(default=4000, ge=100)
    max_daily_cost_usd: float = Field(default=5.0, ge=0.1)
    max_fallback_rate_pct: float = Field(default=15.0, ge=0.0, le=100.0)
    updated_at: Optional[datetime] = None


class AdminAnalyticsResponse(BaseModel):
    period: str
    tier_filter: str
    provider_filter: str
    timezone: str = "UTC"
    summary: AnalyticsSummary
    time_series: List[AnalyticsTimeSeriesPoint]
    tier_breakdown: Dict[str, TierAnalyticsItem]
    quota_analytics: QuotaAnalytics
    performance: PerformanceAnalytics
    errors_analytics: ErrorAnalytics
    conversations_attachments: ConversationsAndAttachmentsAnalytics
    providers: List[ProviderAnalyticsItem]
    thresholds: Optional[AiObservabilityThresholds] = None


# ====================================================================
# MISSION 05 — CENTRE D'INCIDENTS, ALERTES ET SUIVI OPÉRATIONNEL
# ====================================================================

class IncidentNote(BaseModel):
    author: str
    text: str
    created_at: datetime


class OperationalIncidentItem(BaseModel):
    id: str
    fingerprint: str
    rule_key: str
    title: str
    description: Optional[str] = None
    service: str
    provider: Optional[str] = None
    severity: str # "critical", "high", "medium", "low"
    status: str # "open", "investigating", "resolved", "silenced"
    occurrences_count: int = 1
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: Optional[datetime] = None
    last_checked_at: datetime
    assigned_to: Optional[str] = None
    technical_details: Dict[str, Any] = Field(default_factory=dict)
    notes: List[IncidentNote] = Field(default_factory=list)
    is_acknowledged: bool = False
    acknowledged_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    cooldown_until: Optional[datetime] = None
    is_read: bool = False
    duration_seconds: Optional[int] = None


class IncidentSummaryCounts(BaseModel):
    total: int = 0
    open: int = 0
    investigating: int = 0
    resolved: int = 0
    silenced: int = 0
    critical: int = 0
    high: int = 0
    unread_alerts: int = 0


class IncidentsListResponse(BaseModel):
    summary: IncidentSummaryCounts
    incidents: List[OperationalIncidentItem]
    evaluated_at: datetime


class ResolveIncidentRequest(BaseModel):
    comment: str = Field(..., min_length=3, max_length=1000)


class ReopenIncidentRequest(BaseModel):
    comment: str = Field(..., min_length=3, max_length=1000)


class AddIncidentNoteRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


class AssignIncidentRequest(BaseModel):
    assigned_to: str = Field(..., min_length=2, max_length=200)


class SilenceIncidentRequest(BaseModel):
    duration_minutes: int = Field(default=60, ge=5, le=10080)
    reason: Optional[str] = None


class IncidentRuleDefinition(BaseModel):
    rule_key: str
    name: str
    service: str
    metric: str
    threshold: str
    window: str
    frequency: str
    severity: str
    auto_resolve: bool
    cooldown_minutes: int
    description: str


# ====================================================================
# MISSION 06 — CENTRE DE CONTRÔLE OPÉRATIONNEL & CONFIGURATION À DISTANCE
# ====================================================================

class ControlCenterApplicationUpdate(BaseModel):
    maintenance_enabled: Optional[bool] = None
    maintenance_message: Optional[str] = Field(None, max_length=1000)
    registrations_open: Optional[bool] = None
    min_version: Optional[str] = Field(None, pattern=r"^\d+\.\d+\.\d+$")
    recommended_version: Optional[str] = Field(None, pattern=r"^\d+\.\d+\.\d+$")
    force_update: Optional[bool] = None
    release_notes: Optional[str] = Field(None, max_length=2000)
    announcement_enabled: Optional[bool] = None
    announcement_title: Optional[str] = Field(None, max_length=150)
    announcement_message: Optional[str] = Field(None, max_length=2000)
    announcement_type: Optional[str] = Field(None, pattern=r"^(info|warning|urgent)$")
    comment: Optional[str] = Field(None, max_length=500)


class ControlCenterFeaturesUpdate(BaseModel):
    flags: Dict[str, bool]
    comment: Optional[str] = Field(None, max_length=500)


class ControlCenterAiGatewayUpdate(BaseModel):
    default_model: Optional[str] = None
    fallback_chain: Optional[List[str]] = None
    auto_fallback_enabled: Optional[bool] = None
    rate_limit_rpm_free: Optional[int] = Field(None, ge=1, le=1000)
    rate_limit_rpm_premium: Optional[int] = Field(None, ge=1, le=2000)
    max_attachment_size_mb: Optional[int] = Field(None, ge=1, le=100)
    comment: Optional[str] = Field(None, max_length=500)


class ControlCenterPlanLimitsUpdate(BaseModel):
    plan_id: str
    ai_queries_limit: Optional[int] = Field(None, ge=0)
    ocr_pages_limit: Optional[int] = Field(None, ge=0)
    is_active: Optional[bool] = None
    comment: Optional[str] = Field(None, max_length=500)


class ControlCenterFullResponse(BaseModel):
    application: Dict[str, Any]
    features: Dict[str, Any]
    ai_gateway: Dict[str, Any]
    plans: List[Dict[str, Any]]
    audit_trail: List[AdminAuditLogItem]
    last_evaluated_at: datetime


# ====================================================================
# MISSION 07 — SÉCURITÉ AVANCÉE, RÔLES ADMIN & CONFIDENTIALITÉ
# ====================================================================

class AdminTeamMemberItem(BaseModel):
    id: str
    email: str
    full_name: Optional[str] = None
    role: str  # owner, admin, support, analyst
    tier: str
    is_suspended: bool
    created_at: Optional[datetime] = None
    last_active_at: Optional[datetime] = None


class AdminTeamListResponse(BaseModel):
    members: List[AdminTeamMemberItem]
    total_count: int
    current_user_role: str


class AssignRoleRequest(BaseModel):
    user_id: Optional[str] = None
    email: Optional[str] = None
    role: str = Field(..., pattern=r"^(owner|admin|support|analyst|user)$")
    comment: Optional[str] = Field(None, max_length=500)


class AssignRoleResponse(BaseModel):
    success: bool
    user_id: str
    email: str
    previous_role: str
    new_role: str
    message: str


class ExceptionalConversationAccessRequest(BaseModel):
    user_id: str
    conversation_id: str
    ticket_or_incident_id: str
    justification: str = Field(..., min_length=15, max_length=1000)
    confirmation_code: str = Field(..., description="Doit être CONFIRMER_ACCES_EXCEPTIONNEL")


class ExceptionalConversationAccessResponse(BaseModel):
    conversation_id: str
    user_id: str
    title: str
    created_at: datetime
    messages_count: int
    messages: List[Dict[str, Any]]
    access_grant_id: str
    granted_at: datetime
    justification: str




