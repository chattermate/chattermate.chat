"""
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""

import os
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Request
from typing import Dict, List, Union
from app.core.logger import get_logger
from app.core.model_catalog import DEFAULT_CHATTERMATE_MODEL
from app.database import get_db, release_connection
from app.models.user import User, UserGroup
from app.core.auth import (
    INBOX_PERMISSIONS,
    get_current_user,
    require_any_permission,
    require_any_unified_permission,
    require_permissions,
    require_unified_permissions,
)
from app.repositories.agent import AgentRepository
from app.repositories.knowledge import KnowledgeRepository
from app.repositories.workflow import WorkflowRepository
from app.models.schemas.agent import AgentUpdate, AgentResponse, AgentCreate, AgentRosterItem, AgentWithCustomizationResponse, HandoverFallbackResponse
from sqlalchemy.orm import Session
from app.models.agent import DEFAULT_HANDOVER_MESSAGE, DEFAULT_OFFLINE_MESSAGE, Agent, AgentCustomization
from app.models.organization import Organization
from app.agents.guardrail_policy import DEFAULT_GUARDRAIL_PROMPT
from app.models.schemas.agent_customization import CustomizationCreate, CustomizationResponse, customization_schema
from uuid import UUID
from app.core.config import settings
from app.services import customization_keys, launcher, telegram_webhooks
from app.services.agent_channels import connected_channels
from app.services.agent_copy import duplicate_agent, other_agent_uses_photo
from app.services.agent_quota import check_agent_quota
from app.services.agent_removal import LastAgentError, delete_agent, removal_impact
from app.services.avatar_image import AvatarRejected, delete_replaced_avatar, store_avatar
from app.services.file_storage import agent_photo_folder
from app.services.handover_team import unassigned_chat_viewers
from app.services.knowledge_source_agent import link_waiting_sources
from app.services.widget_presence import widget_presence
from pydantic import BaseModel
from agno.agent import Agent as AgnoAgent
from app.utils.agno_utils import create_model
from app.utils.rate_limit import limit_instruction_generation

router = APIRouter()
logger = get_logger(__name__)

ALLOWED_MIME_TYPES = {'image/jpeg', 'image/png', 'image/webp'}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB

# Model for instruction generation request
class InstructionPrompt(BaseModel):
    prompt: str
    existing_instructions: List[str] = []  # Optional list of existing instructions

# Model for setting active workflow
class SetActiveWorkflowRequest(BaseModel):
    workflow_id: UUID
    use_workflow: bool = True


# Helper functions for agent access control


def verify_agent_access(agent: Agent, auth_info: dict) -> None:
    """Verify that the authenticated user/session has access to the agent"""
    # Compare UUIDs directly (auth_info["organization_id"] is now a UUID, not a string)
    if agent.organization_id != auth_info["organization_id"]:
        # Return 404 instead of 403 for security - don't reveal resource existence
        raise HTTPException(
            status_code=404,
            detail="Agent not found"
        )


async def save_file(file: UploadFile, organization_id: UUID) -> str:
    """Store an agent photo upload, shrunk to a small WebP, and return its URL.

    The photo is only ever shown as a small avatar, so the original upload is
    never kept: see app/services/avatar_image.py."""
    # Validate file size
    file.file.seek(0, 2)  # Seek to end
    size = file.file.tell()
    file.file.seek(0)  # Reset file position

    if size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"File size exceeds maximum limit of {
                MAX_FILE_SIZE // 1024 // 1024}MB"
        )

    # Validate image type
    if file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Only JPEG, PNG and WebP images are allowed"
        )

    try:
        return await store_avatar(await file.read(), agent_photo_folder(organization_id))
    except AvatarRejected:
        raise HTTPException(
            status_code=400,
            detail="Invalid image file"
        )


@router.post("", response_model=AgentWithCustomizationResponse, status_code=status.HTTP_201_CREATED)
async def create_agent(
    agent_data: AgentCreate,
    current_user: User = Depends(require_permissions("manage_agents")),
    db: Session = Depends(get_db)
):
    """Create a new agent"""
    try:
        agent_repo = AgentRepository(db)
        subscription = check_agent_quota(db, current_user.organization_id)

        # Check if agent with the same name already exists in the organization
        existing_agent = agent_repo.get_by_name(agent_data.name, current_user.organization_id)
        if existing_agent:
            raise HTTPException(
                status_code=400,
                detail=f"Agent with name '{agent_data.name}' already exists"
            )
        
        # Create agent with organization ID from current user
        agent_dict = agent_data.model_dump()
        
        # Override organization_id with the current user's organization
        agent_dict["organization_id"] = current_user.organization_id
        
        # Set display_name to name if not provided
        if "display_name" not in agent_dict or not agent_dict.get("display_name"):
            agent_dict["display_name"] = agent_dict["name"]
        
        # Check rating feature availability and override ask_for_rating if necessary
        if subscription is not None:
            from app.enterprise.repositories.plan import PlanRepository
            plan_repo = PlanRepository(db)
            if not plan_repo.check_feature_availability(str(subscription.plan_id), 'rating'):
                agent_dict["ask_for_rating"] = False
        
        # Create the agent
        # One transaction: the agent and its look's first row (the medium launcher).
        agent = agent_repo.create_agent(commit=False, **agent_dict)
        customization = AgentCustomization(
            agent_id=agent.id, customization_metadata=launcher.first_save_metadata(None))
        db.add(customization)
        waiting = _link_waiting_knowledge(db, current_user.organization_id, agent.id)
        db.commit()
        db.refresh(agent)
        db.refresh(customization)

        response = AgentWithCustomizationResponse(
            id=agent.id,
            name=agent.name,
            display_name=agent.display_name,
            description=agent.description,
            agent_type=agent.agent_type,
            instructions=agent.instructions,
            is_active=agent.is_active,
            organization_id=agent.organization_id,
            customization=CustomizationResponse.model_validate(customization),
            transfer_to_human=agent.transfer_to_human or False,
            ai_replies_enabled=agent.ai_replies_enabled,
            channel_quick_replies=agent.channel_quick_replies,
            ask_for_rating=agent.ask_for_rating or False,
            handoff_collect_email=agent.handoff_collect_email,
            handoff_collect_name=agent.handoff_collect_name,
            enable_rate_limiting=agent.enable_rate_limiting or False,
            overall_limit_per_ip=agent.overall_limit_per_ip or 100,
            requests_per_sec=agent.requests_per_sec or 1.0,
            messages_per_customer_per_minute=agent.messages_per_customer_per_minute,
            replies_per_customer_per_day=agent.replies_per_customer_per_day,
            use_workflow=agent.use_workflow or False,
            active_workflow_id=agent.active_workflow_id,
            allow_attachments=agent.allow_attachments or False,
            allowed_attachment_types=agent.allowed_attachment_types,
            require_token_auth=agent.require_token_auth or False,
            ticketing_enabled=agent.ticketing_enabled if agent.ticketing_enabled is not None else True,
            topic_scope=agent.topic_scope,
            guardrail_prompt=agent.guardrail_prompt,
            guardrail_enabled=agent.guardrail_enabled if agent.guardrail_enabled is not None else True,
            offline_message=agent.offline_message,
            offline_ask_email=agent.offline_ask_email is not False,
            handover_notice_enabled=agent.handover_notice_enabled is not False,
            handover_message=agent.handover_message,
            knowledge=[{"id": k.id, "name": k.source, "type": k.source_type} for k in waiting],
            groups=[]
        )
        
        return response
        
    except HTTPException as e:
        # Re-raise HTTP exceptions
        raise e
    except Exception as e:
        logger.error(f"Error creating agent: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


def _link_waiting_knowledge(db: Session, organization_id: UUID, agent_id: UUID) -> list:
    """An organization's first agent answers from what it added before having
    one. Never fatal: the agent is created either way, and the Knowledge page
    still offers to link what is left."""
    try:
        with db.begin_nested():
            return link_waiting_sources(db, organization_id, agent_id)
    except Exception as e:
        logger.error(f"Could not link waiting knowledge to new agent {agent_id}: {e}")
        return []


def _org_agent_or_404(db: Session, agent_id: UUID, organization_id: UUID) -> Agent:
    agent = AgentRepository(db).get_agent_in_org(agent_id, organization_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


@router.post("/{agent_id}/duplicate", response_model=AgentWithCustomizationResponse,
             status_code=status.HTTP_201_CREATED)
async def duplicate_agent_endpoint(
    agent_id: UUID,
    current_user: User = Depends(require_permissions("manage_agents")),
    db: Session = Depends(get_db)
):
    """A copy of the agent under a free "(copy)" name: settings, look, knowledge,
    groups, MCP tools and lead capture. Widgets, channels, workflows and
    journeys stay with the original (see services/agent_copy)."""
    source = _org_agent_or_404(db, agent_id, current_user.organization_id)
    check_agent_quota(db, current_user.organization_id)
    # photo_url is signed by CustomizationResponse on serialization.
    return duplicate_agent(db, source)


@router.get("/{agent_id}/removal-impact")
async def agent_removal_impact(
    agent_id: UUID,
    current_user: User = Depends(require_permissions("manage_agents")),
    db: Session = Depends(get_db)
):
    """What deleting the agent takes with it, for the confirm dialog."""
    agent = _org_agent_or_404(db, agent_id, current_user.organization_id)
    impact = removal_impact(db, agent)
    return {"widgets": impact.widgets, "channels": impact.channels, "workflows": impact.workflows}


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent_endpoint(
    agent_id: UUID,
    current_user: User = Depends(require_permissions("manage_agents")),
    db: Session = Depends(get_db)
):
    """Delete the agent for good, with its widgets and workflows; its past
    conversations stay in the inbox (see services/agent_removal)."""
    agent = _org_agent_or_404(db, agent_id, current_user.organization_id)
    try:
        delete_agent(db, agent)
    except LastAgentError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="This is your only agent. Create another one before deleting it.")
    logger.info(f"Agent {agent_id} deleted by user {current_user.id}")


def _require_agents_workflow(db: Session, agent: Agent, workflow_id: UUID) -> None:
    """404 unless the workflow is this agent's own: every new session runs the
    agent's active workflow, so another tenant's must never be settable."""
    workflow = WorkflowRepository(db).get_by_id(workflow_id)
    if (not workflow or workflow.organization_id != agent.organization_id
            or workflow.agent_id != agent.id):
        raise HTTPException(status_code=404, detail="Workflow not found")


@router.put("/{agent_id}/shopify", response_model=AgentWithCustomizationResponse)
@router.put("/{agent_id}", response_model=AgentWithCustomizationResponse)
async def update_agent(
    agent_id: UUID,
    update_data: AgentUpdate,
    auth_info: dict = Depends(require_unified_permissions("manage_agents")),
    db: Session = Depends(get_db)
):
    """Update agent details - supports both JWT and Shopify session token auth"""
    try:
        
        agent_repo = AgentRepository(db)
        knowledge_repo = KnowledgeRepository(db)

        # Get existing agent
        agent = agent_repo.get_by_id(agent_id)
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")

        # Verify organization access
        verify_agent_access(agent, auth_info)
        logger.info(f"Updating agent {agent_id} fields: {sorted(update_data.model_fields_set)}")
        
        # Check enterprise subscription limits if enterprise module is available
        try:
            from app.enterprise.repositories.subscription import SubscriptionRepository
            HAS_ENTERPRISE = True
        except ImportError:
            HAS_ENTERPRISE = False

        # Update agent with provided fields, excluding photo_url
        update_dict = update_data.model_dump(
            exclude={'photo_url'}, exclude_unset=True)
        
        # Check rating feature availability and override ask_for_rating if necessary.
        # Applies to both JWT and Personal Access Token (PAT) sessions; Shopify auth
        # enforces plan features separately.
        if HAS_ENTERPRISE and auth_info['auth_type'] in ('jwt', 'pat'):
            from app.enterprise.repositories.plan import PlanRepository
            subscription_repo = SubscriptionRepository(db)
            # Accessible sub (incl. cancelled-but-still-in-paid-period) so a
            # cancelled Pro keeps its rating feature until the period ends.
            subscription = subscription_repo.get_active_subscription(auth_info["organization_id"])

            if subscription:
                plan_repo = PlanRepository(db)
                if not plan_repo.check_feature_availability(str(subscription.plan_id), 'rating'):
                    # If rating feature is not available, force ask_for_rating to False
                    update_dict["ask_for_rating"] = False
        
        if update_dict.get("active_workflow_id") is not None:
            _require_agents_workflow(db, agent, update_dict["active_workflow_id"])

        buttons_turned_on = update_dict.get("channel_quick_replies") is True and not agent.channel_quick_replies
        presence_before = widget_presence(agent)
        agent = agent_repo.update_agent(agent_id, **update_dict)
        if buttons_turned_on:
            # Telegram bots connected before buttons existed don't receive taps yet
            await telegram_webhooks.reregister_for_agent(db, agent.id)
        if widget_presence(agent) != presence_before:
            # Open widgets show Offline (or back Online) without a reload.
            # Imported here: socketio reads every org's CORS origins on import,
            # which this module (loaded early by app.main) must not trigger
            # before all the models exist.
            from app.services.agent_rooms import announce_presence
            await announce_presence(agent)
        # Get knowledge sources for response
        knowledge_items = knowledge_repo.get_by_agent(agent.id)

        # photo_url is signed by CustomizationResponse on serialization — do not
        # assign the signed value onto the ORM object, it gets flushed to the DB.
        customization = agent.customization

        # Prepare response
        response = AgentWithCustomizationResponse(
            id=agent.id,
            name=agent.name,
            display_name=agent.display_name,
            description=agent.description,
            agent_type=agent.agent_type,
            instructions=agent.instructions,
            is_active=agent.is_active,
            use_workflow=agent.use_workflow,
            active_workflow_id=agent.active_workflow_id,
            organization_id=agent.organization_id,
            customization=customization,
            transfer_to_human=agent.transfer_to_human,
            ai_replies_enabled=agent.ai_replies_enabled,
            channel_quick_replies=agent.channel_quick_replies,
            ask_for_rating=agent.ask_for_rating,
            handoff_collect_email=agent.handoff_collect_email,
            handoff_collect_name=agent.handoff_collect_name,
            enable_rate_limiting=agent.enable_rate_limiting,
            overall_limit_per_ip=agent.overall_limit_per_ip,
            requests_per_sec=agent.requests_per_sec,
            messages_per_customer_per_minute=agent.messages_per_customer_per_minute,
            replies_per_customer_per_day=agent.replies_per_customer_per_day,
            allow_attachments=agent.allow_attachments,
            allowed_attachment_types=agent.allowed_attachment_types,
            require_token_auth=agent.require_token_auth,
            ticketing_enabled=agent.ticketing_enabled if agent.ticketing_enabled is not None else True,
            topic_scope=agent.topic_scope,
            guardrail_prompt=agent.guardrail_prompt,
            guardrail_enabled=agent.guardrail_enabled if agent.guardrail_enabled is not None else True,
            offline_message=agent.offline_message,
            offline_ask_email=agent.offline_ask_email is not False,
            handover_notice_enabled=agent.handover_notice_enabled is not False,
            handover_message=agent.handover_message,
            knowledge=[{
                "id": k.id,
                "name": k.source,
                "type": k.source_type
            } for k in knowledge_items],
            groups=agent.groups
        )

        return response

    except HTTPException as e:
        # Re-raise HTTP exceptions
        raise e
    except Exception as e:
        logger.error(f"Agent update error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/roster", response_model=List[AgentRosterItem])
async def get_agent_roster(
    current_user: User = Depends(require_any_permission(*INBOX_PERMISSIONS)),
    db: Session = Depends(get_db)
):
    """Names of the org's AI agents, for the inbox filter.

    Declared above GET /{agent_id}, which takes a UUID — below it, "roster"
    fails UUID parsing and 422s.

    Deliberately not GET /agent/list: AgentResponse carries `instructions` and
    `guardrail_prompt`, and the guardrail prompt tells a reader exactly how to
    phrase a bypass. Filtering conversations needs a name.
    """
    agents = AgentRepository(db).get_all_agents(current_user.organization_id)
    return agents


@router.get("/channels", response_model=Dict[UUID, List[str]])
async def get_agent_channels(
    auth_info: dict = Depends(
        require_any_unified_permission("view_agents", "manage_agents")),
    db: Session = Depends(get_db)
):
    """The channels each agent is connected to besides the website chat, by
    agent id. An agent with none is left out.

    Declared before /{agent_id} so the literal path wins the route match.
    """
    return connected_channels(db, auth_info["organization_id"])


@router.get("/guardrail-default")
async def get_guardrail_default(
    auth_info: dict = Depends(
        require_any_unified_permission("view_agents", "manage_agents")),
    db: Session = Depends(get_db)
):
    """The shipped scope rule, with {org} already filled in.

    The dashboard shows this as the starting text so operators can read and edit
    the actual rule instead of a prose summary of it — which drifted from the real
    wording the first time the default changed. Served from the backend rather
    than duplicated in the frontend so there is one source of truth.

    Declared before /{agent_id} so the literal path wins the route match.
    """
    org = db.query(Organization).filter(
        Organization.id == auth_info["organization_id"]
    ).first()
    label = (org.name or "").strip() if org else ""
    return {"prompt": DEFAULT_GUARDRAIL_PROMPT.replace("{org}", label or "this business")}


@router.get("/offline-message-default")
async def get_offline_message_default(
    auth_info: dict = Depends(
        require_any_unified_permission("view_agents", "manage_agents")),
):
    """What an Offline agent sends when it has no text of its own, for the
    dashboard to show. Served from here so the wording has one source.

    Declared before /{agent_id} so the literal path wins the route match.
    """
    return {"message": DEFAULT_OFFLINE_MESSAGE}


@router.get("/handover-message-default")
async def get_handover_message_default(
    auth_info: dict = Depends(
        require_any_unified_permission("view_agents", "manage_agents")),
):
    """What a channel customer is told when a teammate joins, when the agent
    has no text of its own. Declared before /{agent_id}, as above."""
    return {"message": DEFAULT_HANDOVER_MESSAGE}


@router.get("/handover-fallback", response_model=HandoverFallbackResponse)
async def get_handover_fallback(
    auth_info: dict = Depends(
        require_any_unified_permission("view_agents", "manage_agents")),
    db: Session = Depends(get_db),
):
    """Who gets the chats an agent hands over when it has no group, or nobody is
    in it. Declared before /{agent_id}, as above."""
    people = unassigned_chat_viewers(db, auth_info["organization_id"])
    return HandoverFallbackResponse(names=sorted((person.full_name or person.email for person in people), key=str.casefold))


@router.get("/customization-schema")
async def get_customization_schema(
    auth_info: dict = Depends(
        require_any_unified_permission("view_agents", "manage_agents")),
):
    """Every setting of an agent's chat look, with its allowed values. Tools
    that build their own forms or actions read it (the setup assistant's
    actions are generated from it), so a new setting reaches them without
    code.

    Declared before /{agent_id} so the literal path wins the route match.
    """
    return customization_schema()


@router.get("/list/shopify", response_model=List[AgentWithCustomizationResponse])
@router.get("/list", response_model=List[AgentWithCustomizationResponse])
async def get_organization_agents(
    auth_info: dict = Depends(
        require_any_unified_permission("view_agents", "manage_agents")),
    db: Session = Depends(get_db)
):
    """Get organization agents - supports both JWT and Shopify session token auth"""
    try:
        
        agent_repo = AgentRepository(db)
        knowledge_repo = KnowledgeRepository(db)
        agents = agent_repo.get_all_agents(
            auth_info["organization_id"], with_customization=True)
        # One query for all agents: one per agent slowed the list as agents grew
        knowledge_by_agent = knowledge_repo.get_by_agents(agent.id for agent in agents)

        response = []
        for agent in agents:
            knowledge_items = knowledge_by_agent.get(agent.id, [])

            # photo_url is signed by CustomizationResponse on serialization.
            customization = agent.customization

            agent_data = AgentWithCustomizationResponse(
                id=agent.id,
                name=agent.name,
                display_name=agent.display_name,
                description=agent.description,
                agent_type=agent.agent_type,
                instructions=agent.instructions,
                is_active=agent.is_active,
                organization_id=agent.organization_id,
                transfer_to_human=agent.transfer_to_human or False,
                ai_replies_enabled=agent.ai_replies_enabled,
                channel_quick_replies=agent.channel_quick_replies,
                ask_for_rating=agent.ask_for_rating or False,
                handoff_collect_email=agent.handoff_collect_email,
                handoff_collect_name=agent.handoff_collect_name,
                enable_rate_limiting=agent.enable_rate_limiting or False,
                overall_limit_per_ip=agent.overall_limit_per_ip or 100,
                requests_per_sec=agent.requests_per_sec or 1.0,
                messages_per_customer_per_minute=agent.messages_per_customer_per_minute,
                replies_per_customer_per_day=agent.replies_per_customer_per_day,
                use_workflow=agent.use_workflow or False,
                active_workflow_id=agent.active_workflow_id,
                created_at=agent.created_at,
                updated_at=agent.updated_at,
                allow_attachments=agent.allow_attachments or False,
                allowed_attachment_types=agent.allowed_attachment_types,
                require_token_auth=agent.require_token_auth or False,
                ticketing_enabled=agent.ticketing_enabled if agent.ticketing_enabled is not None else True,
                topic_scope=agent.topic_scope,
                guardrail_prompt=agent.guardrail_prompt,
                guardrail_enabled=agent.guardrail_enabled if agent.guardrail_enabled is not None else True,
                offline_message=agent.offline_message,
                offline_ask_email=agent.offline_ask_email is not False,
                handover_notice_enabled=agent.handover_notice_enabled is not False,
                handover_message=agent.handover_message,
                knowledge=[{
                    "id": k.id,
                    "name": k.source,
                    "type": k.source_type
                } for k in knowledge_items],
                customization=customization,
                groups=agent.groups
            )
            response.append(agent_data)

        return response

    except Exception as e:
        logger.error(f"Error getting agents: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{agent_id}/customization/shopify", response_model=CustomizationResponse)
@router.post("/{agent_id}/customization", response_model=CustomizationResponse)
async def create_agent_customization(
    agent_id: UUID,
    customization_data: CustomizationCreate,
    auth_info: dict = Depends(require_unified_permissions("manage_agents")),
    db: Session = Depends(get_db)
):
    """Create or update agent customization - supports both JWT and Shopify session token auth"""
    try:
        
        # Get agent
        agent = db.query(Agent).filter(Agent.id == agent_id).first()
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")

        # Verify organization access
        verify_agent_access(agent, auth_info)

        # Get existing customization or create new one. Locked: the metadata is
        # read, changed and written back, and keys saved apart change it too.
        db_customization = db.query(AgentCustomization).filter(
            AgentCustomization.agent_id == agent_id
        ).with_for_update().first()

        if 'customization_metadata' in customization_data.model_fields_set:
            stored_metadata = db_customization.customization_metadata if db_customization else None
            customization_data.customization_metadata = launcher.check_metadata_write(
                db,
                auth_info["organization_id"],
                stored_metadata,
                customization_keys.keep_saved_apart(stored_metadata, customization_data.customization_metadata),
            )

        if db_customization:
            # Update existing customization
            for field, value in customization_data.model_dump(exclude_unset=True).items():
                if field != 'id':  # Don't update the ID
                    setattr(db_customization, field, value)
        else:
            # Create new customization
            new_customization = customization_data.model_dump(exclude={'id'})
            new_customization['customization_metadata'] = launcher.first_save_metadata(
                new_customization.get('customization_metadata'))
            db_customization = AgentCustomization(agent_id=agent_id, **new_customization)
            db.add(db_customization)

        db.commit()
        db.refresh(db_customization)

        # photo_url is signed by CustomizationResponse on serialization. Assigning
        # it here would leave the refreshed instance dirty and persist the
        # signature on the next flush.
        return db_customization

    except HTTPException as e:
        # Re-raise HTTP exceptions
        raise e
    except Exception as e:
        logger.error(f"Error creating agent customization: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{agent_id}/customization/photo/shopify", response_model=CustomizationResponse)
@router.post("/{agent_id}/customization/photo", response_model=CustomizationResponse)
async def upload_agent_photo(
    agent_id: UUID,
    photo: UploadFile = File(...),
    auth_info: dict = Depends(require_unified_permissions("manage_agents")),
    db: Session = Depends(get_db)
):
    """Upload agent profile photo - supports both JWT and Shopify session token auth"""
    try:
        
        agent = db.query(Agent).filter(Agent.id == agent_id).first()
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")

        # Verify organization access
        verify_agent_access(agent, auth_info)

        # Get existing customization to check for old photo
        db_customization = db.query(AgentCustomization).filter(
            AgentCustomization.agent_id == agent_id
        ).first()
        old_photo_url = db_customization.photo_url if db_customization else None

        # Store the new photo first: a rejected upload must leave the old one working.
        photo_url = await save_file(photo, auth_info["organization_id"])

        # Update or create customization
        if db_customization:
            db_customization.photo_url = photo_url
        else:
            db_customization = AgentCustomization(
                agent_id=agent_id,
                photo_url=photo_url,
                customization_metadata=launcher.first_save_metadata(None)
            )
            db.add(db_customization)

        db.commit()
        db.refresh(db_customization)

        # Only now that nothing points at it: a duplicate may still share it.
        if not other_agent_uses_photo(db, old_photo_url, agent_id):
            await delete_replaced_avatar(old_photo_url, agent_photo_folder(auth_info["organization_id"]))

        # photo_url is signed by CustomizationResponse on serialization. Assigning
        # it here would leave the refreshed instance dirty and persist the
        # signature on the next flush.
        return db_customization

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading agent photo: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload photo"
        )


@router.put("/{agent_id}/groups", response_model=AgentWithCustomizationResponse)
async def update_agent_groups(
    agent_id: UUID,
    group_ids: List[UUID],
    current_user: User = Depends(require_permissions("manage_agents")),
    db: Session = Depends(get_db)
):
    """Update agent's assigned groups"""
    try:
        # Get agent
        agent = db.query(Agent).filter(Agent.id == agent_id).first()
        if not agent or agent.organization_id != current_user.organization_id:
            raise HTTPException(status_code=404, detail="Agent not found")

        # Verify all groups exist and belong to same organization
        groups = db.query(UserGroup).filter(
            UserGroup.id.in_(group_ids),
            UserGroup.organization_id == current_user.organization_id
        ).all()

        if len(groups) != len(group_ids):
            raise HTTPException(status_code=400, detail="Invalid group IDs provided")

        # Update agent's groups
        agent.groups = groups
        db.commit()
        db.refresh(agent)

        # Prepare response
        knowledge_repo = KnowledgeRepository(db)
        knowledge_items = knowledge_repo.get_by_agent(agent.id)
        customization = agent.customization
        return AgentWithCustomizationResponse(
            id=agent.id,
            name=agent.name,
            display_name=agent.display_name,
            description=agent.description,
            agent_type=agent.agent_type,
            instructions=agent.instructions,
            is_active=agent.is_active,
            use_workflow=agent.use_workflow,
            active_workflow_id=agent.active_workflow_id,
            organization_id=agent.organization_id,
            customization=customization,
            transfer_to_human=agent.transfer_to_human,
            ai_replies_enabled=agent.ai_replies_enabled,
            channel_quick_replies=agent.channel_quick_replies,
            ask_for_rating=agent.ask_for_rating,
            handoff_collect_email=agent.handoff_collect_email,
            handoff_collect_name=agent.handoff_collect_name,
            enable_rate_limiting=agent.enable_rate_limiting,
            overall_limit_per_ip=agent.overall_limit_per_ip,
            requests_per_sec=agent.requests_per_sec,
            messages_per_customer_per_minute=agent.messages_per_customer_per_minute,
            replies_per_customer_per_day=agent.replies_per_customer_per_day,
            allow_attachments=agent.allow_attachments,
            allowed_attachment_types=agent.allowed_attachment_types,
            require_token_auth=agent.require_token_auth,
            ticketing_enabled=agent.ticketing_enabled if agent.ticketing_enabled is not None else True,
            topic_scope=agent.topic_scope,
            guardrail_prompt=agent.guardrail_prompt,
            guardrail_enabled=agent.guardrail_enabled if agent.guardrail_enabled is not None else True,
            offline_message=agent.offline_message,
            offline_ask_email=agent.offline_ask_email is not False,
            handover_notice_enabled=agent.handover_notice_enabled is not False,
            handover_message=agent.handover_message,
            groups=agent.groups,
            knowledge=[{
                "id": k.id,
                "name": k.source,
                "type": k.source_type
            } for k in knowledge_items]
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating agent groups: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update agent groups"
        )


@router.get("/{agent_id}/shopify", response_model=AgentWithCustomizationResponse)
@router.get("/{agent_id}", response_model=AgentWithCustomizationResponse)
async def get_agent_by_id(
    agent_id: UUID,
    auth_info: dict = Depends(
        require_any_unified_permission("view_agents", "manage_agents")),
    db: Session = Depends(get_db)
):
    """Get agent by ID with customization - supports both JWT and Shopify session token auth"""
    
    agent_repo = AgentRepository(db)
    agent = agent_repo.get_by_id(agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    # Check if agent belongs to the authenticated organization
    verify_agent_access(agent, auth_info)
    
    # photo_url is signed by CustomizationResponse on serialization.
    
    return agent












@router.post("/generate-instructions", response_model=List[str])
@limit_instruction_generation
async def generate_instructions(
    request: Request,
    prompt_data: InstructionPrompt,
    current_user: User = Depends(require_permissions("manage_agents")),
    db: Session = Depends(get_db)
):
    """Generate agent instructions using AI"""
    try:
        # Get prompt and existing instructions from request
        prompt = prompt_data.prompt.strip()
        existing_instructions = prompt_data.existing_instructions
        
        # Validate prompt
        if not prompt:
            raise HTTPException(
                status_code=400,
                detail="Prompt cannot be empty"
            )
        
        if len(prompt) > 1000:
            raise HTTPException(
                status_code=400,
                detail="Prompt exceeds maximum length of 1000 characters"
            )
        
        # Check if enterprise module is available
        try:
            from app.enterprise.repositories.subscription import SubscriptionRepository
            HAS_ENTERPRISE = True
        except ImportError:
            HAS_ENTERPRISE = False
        
        # Get API key and model - first check for ChatterMate config if enterprise is available
        api_key = ""
        model_name = ""
        model_type = ""
        base_url = None

        if HAS_ENTERPRISE:
            # Managed model: OpenAI, with the key and model from env
            model_type = 'OPENAI'
            model_name = os.getenv('CHATTERMATE_MODEL_NAME', DEFAULT_CHATTERMATE_MODEL)
            api_key = os.getenv('CHATTERMATE_API_KEY', '')
            
            if not api_key:
                logger.error("ChatterMate API key not found in environment")
                raise HTTPException(
                    status_code=500,
                    detail="ChatterMate API configuration missing"
                )
        else:
            # Get from organization's AI config
            from app.repositories.ai_config import AIConfigRepository
            ai_config_repo = AIConfigRepository(db)
            ai_config = ai_config_repo.get_active_config(current_user.organization_id)
            
            if not ai_config:
                raise HTTPException(
                    status_code=404,
                    detail="No AI configuration found for your organization"
                )
            
            model_type = ai_config.model_type
            model_name = ai_config.model_name
            api_key = ai_config.api_key
            base_url = (ai_config.settings or {}).get('base_url')

            if not api_key:
                raise HTTPException(
                    status_code=500,
                    detail="API configuration missing from your organization settings"
                )
        
        # Create an instruction generation system message with context
        system_message = """
        You are an expert at creating instructions for AI assistants from scratch or modify existing instructions based on user's prompt.
        Your task is to generate a set of clear, concise, and effective instructions based on the user's prompt.
        
        Follow these guidelines:
        1. Each instruction should be specific and actionable
        2. Avoid contradictions between instructions
        3. Cover different aspects of the agent's behavior and knowledge
        4. Include limitations and boundaries where appropriate
        5. Format your response as a list of instructions, with each instruction separated by a newline
        6. Return between 3-7 instructions total
        7. Each instruction should be 1-3 sentences for clarity
        8. Focus on creating versatile instructions that will work well for customer service
        
        If existing instructions are provided:
        1. Review and understand the existing instructions
        2. Avoid duplicating existing instructions
        3. Focus on complementing or enhancing the existing instructions
        4. If modifying existing instructions, preserve their core intent while improving clarity
        5. Maintain the existing instructions' order and format when adding new instructions, dont add at starting if existing instructions has starting phrase, rewrite to fit in existing instructions
        
        Final output append with existing instruction and give complete one
        Return ONLY the instructions as a list, with no additional explanation or commentary.
        The instructions should be immediately usable in an AI agent configuration.
        """
        
        # Create a temporary agent for generation using the utility function
        model = create_model(
            model_type=model_type,
            api_key=api_key,
            model_name=model_name,
            max_tokens=800,
            base_url=base_url
        )
        
        generator = AgnoAgent(
            name="Instruction Generator",
            model=model,
            instructions=system_message,
            debug_mode=settings.ENVIRONMENT == "development"
        )
        
        # Generate instructions with context
        user_message = f"Please generate instructions for an AI agent with the following purpose: {prompt}"
        if existing_instructions:
            existing_instructions_text = "\n".join(f"- {instr}" for instr in existing_instructions)
            user_message += f"\n\nExisting instructions for context:\n{existing_instructions_text}"
        
        release_connection(db)  # not held through the model call
        response = await generator.arun(user_message)
        
        # Parse response to get instructions list
        response_text = response.content if hasattr(response, 'content') else str(response)
        
        # Split the response into separate instructions
        instructions = []
        for line in response_text.strip().split('\n'):
            line = line.strip()
            # Skip empty lines and list markers
            if line and not line.startswith('```') and not line.endswith('```'):
                # Remove list markers if present (1., -, *, etc.)
                clean_line = line
                if line[0].isdigit() and line[1:3] in ['. ', '- ', ') ']:
                    clean_line = line[3:].strip()
                elif line[0] in ['-', '*', '•']:
                    clean_line = line[1:].strip()
                
                if clean_line:
                    instructions.append(clean_line)
        
        # Ensure the instructions are within limits
        total_length = sum(len(instruction) for instruction in instructions)
        if total_length > 2000:
            # Trim instructions to fit within 1500 characters
            result = []
            current_length = 0
            for instruction in instructions:
                if current_length + len(instruction) <= 1500:
                    result.append(instruction)
                    current_length += len(instruction)
                else:
                    # Try to add a truncated version of the instruction
                    remaining = 2000 - current_length
                    if remaining > 50:  # Only add if we can include something meaningful
                        truncated = instruction[:remaining - 3] + "..."
                        result.append(truncated)
                    break
            instructions = result
        
        return instructions
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating instructions: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to generate instructions"
        )
