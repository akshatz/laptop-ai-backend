import os
import uuid
from datetime import date, datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, EmailStr, Field, computed_field, field_validator, model_serializer

import chart_figures
from answer_chart import chart_data

DEFAULT_CHAT_MODEL = os.environ.get("DEFAULT_CHAT_MODEL", "llama3.2")
MAX_DOCUMENTS_PER_INGEST = 5

# 📋 AUTH SCHEMAS
class UserCreate(BaseModel):
    email: EmailStr
    password: str
    name: str

class UserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    name: str
    role: str
    is_verified: bool
    mfa_enabled: bool
    is_active: bool

    class Config:
        from_attributes = True

class SignedInUser(UserResponse):
    """/auth/me. 0 = this person is never signed out for inactivity."""
    idle_signout_minutes: int = 0

class EmailVerifyRequest(BaseModel):
    token: str

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class LoginResponse(BaseModel):
    mfa_required: bool
    password_reset_required: bool = False
    user: Optional[UserResponse] = None

class MfaOtpVerifyRequest(BaseModel):
    email: EmailStr
    otp_code: str

class PasswordChangeRequest(BaseModel):
    email: EmailStr
    current_password: str
    new_password: str

class PasswordForgotRequest(BaseModel):
    email: EmailStr

class PasswordResetRequest(BaseModel):
    email: EmailStr
    otp_code: str
    new_password: str

# 📋 CHAT / RAG SCHEMAS
class ChatCreate(BaseModel):
    title: str = "New Chat"
    model_id: str = DEFAULT_CHAT_MODEL

class SearchResult(BaseModel):
    chat_id: uuid.UUID
    title: str
    # The words around the match; empty when only the title matched.
    snippet: str

class ChatResponse(BaseModel):
    # An answer is being written in it right now.
    answering: bool = False
    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    model_id: str
    is_pinned: bool
    created_at: datetime
    updated_at: datetime
    collection_ids: list[uuid.UUID] | None = None

    class Config:
        from_attributes = True

class ChatCollections(BaseModel):
    collection_ids: list[uuid.UUID] = Field(max_length=20)

class CollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)

class CollectionDocuments(BaseModel):
    document_ids: list[uuid.UUID] = Field(max_length=100)

class CollectionDocument(BaseModel):
    id: uuid.UUID
    filename: str

class CollectionResponse(BaseModel):
    id: uuid.UUID
    name: str
    owner_name: str
    can_edit: bool
    documents: list[CollectionDocument]

class MessageCreate(BaseModel):
    content: str
    # The model picker in the message box: switch the chat to this installed model (one of
    # /models) for this question and later ones, Regenerate included.
    model: Optional[str] = None

class QuestionEdit(BaseModel):
    content: str = Field(pattern=r"\S")

class MessageFeedback(BaseModel):
    # 1 = like, -1 = dislike, null clears it.
    rating: Optional[Literal[1, -1]] = None
    # Optional, mainly with 👎: what was wrong. Kept only while the rating is set.
    comment: Optional[str] = Field(default=None, max_length=1000)

class FeedbackItem(BaseModel):
    message_id: uuid.UUID
    chat_id: uuid.UUID
    chat_title: str
    model_id: str
    user_name: str
    question: Optional[str] = None
    answer: str
    rating: int
    comment: Optional[str] = None
    created_at: datetime

class FeedbackModelStats(BaseModel):
    model_id: str
    answers: int
    likes: int
    dislikes: int

class FeedbackDashboard(BaseModel):
    # "everyone" for admins, "mine" otherwise.
    scope: str
    days: int
    answers: int
    likes: int
    dislikes: int
    by_model: List[FeedbackModelStats]
    recent: List[FeedbackItem]

class UsageDay(BaseModel):
    date: date
    questions: int
    users: int

class UsageModel(BaseModel):
    model_id: str
    answers: int

class UsageReport(BaseModel):
    days: int
    questions: int
    answers: int
    unanswered: int
    web_searches: int
    regenerated: int
    at_limit: int
    likes: int
    dislikes: int
    chats: int
    documents: int
    active_users: int
    by_day: List[UsageDay]
    by_model: List[UsageModel]

class WebSource(BaseModel):
    title: str
    url: str
    # YYYY-MM-DD when the search result or the page gave one; left out of the response otherwise.
    published: Optional[str] = None

    @model_serializer(mode="wrap")
    def _leave_out_unknown_date(self, handler):
        data = handler(self)
        if data.get("published") is None:
            data.pop("published", None)
        return data

class AnswerVersion(BaseModel):
    # The question it answered, when that was edited afterwards.
    question: Optional[str] = None
    content: str
    feedback: Optional[int] = None
    created_at: datetime

class ChartPoint(BaseModel):
    label: str
    low: Optional[float] = None
    high: Optional[float] = None
    base: Optional[float] = None
    # One per name in AnswerChart.series, when the answer had a table with several number columns.
    values: List[float] = []

class ChartView(BaseModel):
    type: str
    name: str
    figure: dict

class AnswerChart(BaseModel):
    # The plotly figures (chart_figures.py): one per chart type that suits the data.
    views: List[ChartView] = []
    selected: str = "bar"
    note: Optional[str] = None
    prefix: str = ""
    suffix: str = ""
    series: List[str] = []
    points: List[ChartPoint]

class MessageResponse(BaseModel):
    id: uuid.UUID
    chat_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    content: str
    created_at: datetime
    feedback: Optional[int] = None
    feedback_comment: Optional[str] = None
    regenerations: int = 0
    earlier_versions: Optional[List[AnswerVersion]] = None
    web_searched: bool = False
    web_sources: List[WebSource] = []
    follow_ups: List[str] = []

    # NULL in the database: questions, and answers from before these were stored.
    @field_validator("web_searched", "web_sources", "follow_ups", mode="before")
    @classmethod
    def _stored_null(cls, value, info):
        return cls.model_fields[info.field_name].get_default() if value is None else value

    # The question it answers, for the chart's title and type; not sent.
    question: str = Field("", exclude=True)

    # Read from the text each time (answer_chart.py), so nothing extra is stored.
    @computed_field
    @property
    def chart(self) -> Optional[AnswerChart]:
        found = chart_data(self.content) if self.role == "assistant" else None
        return AnswerChart(**found, **chart_figures.views(found, self.question)) if found else None

    class Config:
        from_attributes = True

class DocumentItem(BaseModel):
    text: str
    source: Optional[str] = None

class DocumentIngest(BaseModel):
    documents: List[DocumentItem]

class ChatDocumentResponse(BaseModel):
    id: uuid.UUID
    # Null for other people's documents in the ?all=true list (their chats stay private), except
    # for admins.
    chat_id: Optional[uuid.UUID] = None
    chat_title: Optional[str] = None
    filename: str
    content_type: str
    size_bytes: int
    chunks: int
    version: int = 1
    status: str = "ready"
    error: Optional[str] = None
    created_at: datetime
    owner_id: Optional[uuid.UUID] = None
    owner_name: Optional[str] = None
    # Other people's email: admins only.
    owner_email: Optional[str] = None
    # False for other people's documents in the ?all=true list.
    mine: bool = True
    # Content hash, so the documents library can group copies and versions of a file across chats.
    sha256: Optional[str] = None

class DeletedChat(BaseModel):
    id: uuid.UUID
    title: str
    model_id: str
    created_at: datetime
    deleted_at: datetime
    documents: int = 0

class DeletedDocument(BaseModel):
    id: uuid.UUID
    chat_id: uuid.UUID
    chat_title: str
    filename: str
    size_bytes: int
    version: int = 1
    created_at: datetime
    deleted_at: datetime

class TrashResponse(BaseModel):
    purge_after_days: int
    chats: List[DeletedChat]
    documents: List[DeletedDocument]

class UploadedDocument(BaseModel):
    id: uuid.UUID
    filename: str
    version: int
    # embedding: stored, being embedded in the background (poll /documents); duplicate: the same
    # content is already in this chat, nothing added (id is the existing document's).
    status: str

class DocumentIngestResponse(BaseModel):
    # Documents accepted for embedding (duplicates not counted).
    documents_ingested: int
    documents: List[UploadedDocument] = []

# 🛡️ ADMIN SCHEMAS
class SignedInSession(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    email: str
    role: str
    signed_in_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    # Seen in the last 5 minutes.
    active_now: bool
    user_agent: Optional[str] = None
    is_you: bool = False
    # The session making this request ("This window").
    is_current: bool = False
