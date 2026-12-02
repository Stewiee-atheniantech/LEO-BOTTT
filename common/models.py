import sqlalchemy as sa
from sqlalchemy.orm import relationship
from sqlalchemy import (
    String, DateTime, Integer, Text, Boolean,
    ForeignKey, func,
)
from .database import Base


class Campaign(Base):
    __tablename__ = "campaigns"

    id = sa.Column(Integer, primary_key=True, index=True)
    name = sa.Column(String(200), nullable=False, index=True)
    created_at = sa.Column(DateTime(timezone=True), server_default=func.now())
    status = sa.Column(String(50), default="active")

    recipients = relationship(
        "Recipient", back_populates="campaign", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Campaign(id={self.id}, name={self.name})>"


class Recipient(Base):
    __tablename__ = "recipients"

    id = sa.Column(Integer, primary_key=True, index=True)
    campaign_id = sa.Column(Integer, ForeignKey("campaigns.id"), nullable=False)
    email = sa.Column(String(300), nullable=False, index=True)
    token = sa.Column(String(100), unique=True, nullable=False, index=True)
    sent_at = sa.Column(DateTime(timezone=True), nullable=True)
    clicked_at = sa.Column(DateTime(timezone=True), nullable=True)
    click_count = sa.Column(Integer, default=0)
    status = sa.Column(String(50), default="pending")  # pending, sent, failed, clicked

    campaign = relationship("Campaign", back_populates="recipients")
    events = relationship(
        "TrackingEvent", back_populates="recipient", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Recipient(id={self.id}, email={self.email}, token={self.token})>"


class TrackingEvent(Base):
    __tablename__ = "tracking_events"

    id = sa.Column(Integer, primary_key=True, index=True)
    recipient_id = sa.Column(Integer, ForeignKey("recipients.id"), nullable=False)
    event_type = sa.Column(String(100), nullable=False)  # link_clicked, link_requested
    timestamp = sa.Column(DateTime(timezone=True), server_default=func.now())
    user_agent = sa.Column(Text, nullable=True)
    is_automated = sa.Column(Boolean, default=False)
    ip_address = sa.Column(String(100), nullable=True)
    announced = sa.Column(Boolean, default=False)  # True once Discord notified

    recipient = relationship("Recipient", back_populates="events")

    def __repr__(self):
        return f"<TrackingEvent(id={self.id}, type={self.event_type}, automated={self.is_automated})>"
