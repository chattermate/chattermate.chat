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

import traceback
from fastapi import APIRouter, Depends, HTTPException, status
from app.core import config
from app.core.logger import get_logger
from app.database import get_db, release_connection
from app.models.user import User
from app.core.auth import get_current_user, require_permissions
from app.repositories.ai_config import AIConfigRepository
from app.agents.chat_agent import ChatAgent
from app.core.security import decrypt_api_key
from app.services.usage_metering import model_is_hosted
from app.models.schemas.ai_config import AIConfigCreate, AIConfigResponse, AISetupResponse, AIConfigUpdate
from sqlalchemy.orm import Session
import os

from app.models.ai_config import AIModelType
from app.core.model_catalog import DEFAULT_CHATTERMATE_MODEL, is_known_provider, list_providers, requires_base_url
from app.core.local_model_hint import warn_if_local_model_needs_json_tool
from app.core.outbound_policy import OutboundTargetBlocked, check_outbound_target

# Try to import enterprise modules
try:
    from app.enterprise.repositories.plan import PlanRepository
    from app.enterprise.services.feature_access import require_accessible_subscription
    HAS_ENTERPRISE = True
except ImportError:
    HAS_ENTERPRISE = False

router = APIRouter()
logger = get_logger(__name__)


def check_custom_models_feature_access(current_user: User, db: Session):
    """Check if user has access to custom models feature"""
    if not HAS_ENTERPRISE:
        return  # Allow access in non-enterprise mode
    
    # Accessible = active/trial/past-due-in-period OR cancelled-but-still-in-
    # paid-period; raises 403 when the org has no accessible plan.
    subscription = require_accessible_subscription(db, current_user.organization_id)
    plan_repo = PlanRepository(db)

    # Check if custom models feature is available in the plan
    if not plan_repo.check_feature_availability(str(subscription.plan_id), 'custom_models'):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Custom Models feature is not available in your current plan. Please upgrade to access this feature."
        )


def require_allowed_base_url(base_url: str | None) -> None:
    """Refuse a base URL the outbound policy forbids, in this endpoint's error
    shape. The live key test calls it from the server, so this runs first."""
    try:
        check_outbound_target(base_url, "Base URL")
    except OutboundTargetBlocked as e:
        raise HTTPException(
            status_code=400,
            detail={"error": "Base URL not allowed", "type": "invalid_base_url", "details": str(e)},
        )


# Providers and their suggested models live in app.core.model_catalog (single
# source of truth, also served by GET /ai/providers). Model IDs are not hard-coded
# here anymore: orgs may enter a custom model ID, so validation only checks that the
# provider is known — the live API-key test rejects a bad model ID.


@router.get("/providers")
async def get_providers(
    current_user: User = Depends(require_permissions("manage_ai_config")),
):
    """Return the catalog of selectable providers and their suggested models."""
    return {"providers": list_providers()}


# Override model validation in the schemas
@router.post("/setup", response_model=AISetupResponse)
async def setup_ai(
    config_data: AIConfigCreate,
    current_user: User = Depends(require_permissions("manage_ai_config")),
    db: Session = Depends(get_db)
):
    """Setup AI configuration for the current user's organization"""
    try:
        logger.info("Setting up AI config")
        
        # Validate model selection based on provider
        validate_model_selection(config_data.model_type, config_data.model_name)
        
        # Check if this is a custom model setup (not ChatterMate)
        is_custom_model = not (config_data.model_type.lower() == 'chattermate' and config_data.model_name.lower() == 'chattermate')
        
        # Check feature access for custom models
        if is_custom_model:
            check_custom_models_feature_access(current_user, db)
        
        # Check if using ChatterMate model
        if HAS_ENTERPRISE and config_data.model_type.lower() == 'chattermate' and config_data.model_name.lower() == 'chattermate':
            # Managed model: OpenAI, with the key and model from env
            model_type = AIModelType.CHATTERMATE
            model_name = os.getenv('CHATTERMATE_MODEL_NAME', DEFAULT_CHATTERMATE_MODEL)
            api_key = os.getenv('CHATTERMATE_API_KEY', '')
        
            if not api_key:
                logger.error("ChatterMate API key not found in environment")
                raise HTTPException(
                        status_code=500,
                        detail="ChatterMate API configuration missing"
                )
                
            # Create AI configuration
            ai_config_repo = AIConfigRepository(db)
            ai_config = ai_config_repo.create_config(
                org_id=current_user.organization_id,
                model_type=model_type,
                model_name=model_name,
                api_key=api_key
            )
            
            # Prepare response
            response = AISetupResponse(
                message="AI configuration completed successfully",
                config=AIConfigResponse(
                    id=ai_config.id,
                    organization_id=ai_config.organization_id,
                    model_type=ai_config.model_type,
                    model_name=ai_config.model_name,
                    is_active=ai_config.is_active,
                    settings=ai_config.settings
                )
            )
            
            logger.debug(
                f"ChatterMate AI setup completed for org {current_user.organization_id}")
            return response
        
        # Regular custom model setup
        require_allowed_base_url(config_data.base_url)
        # Test API key before creating config
        try:
            # Live-validate the key+model for any BYO-key provider. This is also
            # what catches an invalid custom (typed) model ID.
            model_type_upper = config_data.model_type.upper()
            if is_known_provider(model_type_upper):
                if requires_base_url(model_type_upper) and not config_data.base_url:
                    raise HTTPException(
                        status_code=400,
                        detail={
                            "error": "Missing base URL",
                            "type": "invalid_base_url",
                            "details": "A base URL is required for the selected provider."
                        }
                    )
                release_connection(db)  # not held through the live key test
                is_valid = await ChatAgent.test_api_key(
                    api_key=config_data.api_key.get_secret_value(),
                    model_type=config_data.model_type,
                    model_name=config_data.model_name,
                    base_url=config_data.base_url
                )
                if not is_valid:
                    raise HTTPException(
                        status_code=400,
                        detail={
                            "error": "Invalid API key",
                            "type": "invalid_api_key",
                            "details": "The provided API key is invalid or does not have access to the selected model."
                        }
                    )
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "API key validation failed",
                    "type": "api_key_validation_error",
                    "details": str(e)
                }
            )


        warn_if_local_model_needs_json_tool(config_data.model_type, config_data.base_url)

        # Create AI configuration
        ai_config_repo = AIConfigRepository(db)
        ai_config = ai_config_repo.create_config(
            org_id=current_user.organization_id,
            model_type=config_data.model_type,
            model_name=config_data.model_name,
            api_key=config_data.api_key.get_secret_value(),
            base_url=config_data.base_url
        )

        # Prepare response
        response = AISetupResponse(
            message="AI configuration completed successfully",
            config=AIConfigResponse(
                id=ai_config.id,
                organization_id=ai_config.organization_id,
                model_type=ai_config.model_type,
                model_name=ai_config.model_name,
                is_active=ai_config.is_active,
                settings=ai_config.settings
            )
        )

        logger.info(
            f"AI setup completed for org {current_user.organization_id}")
        return response

    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        logger.error(f"AI setup error: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to setup AI configuration"
        )


@router.get("/config", response_model=AIConfigResponse)
async def get_organization_ai_config(
    current_user: User = Depends(require_permissions("view_ai_config")),
    db: Session = Depends(get_db)
):
    """Get active AI configuration for the current user's organization"""
    try:
        ai_config_repo = AIConfigRepository(db)
        ai_config = ai_config_repo.get_active_config(
            current_user.organization_id)

        if not ai_config:
            raise HTTPException(
                status_code=404,
                detail="No active AI configuration found"
            )

        return AIConfigResponse(
            id=ai_config.id,
            organization_id=ai_config.organization_id,
            model_type=ai_config.model_type,
            model_name=ai_config.model_name,
            is_active=ai_config.is_active,
            settings=ai_config.settings
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting AI config: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to get AI configuration"
        )


@router.put("/config", response_model=AISetupResponse)
async def update_ai_config(
    config_data: AIConfigUpdate,
    current_user: User = Depends(require_permissions("manage_ai_config")),
    db: Session = Depends(get_db)
):
    """Update AI configuration for the current user's organization"""
    try:
        logger.info(f"Updating AI config for org {current_user.organization_id}")
        
        # Validate model selection based on provider
        validate_model_selection(config_data.model_type, config_data.model_name)
        
        # Check if this is a custom model setup (not ChatterMate)
        is_custom_model = not (config_data.model_type.lower() == 'chattermate' and config_data.model_name.lower() == 'chattermate')
        
        # Check feature access for custom models
        if is_custom_model:
            check_custom_models_feature_access(current_user, db)
        
        # Get current config
        ai_config_repo = AIConfigRepository(db)
        current_config = ai_config_repo.get_active_config(current_user.organization_id)
        
        if not current_config:
            raise HTTPException(
                status_code=404,
                detail="No active AI configuration found to update"
            )
        
        # Check if using ChatterMate model
        if HAS_ENTERPRISE and config_data.model_type.lower() == 'chattermate' and config_data.model_name.lower() == 'chattermate':
            # Managed model: OpenAI, with the key and model from env
            model_type = AIModelType.CHATTERMATE
            model_name = os.getenv('CHATTERMATE_MODEL_NAME', DEFAULT_CHATTERMATE_MODEL)
            api_key = os.getenv('CHATTERMATE_API_KEY', '')
            
            if not api_key:
                logger.error("ChatterMate API key not found in environment")
                raise HTTPException(
                    status_code=500,
                    detail="ChatterMate API configuration missing"
                )
                
            # Update AI configuration
            updated_config = ai_config_repo.update_config(
                config_id=current_config.id,
                model_type=model_type,
                model_name=model_name,
                api_key=api_key
            )
            
            logger.info(f"ChatterMate AI config updated for org {current_user.organization_id}")
        else:
            require_own_key_to_leave_hosted(current_config, config_data)
            # For custom model, validate API key and/or base_url first if either is
            # changing in this request.
            require_allowed_base_url(config_data.base_url)
            model_type_upper = config_data.model_type.upper()
            if is_known_provider(model_type_upper):
                provider_needs_base_url = requires_base_url(model_type_upper)

                # Required up front regardless of whether the API key is being
                # resent - a base_url-only update (e.g. rotating the endpoint while
                # keeping the existing key) must not skip this check.
                if provider_needs_base_url and not config_data.base_url:
                    raise HTTPException(
                        status_code=400,
                        detail={
                            "error": "Missing base URL",
                            "type": "invalid_base_url",
                            "details": "A base URL is required for the selected provider."
                        }
                    )

                # Live-validate whenever the API key or (for a base_url provider) the
                # base_url is changing - a base_url-only change must be tested
                # against the existing key rather than persisted unchecked.
                if config_data.api_key or (provider_needs_base_url and config_data.base_url):
                    try:
                        test_api_key_value = (
                            config_data.api_key.get_secret_value()
                            if config_data.api_key
                            else decrypt_api_key(current_config.encrypted_api_key)
                        )
                        release_connection(db)  # not held through the live key test
                        is_valid = await ChatAgent.test_api_key(
                            api_key=test_api_key_value,
                            model_type=config_data.model_type,
                            model_name=config_data.model_name,
                            base_url=config_data.base_url
                        )
                        if not is_valid:
                            raise HTTPException(
                                status_code=400,
                                detail={
                                    "error": "Invalid API key",
                                    "type": "invalid_api_key",
                                    "details": "The provided API key is invalid or does not have access to the selected model."
                                }
                            )
                    except HTTPException:
                        raise
                    except Exception as e:
                        raise HTTPException(
                            status_code=400,
                            detail={
                                "error": "API key validation failed",
                                "type": "api_key_validation_error",
                                "details": str(e)
                            }
                        )

            # Determine the API key to use
            api_key = None  # None indicates no change
            if config_data.api_key:
                api_key = config_data.api_key.get_secret_value()

            # Update AI configuration
            updated_config = ai_config_repo.update_config(
                config_id=current_config.id,
                model_type=config_data.model_type,
                model_name=config_data.model_name,
                api_key=api_key,
                base_url=config_data.base_url
            )
            
            logger.info(f"AI config updated for org {current_user.organization_id}")
        
        # Prepare response
        response = AISetupResponse(
            message="AI configuration updated successfully",
            config=AIConfigResponse(
                id=updated_config.id,
                organization_id=updated_config.organization_id,
                model_type=updated_config.model_type,
                model_name=updated_config.model_name,
                is_active=updated_config.is_active,
                settings=updated_config.settings
            )
        )
        
        return response
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"AI config update error: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to update AI configuration"
        )


def require_own_key_to_leave_hosted(current_config, config_data) -> None:
    """A hosted config holds the platform's key, not the org's. Keeping it while
    changing provider would hand our key to whatever base_url the request names,
    and put our spend outside the plan's quota."""
    if model_is_hosted(current_config.model_type) and not config_data.api_key:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "API key required",
                "type": "api_key_required",
                "details": "Enter your own API key to use this provider."
            }
        )


def validate_model_selection(model_type: str, model_name: str):
    """Validate the chosen provider and that a model name is present.

    The catalog models are suggestions, not a hard allowlist — an org may enter a
    custom model ID for any known provider. So we only enforce that the provider is
    known and the model name is non-empty; the live API-key test (see setup/update)
    is what actually rejects a bad model ID.
    """

    # ChatterMate is a special case handled separately
    if model_type.upper() == "CHATTERMATE" and model_name.lower() == "chattermate":
        return True

    if not is_known_provider(model_type):
        valid_providers = ", ".join(p["value"] for p in list_providers())
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Unsupported provider",
                "type": "invalid_provider",
                "details": f"Currently only these providers are supported: {valid_providers}"
            }
        )

    if not model_name or not model_name.strip():
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Invalid model selection",
                "type": "invalid_model",
                "details": "A model ID is required for the selected provider."
            }
        )

    return True
