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

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.widget import _visitor_customization
from app.api.widget_frame import launcher_logo
from app.core.brand import BRAND_COLORS
from app.models.agent import AgentCustomization
from app.models.schemas.agent_customization import (
    ChatStyle,
    CustomizationCreate,
    CustomizationResponse,
    WidgetPosition,
)
from app.services import launcher, launcher_logo_file, widget_bootstrap
from app.services.file_storage import UploadTooLarge
from app.services.launcher_logo import MAX_LOGO_BYTES


@pytest.fixture(autouse=True)
def _empty_caches():
    launcher._signed_url_cache.clear()
    launcher_logo_file.clear()


def _agent(metadata, icon_url=None):
    customization = SimpleNamespace(customization_metadata=metadata, icon_url=icon_url)
    return SimpleNamespace(customization=customization, organization_id=uuid4())


class TestLauncherSchema:
    def _launcher(self, value):
        return CustomizationCreate(customization_metadata={"launcher": value}).customization_metadata["launcher"]

    def test_valid_values_are_kept_as_plain_strings(self):
        value = {"icon": "chat", "size": "sm", "shape": "circle", "animation": "bounce", "background": "white"}
        assert self._launcher(value) == value

    @pytest.mark.parametrize("key,value", [
        ("icon", "wave"), ("size", "xl"), ("shape", "rounded"), ("animation", "orbit"), ("background", "red"),
        ("icon", "x;}body{display:none"),
    ])
    def test_unknown_values_are_refused(self, key, value):
        with pytest.raises(ValidationError):
            self._launcher({key: value})

    def test_unknown_keys_are_dropped_and_unset_keys_not_stored(self):
        assert self._launcher({"size": "md", "evil": "x"}) == {"size": "md"}

    def test_null_clears(self):
        assert CustomizationCreate(customization_metadata={"launcher": None}).customization_metadata == {"launcher": None}

    def test_validated_without_widget_display_and_alongside_it(self):
        with pytest.raises(ValidationError):
            CustomizationCreate(customization_metadata={"launcher": {"size": "xl"}})
        with pytest.raises(ValidationError):
            CustomizationCreate(customization_metadata={"widget_display": {"mode": "floating"}, "launcher": {"size": "xl"}})
        with pytest.raises(ValidationError):
            CustomizationCreate(customization_metadata={"widget_display": {"width": 1}, "launcher": {"size": "md"}})

    def test_free_form_keys_untouched(self):
        assert CustomizationCreate(customization_metadata={"avatar_style": "orb"}).customization_metadata == {"avatar_style": "orb"}

    def test_a_posted_logo_url_is_ignored(self):
        posted = CustomizationCreate(icon_url="https://evil.example/x.png")
        assert "icon_url" not in posted.model_dump()
        assert not hasattr(posted, "icon_url")

    def test_response_still_carries_the_logo(self):
        response = CustomizationResponse(id=1, agent_id=uuid4(), icon_url="/api/v1/uploads/agents/x/a.webp")
        assert response.model_dump()["icon_url"] == "/api/v1/uploads/agents/x/a.webp"


class TestAddsPaidOptions:
    @pytest.mark.parametrize("stored,incoming,expected", [
        ({}, {"size": "sm", "icon": "chat", "animation": "bounce"}, False),
        ({}, {"icon": "logo"}, True),
        ({}, {"animation": "swoosh"}, True),
        ({"animation": "glow"}, {"animation": "swoosh"}, True),
        ({"icon": "logo", "animation": "glow"}, {"icon": "logo", "animation": "glow", "size": "sm"}, False),
        ({"icon": "logo"}, {"icon": "chat"}, False),
        (None, None, False),
    ])
    def test_cases(self, stored, incoming, expected):
        assert launcher.adds_paid_options(stored, incoming) is expected


class TestCheckMetadataWrite:
    def test_new_paid_option_needs_the_plan(self):
        refused = HTTPException(status_code=403, detail=launcher.UPGRADE_MESSAGE)
        with patch("app.services.launcher.check_feature_access", side_effect=refused) as gate:
            with pytest.raises(HTTPException) as raised:
                launcher.check_metadata_write(MagicMock(), uuid4(), {}, {"launcher": {"animation": "glow"}})
        assert raised.value.status_code == 403
        assert gate.call_args.args[2] == "custom_branding"

    def test_downgraded_org_can_save_with_unchanged_paid_values(self):
        stored = {"launcher": {"icon": "logo", "animation": "swoosh"}}
        incoming = {"launcher": {"icon": "logo", "animation": "swoosh", "size": "sm"}, "avatar_style": "orb"}
        with patch("app.services.launcher.check_feature_access") as gate:
            result = launcher.check_metadata_write(MagicMock(), uuid4(), stored, incoming)
        gate.assert_not_called()
        assert result["launcher"]["size"] == "sm"
        assert result["avatar_style"] == "orb"

    def test_saves_without_a_launcher_skip_the_check(self):
        with patch("app.services.launcher.check_feature_access") as gate:
            assert launcher.check_metadata_write(MagicMock(), uuid4(), {}, {"avatar_style": "orb"}) == {"avatar_style": "orb"}
            assert launcher.check_metadata_write(MagicMock(), uuid4(), {}, None) is None
        gate.assert_not_called()

    @pytest.mark.parametrize("incoming", [{"avatar_style": "orb"}, {}])
    def test_a_save_that_leaves_the_launcher_out_keeps_the_stored_one(self, incoming):
        stored = {"launcher": {"size": "md", "logo_transparent": True}}
        with patch("app.services.launcher.check_feature_access") as gate:
            result = launcher.check_metadata_write(MagicMock(), uuid4(), stored, incoming)
        gate.assert_not_called()
        assert result == {**incoming, "launcher": {"size": "md", "logo_transparent": True}}

    def test_an_explicit_null_still_clears_the_launcher(self):
        stored = {"launcher": {"size": "md"}}
        assert launcher.check_metadata_write(MagicMock(), uuid4(), stored, {"launcher": None}) == {"launcher": None}
        assert launcher.check_metadata_write(MagicMock(), uuid4(), stored, None) is None

    def test_logo_transparent_comes_from_the_store_not_the_form(self):
        stored = {"launcher": {"logo_transparent": False}}
        result = launcher.check_metadata_write(MagicMock(), uuid4(), stored, {"launcher": {"logo_transparent": True}})
        assert result["launcher"]["logo_transparent"] is False
        result = launcher.check_metadata_write(MagicMock(), uuid4(), {}, {"launcher": {"logo_transparent": True, "size": "sm"}})
        assert "logo_transparent" not in result["launcher"]


class TestForVisitors:
    def test_free_options_skip_the_plan_lookup(self):
        agent = _agent({"launcher": {"icon": "chat", "size": "sm"}}, icon_url="https://b.s3.amazonaws.com/a.webp")
        with patch("app.services.launcher.plan_feature_on") as allowed:
            metadata, logo = launcher.for_visitors(MagicMock(), agent)
        allowed.assert_not_called()
        assert metadata["launcher"] == {"icon": "chat", "size": "sm"}
        assert logo is None

    def test_no_launcher_saved(self):
        metadata, logo = launcher.for_visitors(MagicMock(), _agent(None))
        assert metadata == {} and logo is None

    def test_lapsed_plan_falls_back_without_touching_the_stored_choice(self):
        stored = {"launcher": {"icon": "logo", "animation": "swoosh", "background": "none", "size": "sm"}, "widget_display": {"side": "left"}}
        agent = _agent(stored, icon_url="/api/v1/uploads/agents/x/a.webp")
        with patch("app.services.launcher.plan_feature_on", return_value=False):
            metadata, logo = launcher.for_visitors(MagicMock(), agent)
        assert logo is None
        assert metadata["launcher"]["icon"] == "dots"
        assert metadata["launcher"]["animation"] == "classic"
        assert metadata["launcher"]["size"] == "sm"
        assert metadata["widget_display"] == {"side": "left"}
        assert agent.customization.customization_metadata["launcher"]["icon"] == "logo"
        assert agent.customization.customization_metadata["launcher"]["animation"] == "swoosh"

    def test_paid_org_gets_an_absolute_url_on_local_storage(self):
        agent = _agent({"launcher": {"icon": "logo"}}, icon_url="/api/v1/uploads/agents/x/a.webp")
        with patch("app.services.launcher.plan_feature_on", return_value=True), \
                patch("app.services.launcher.settings.S3_FILE_STORAGE", False), \
                patch("app.services.help_center_images.settings.BACKEND_URL", "http://localhost:8000/"):
            _, logo = launcher.for_visitors(MagicMock(), agent)
        assert logo == "http://localhost:8000/api/v1/uploads/agents/x/a.webp"

    def test_signed_url_is_reused_so_browsers_can_cache_the_image(self):
        agent = _agent({"launcher": {"icon": "logo"}}, icon_url="https://b.s3.amazonaws.com/a.webp")
        with patch("app.services.launcher.plan_feature_on", return_value=True), \
                patch("app.services.launcher.settings.S3_FILE_STORAGE", True), \
                patch("app.services.launcher.sign_s3_url", side_effect=["signed-1", "signed-2"]) as sign:
            first = launcher.for_visitors(MagicMock(), agent)[1]
            second = launcher.for_visitors(MagicMock(), agent)[1]
        assert first == second == "signed-1"
        assert sign.call_count == 1

    def test_logo_chosen_but_file_gone_shows_dots(self):
        agent = _agent({"launcher": {"icon": "logo", "animation": "glow"}})
        with patch("app.services.launcher.plan_feature_on", return_value=True):
            metadata, logo = launcher.for_visitors(MagicMock(), agent)
        assert logo is None
        assert metadata["launcher"] == {"icon": "dots", "animation": "glow"}

    def test_paid_animation_alone_serves_no_logo(self):
        agent = _agent({"launcher": {"icon": "chat", "animation": "swoosh"}}, icon_url="https://b.s3.amazonaws.com/a.webp")
        with patch("app.services.launcher.plan_feature_on", return_value=True):
            metadata, logo = launcher.for_visitors(MagicMock(), agent)
        assert metadata["launcher"]["animation"] == "swoosh"
        assert logo is None

    def test_asks_the_plan_about_custom_branding(self):
        agent = _agent({"launcher": {"animation": "glow"}})
        with patch("app.services.launcher.plan_feature_on", return_value=True) as plan:
            launcher.for_visitors(MagicMock(), agent)
        assert plan.call_args.args[1:] == (agent.organization_id, "custom_branding")

    def test_uncustomized_agents_start_medium(self):
        assert launcher.uncustomized_defaults() == {"customization_metadata": {"launcher": {"size": "md"}}}


class TestBothVisitorRoutesAreGated:
    """The widget boots from one route and re-applies the other's answer, so a
    logo that slips through either one reaches the page."""

    def _agent(self):
        customization = AgentCustomization(
            icon_url="/api/v1/uploads/agents/x/a.webp",
            chat_style=ChatStyle.CHATBOT,
            widget_position=WidgetPosition.FLOATING,
            customization_metadata={"launcher": {"icon": "logo", "animation": "glow"}},
        )
        return SimpleNamespace(customization=customization, organization_id=uuid4(), ai_replies_enabled=True)

    @pytest.mark.parametrize("allowed,icon,animation", [(True, "logo", "glow"), (False, "dots", "classic")])
    def test_get_route(self, allowed, icon, animation):
        with patch("app.services.launcher.plan_feature_on", return_value=allowed), \
                patch("app.services.launcher.settings.S3_FILE_STORAGE", False):
            served = _visitor_customization(MagicMock(), self._agent())
        body = served.model_dump()
        assert body["customization_metadata"]["launcher"]["icon"] == icon
        assert body["customization_metadata"]["launcher"]["animation"] == animation
        assert bool(body["launcher_logo_url"]) is allowed
        assert "icon_url" not in body

    @pytest.mark.asyncio
    @pytest.mark.parametrize("allowed,icon,animation", [(True, "logo", "glow"), (False, "dots", "classic")])
    async def test_bootstrap(self, allowed, icon, animation):
        with patch("app.services.launcher.plan_feature_on", return_value=allowed), \
                patch("app.services.launcher.settings.S3_FILE_STORAGE", False):
            served = await widget_bootstrap._customization(MagicMock(), self._agent())
        assert served["customization_metadata"]["launcher"]["icon"] == icon
        assert served["customization_metadata"]["launcher"]["animation"] == animation
        assert bool(served["launcher_logo_url"]) is allowed
        assert "icon_url" not in served

    @pytest.mark.parametrize("allowed,icon,animation", [(True, "logo", "glow"), (False, "dots", "classic")])
    def test_frame_page_look(self, allowed, icon, animation):
        with patch("app.services.launcher.plan_feature_on", return_value=allowed), \
                patch("app.services.launcher.settings.S3_FILE_STORAGE", False):
            look = self._frame_look(self._agent())
        assert look["launcher"]["icon"] == icon
        assert look["launcher"]["animation"] == animation
        assert bool(look["launcher_logo_url"]) is allowed

    @pytest.mark.asyncio
    @pytest.mark.parametrize("allowed", [True, False])
    async def test_frame_page_look_matches_the_widgets_own(self, allowed):
        """The loader applies both as the whole launcher, so they must say the same."""
        agent = self._agent()
        agent.customization.chat_bubble_color = "#123456"
        agent.customization.customization_metadata = {
            **agent.customization.customization_metadata, "widget_display": {"side": "left"}}
        with patch("app.services.launcher.plan_feature_on", return_value=allowed), \
                patch("app.services.launcher.settings.S3_FILE_STORAGE", False):
            look = self._frame_look(agent)
            served = await widget_bootstrap._customization(MagicMock(), agent)
        # What useWidgetCustomization posts as CUSTOMIZATION_UPDATE, launcher part
        assert look == {
            "chat_bubble_color": served["chat_bubble_color"],
            "chat_style": served["chat_style"],
            "widget_display": served["customization_metadata"].get("widget_display"),
            "launcher": served["customization_metadata"].get("launcher"),
            "launcher_logo_url": served["launcher_logo_url"],
            # The loader's words: none for an English widget
            "copy": None,
            # The size a chat UI layer opens at: none without one
            "layer_window": None,
            # A live workspace's launcher has no TEST pill
            "test_workspace": False,
        }

    def test_frame_page_look_for_an_agent_with_no_customization(self):
        look = self._frame_look(SimpleNamespace(customization=None, organization_id=None))
        assert look == {
            "chat_bubble_color": None,
            "chat_style": None,
            "widget_display": None,
            "launcher": launcher.uncustomized_defaults()["customization_metadata"]["launcher"],
            "launcher_logo_url": None,
            "copy": None,
            # The size a chat UI layer opens at: none without one
            "layer_window": None,
            # A live workspace's launcher has no TEST pill
            "test_workspace": False,
        }

    def test_no_frame_page_look_without_an_agent(self):
        assert self._frame_look(None) is None

    @staticmethod
    def _frame_look(agent):
        repo = MagicMock()
        repo.get_widget_agent.return_value = agent
        with patch("app.services.widget_bootstrap.WidgetRepository", return_value=repo):
            return widget_bootstrap.launcher_look(MagicMock(), SimpleNamespace(id="w"))

    @pytest.mark.asyncio
    async def test_an_agent_with_no_customization(self):
        agent = SimpleNamespace(customization=None)
        defaults = launcher.uncustomized_defaults()
        # Plus the design every visitor gets (services/widget_ui.py)
        defaults['customization_metadata'] = {**defaults['customization_metadata'], 'widget_ui': {'version': 2}}
        assert await widget_bootstrap._customization(MagicMock(), agent) == defaults
        assert _visitor_customization(MagicMock(), agent) is None


class TestLogoRoute:
    """The embed loader's image loads this route, never an address sent to the page,
    and gets the bytes from our host rather than a redirect to storage."""

    WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 8

    def _serve(self, agent, allowed=True, widget=True, if_none_match=None, content=WEBP):
        repo = MagicMock()
        repo.get_widget.return_value = SimpleNamespace(id="w") if widget else None
        repo.get_widget_agent.return_value = agent
        with patch("app.api.widget_frame.WidgetRepository", return_value=repo), \
                patch("app.services.launcher.plan_feature_on", return_value=allowed), \
                patch("app.services.launcher_logo_file.read_upload_capped", return_value=content) as read:
            response = launcher_logo("w", MagicMock(), if_none_match=if_none_match)
        return response, read

    def test_serves_the_logo_bytes_with_a_cacheable_type(self):
        response, read = self._serve(TestBothVisitorRoutesAreGated()._agent())
        assert response.status_code == 200
        assert response.body == self.WEBP
        assert response.media_type == "image/webp"
        assert response.headers["cache-control"] == f"public, max-age={launcher_logo_file.LOGO_MAX_AGE}"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["etag"]
        assert "location" not in response.headers
        read.assert_called_once_with("/api/v1/uploads/agents/x/a.webp", MAX_LOGO_BYTES)

    def test_a_matching_etag_is_a_304(self):
        first, _ = self._serve(TestBothVisitorRoutesAreGated()._agent())
        again, _ = self._serve(TestBothVisitorRoutesAreGated()._agent(),
                               if_none_match=f'W/"other", {first.headers["etag"]}')
        assert again.status_code == 304
        assert again.body == b""
        assert again.headers["etag"] == first.headers["etag"]

    def test_any_etag_matches_a_star(self):
        response, _ = self._serve(TestBothVisitorRoutesAreGated()._agent(), if_none_match="*")
        assert response.status_code == 304

    def test_a_different_etag_gets_the_bytes(self):
        response, _ = self._serve(TestBothVisitorRoutesAreGated()._agent(), if_none_match='"stale"')
        assert response.status_code == 200 and response.body == self.WEBP

    def test_a_weakened_etag_still_matches(self):
        first, _ = self._serve(TestBothVisitorRoutesAreGated()._agent())
        again, _ = self._serve(TestBothVisitorRoutesAreGated()._agent(), if_none_match=f'W/{first.headers["etag"]}')
        assert again.status_code == 304

    def test_the_bytes_are_cached_by_stored_address(self):
        self._serve(TestBothVisitorRoutesAreGated()._agent())
        _, read = self._serve(TestBothVisitorRoutesAreGated()._agent())
        read.assert_not_called()

    @pytest.mark.parametrize("case", ["no plan", "no widget", "no agent", "no customization"])
    def test_nothing_to_serve_is_a_404(self, case):
        agent = TestBothVisitorRoutesAreGated()._agent()
        kwargs = {
            "no plan": dict(agent=agent, allowed=False),
            "no widget": dict(agent=agent, widget=False),
            "no agent": dict(agent=None),
            "no customization": dict(agent=SimpleNamespace(customization=None)),
        }[case]
        with pytest.raises(HTTPException) as refused:
            self._serve(**kwargs)
        assert refused.value.status_code == 404

    def test_a_lapsed_plan_is_refused_even_with_the_bytes_cached(self):
        self._serve(TestBothVisitorRoutesAreGated()._agent())
        with pytest.raises(HTTPException) as refused:
            self._serve(TestBothVisitorRoutesAreGated()._agent(), allowed=False)
        assert refused.value.status_code == 404

    def test_a_file_that_is_not_an_image_is_a_404(self):
        with pytest.raises(HTTPException) as refused:
            self._serve(TestBothVisitorRoutesAreGated()._agent(), content=b"<svg onload=alert(1)>")
        assert refused.value.status_code == 404

    def test_an_unreadable_file_is_a_404(self):
        repo = MagicMock()
        repo.get_widget.return_value = SimpleNamespace(id="w")
        repo.get_widget_agent.return_value = TestBothVisitorRoutesAreGated()._agent()
        with patch("app.api.widget_frame.WidgetRepository", return_value=repo), \
                patch("app.services.launcher.plan_feature_on", return_value=True), \
                patch("app.services.launcher_logo_file.read_upload_capped", side_effect=UploadTooLarge("big")), \
                pytest.raises(HTTPException) as refused:
            launcher_logo("w", MagicMock(), if_none_match=None)
        assert refused.value.status_code == 404


class TestDefaultLauncherColour:
    def test_new_customizations_take_the_logo_ink(self):
        assert CustomizationCreate().chat_bubble_color == BRAND_COLORS["ink"]
        assert AgentCustomization.__table__.c.chat_bubble_color.default.arg == BRAND_COLORS["ink"]
