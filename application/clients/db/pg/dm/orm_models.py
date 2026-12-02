from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship

metadata = MetaData()
Base = declarative_base(metadata=metadata)


class Fora(Base):
    __tablename__ = "Fora"

    ForumId = Column(UUID, primary_key=True)
    Title = Column(Text)
    Description = Column(Text)
    Order = Column(Integer, nullable=False)
    ViewPolicy = Column(Integer, nullable=False)
    CreateTopicPolicy = Column(Integer, nullable=False)


class User(Base):
    __tablename__ = "Users"

    UserId = Column(UUID, primary_key=True)
    Login = Column(String(100))
    Email = Column(String(100))
    RegistrationDate = Column(DateTime(True), nullable=False)
    LastVisitDate = Column(DateTime(True))
    TimezoneId = Column(Text)
    Role = Column(Integer, nullable=False)
    AccessPolicy = Column(Integer, nullable=False)
    Salt = Column(String(120))
    PasswordHash = Column(String(300))
    RatingDisabled = Column(Boolean, nullable=False)
    QualityRating = Column(Integer, nullable=False)
    QuantityRating = Column(Integer, nullable=False)
    Activated = Column(Boolean, nullable=False)
    CanMerge = Column(Boolean, nullable=False)
    MergeRequested = Column(UUID)
    IsRemoved = Column(Boolean, nullable=False)
    Status = Column(String(200))
    Name = Column(String(100))
    Location = Column(String(100))
    Icq = Column(String(20))
    Skype = Column(String(50))
    Info = Column(Text)
    ProfilePictureUrl = Column(String(200))
    MediumProfilePictureUrl = Column(String(200))
    SmallProfilePictureUrl = Column(String(200))


class Comment(Base):
    __tablename__ = "Comments"

    CommentId = Column(UUID, primary_key=True)
    EntityId = Column(UUID, nullable=False, index=True)
    UserId = Column(
        ForeignKey("Users.UserId", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    CreateDate = Column(DateTime(True), nullable=False)
    LastUpdateDate = Column(DateTime(True))
    Text = Column(Text)
    IsRemoved = Column(Boolean, nullable=False)

    User = relationship("User")


class ForumModerator(Base):
    __tablename__ = "ForumModerators"

    ForumModeratorId = Column(UUID, primary_key=True)
    ForumId = Column(
        ForeignKey("Fora.ForumId", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    UserId = Column(
        ForeignKey("Users.UserId", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    Fora = relationship("Fora")
    User = relationship("User")


class Like(Base):
    __tablename__ = "Likes"

    LikeId = Column(UUID, primary_key=True)
    EntityId = Column(UUID, nullable=False, index=True)
    UserId = Column(
        ForeignKey("Users.UserId", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    User = relationship("User")


class Token(Base):
    __tablename__ = "Tokens"

    TokenId = Column(UUID, primary_key=True)
    UserId = Column(
        ForeignKey("Users.UserId", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    EntityId = Column(UUID, index=True)
    CreateDate = Column(DateTime(True), nullable=False)
    Type = Column(Integer, nullable=False)
    IsRemoved = Column(Boolean, nullable=False)

    User = relationship("User")


class ForumTopic(Base):
    __tablename__ = "ForumTopics"

    ForumTopicId = Column(UUID, primary_key=True)
    ForumId = Column(
        ForeignKey("Fora.ForumId", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    UserId = Column(
        ForeignKey("Users.UserId", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    CreateDate = Column(DateTime(True), nullable=False)
    Title = Column(Text)
    Text = Column(Text)
    Attached = Column(Boolean, nullable=False)
    Closed = Column(Boolean, nullable=False)
    LastCommentId = Column(
        ForeignKey("Comments.CommentId", ondelete="RESTRICT"),
        index=True,
    )
    IsRemoved = Column(Boolean, nullable=False)

    Fora = relationship("Fora")
    Comment = relationship("Comment")
    User = relationship("User")
