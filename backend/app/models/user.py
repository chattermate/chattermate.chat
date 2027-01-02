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

from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, func, Table, Text, CheckConstraint, Index, text
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
import uuid
from app.database import Base
from passlib.context import CryptContext
from sqlalchemy.sql import func

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Association table for many-to-many relationship between users and groups
user_groups = Table(
    'user_groups',
    Base.metadata,
    Column('user_id', UUID(as_uuid=True), ForeignKey('users.id'), primary_key=True),
    Column('group_id', UUID(as_uuid=True), ForeignKey('groups.id'), primary_key=True)
)

class UserGroup(Base):
    __tablename__ = "groups"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    description = Column(String)
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    organization = relationship("Organization", back_populates="groups")
    users = relationship("User", secondary=user_groups, back_populates="groups")
    session_assignments = relationship("SessionToAgent", back_populates="group")

    # agents relationship will be created by backref from Agent model

    def to_dict(self):
        """Convert user group object to dictionary"""
        return {
            "id": str(self.id),
            "name": self.name,
            "description": self.description,
            "agents": [{"id": str(agent.id), "name": agent.name} for agent in self.agents]
        }

class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        # A linked member row is reached only by switching from the account it
        # links to, so it can never hold a way to sign in by itself.
        CheckConstraint(
            "linked_user_id IS NULL OR (email IS NULL AND hashed_password IS NULL)",
            name="ck_users_linked_no_sign_in",
        ),
        # One seat per live member: a member belongs to one live workspace,
        # which has at most one test workspace
        Index(
            "ix_users_linked_user_id", "linked_user_id", unique=True,
            postgresql_where=text("linked_user_id IS NOT NULL"),
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, unique=True, index=True)
    full_name = Column(String)
    hashed_password = Column(String)
    is_active = Column(Boolean, default=True)
    profile_pic = Column(String, nullable=True)
    is_online = Column(Boolean, default=False)
    # Set where presence is meant (sign-in, status, heartbeat), not on every row
    # write, or an admin edit would make a departed agent routable again
    last_seen = Column(DateTime(timezone=True), server_default=func.now())
    organization_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=True)
    role_id = Column(Integer, ForeignKey("roles.id"), nullable=True)
    # This row is a member seat in another workspace (a test workspace) for
    # the account it points at: no email, no password, signed into only by
    # that account switching over. NULL for every ordinary user.
    linked_user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Define relationships
    organization = relationship("Organization", back_populates="users")
    role = relationship("Role", back_populates="users")
    knowledge_queue_items = relationship(
        "KnowledgeQueue",
        back_populates="user",
        cascade="all, delete-orphan"
    )
    notifications = relationship(
        "Notification", back_populates="user", cascade="all, delete-orphan")
    # One row per signed-in browser; see app/models/fcm_token.py
    fcm_tokens = relationship(
        "FCMToken", back_populates="user", cascade="all, delete-orphan")
    # Single sign-on accounts linked to this user; see app/models/user_identity.py
    identities = relationship(
        "UserIdentity", back_populates="user", cascade="all, delete-orphan")
    chat_histories = relationship("ChatHistory", back_populates="user")
    
    # Add groups relationship
    groups = relationship("UserGroup", secondary=user_groups, back_populates="users")

    # Add this new relationship
    session_assignments = relationship("SessionToAgent", back_populates="user")
    ratings = relationship("Rating", back_populates="user")
    def to_dict(self):
        """Convert user object to dictionary"""
        return {
            "id": str(self.id),
            "email": self.email,
            "full_name": self.full_name,
            "is_active": self.is_active,
            "organization_id": str(self.organization_id),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "role": self.role.to_dict() if self.role else None
        }

    @property
    def is_linked_member(self) -> bool:
        """Reached only by switching from the account it links to."""
        return self.linked_user_id is not None

    def verify_password(self, password: str) -> bool:
        if not self.hashed_password:
            return False
        return pwd_context.verify(password, self.hashed_password)

    @staticmethod
    def get_password_hash(password: str) -> str:
        return pwd_context.hash(password)
