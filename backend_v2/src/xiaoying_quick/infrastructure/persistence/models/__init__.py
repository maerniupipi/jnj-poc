"""Import all ORM models so metadata contains the complete schema."""

from xiaoying_quick.infrastructure.persistence.models.agent_configs import AgentConfigModel
from xiaoying_quick.infrastructure.persistence.models.artifacts import (
    DatasetEvidenceModel,
    FactModel,
    RunArtifactModel,
)
from xiaoying_quick.infrastructure.persistence.models.branding import WorkspaceBrandingModel
from xiaoying_quick.infrastructure.persistence.models.chat import (
    ChatMessageModel,
    ChatSessionModel,
    ClarificationCaseModel,
    SessionDomainPatchModel,
)
from xiaoying_quick.infrastructure.persistence.models.data_permission import (
    DataPermissionGroupModel,
    DataPermissionMemberModel,
)
from xiaoying_quick.infrastructure.persistence.models.data_sources import (
    AuditEventModel,
    DataSourceModel,
    DataSourceRevisionModel,
    DomainBindingModel,
    SchemaSnapshotModel,
    SourceLabModel,
)
from xiaoying_quick.infrastructure.persistence.models.eval_results import (
    EvalBatchModel,
    EvalResultModel,
)
from xiaoying_quick.infrastructure.persistence.models.feedback import AnswerFeedbackModel, AnswerReviewModel
from xiaoying_quick.infrastructure.persistence.models.identity import IdentityUserModel
from xiaoying_quick.infrastructure.persistence.models.jobs import QuickJobModel
from xiaoying_quick.infrastructure.persistence.models.knowledge import (
    KnowledgeCandidateModel,
    KnowledgeEntryModel,
    PersonalMemoryModel,
    PersonalMemoryRevisionModel,
)
from xiaoying_quick.infrastructure.persistence.models.lab_connection import LabConnectionModel
from xiaoying_quick.infrastructure.persistence.models.model_configs import ModelConfigModel
from xiaoying_quick.infrastructure.persistence.models.registered_tools import RegisteredToolModel
from xiaoying_quick.infrastructure.persistence.models.runs import RunEventModel, RunModel
from xiaoying_quick.infrastructure.persistence.models.semantic import SemanticLayerRevisionModel
from xiaoying_quick.infrastructure.persistence.models.skill_packs import SkillPackModel
from xiaoying_quick.infrastructure.persistence.models.usage import UsageEventModel
from xiaoying_quick.infrastructure.persistence.models.vector_index import VectorIndexModel

__all__ = [
    "AgentConfigModel",
    "AuditEventModel",
    "DataPermissionGroupModel",
    "DataPermissionMemberModel",
    "DataSourceModel",
    "DataSourceRevisionModel",
    "DatasetEvidenceModel",
    "DomainBindingModel",
    "EvalBatchModel",
    "EvalResultModel",
    "AnswerFeedbackModel",
    "AnswerReviewModel",
    "FactModel",
    "IdentityUserModel",
    "ChatMessageModel",
    "ChatSessionModel",
    "ClarificationCaseModel",
    "KnowledgeCandidateModel",
    "KnowledgeEntryModel",
    "ModelConfigModel",
    "LabConnectionModel",
    "PersonalMemoryModel",
    "PersonalMemoryRevisionModel",
    "QuickJobModel",
    "RegisteredToolModel",
    "RunArtifactModel",
    "RunEventModel",
    "RunModel",
    "SchemaSnapshotModel",
    "SemanticLayerRevisionModel",
    "SessionDomainPatchModel",
    "SkillPackModel",
    "SourceLabModel",
    "UsageEventModel",
    "VectorIndexModel",
    "WorkspaceBrandingModel",
]
