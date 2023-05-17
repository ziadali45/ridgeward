"""Loyalty and membership programme schema.

Migration 44 adds tiers (exact threshold points, earn
multiplier in basis points, benefit set), member accounts
optionally linked to one ticket pass code, a reward catalogue
(exact points cost and cent value, optional minimum tier with
its threshold snapshotted), bonus campaigns over exact date
windows, point earn lots snapshotting base points, tier and
campaign multipliers, final points, and expiry, redemptions
snapshotting points cost and cent value, and the FIFO
allocation of each redemption across earn lots. A member's
tier and balance are derived, never stored. Append-only like
every era: a schema change is a new entry, never an edit.
"""

from __future__ import annotations

LOYALTY_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        44,
        """
        CREATE TABLE loyalty_tiers (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        threshold_points INTEGER NOT NULL, earn_multiplier_bps INTEGER NOT NULL,
        benefits TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active',
        status_reason TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_loyalty_tiers_threshold
        ON loyalty_tiers(status, threshold_points);
        CREATE TABLE loyalty_members (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        email TEXT NOT NULL DEFAULT '', pass_code TEXT UNIQUE,
        enrolled_on TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
        status_reason TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_loyalty_members_status ON loyalty_members(status, enrolled_on);
        CREATE TABLE loyalty_rewards (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        kind TEXT NOT NULL, points_cost INTEGER NOT NULL,
        value_cents INTEGER NOT NULL,
        min_tier_id INTEGER REFERENCES loyalty_tiers(id),
        min_threshold_points INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'active',
        status_reason TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_loyalty_rewards_kind_status
        ON loyalty_rewards(kind, status, points_cost);
        CREATE TABLE loyalty_campaigns (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        source_kind TEXT, multiplier_bps INTEGER NOT NULL,
        starts_on TEXT NOT NULL, ends_on TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        status_reason TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_loyalty_campaigns_window
        ON loyalty_campaigns(status, starts_on, ends_on);
        CREATE TABLE loyalty_earns (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        member_id INTEGER NOT NULL REFERENCES loyalty_members(id),
        source_kind TEXT NOT NULL, spend_cents INTEGER NOT NULL DEFAULT 0,
        base_points_x100 INTEGER NOT NULL, tier_code TEXT,
        tier_multiplier_bps INTEGER NOT NULL,
        campaign_id INTEGER REFERENCES loyalty_campaigns(id),
        campaign_multiplier_bps INTEGER NOT NULL,
        points INTEGER NOT NULL, earned_on TEXT NOT NULL,
        expiry_months INTEGER NOT NULL, expires_on TEXT NOT NULL,
        reference TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'posted',
        status_reason TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_loyalty_earns_member_window
        ON loyalty_earns(member_id, status, earned_on);
        CREATE INDEX idx_loyalty_earns_expiry
        ON loyalty_earns(status, expires_on, member_id);
        CREATE INDEX idx_loyalty_earns_campaign ON loyalty_earns(campaign_id, status);
        CREATE TABLE loyalty_redemptions (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        member_id INTEGER NOT NULL REFERENCES loyalty_members(id),
        reward_id INTEGER NOT NULL REFERENCES loyalty_rewards(id),
        points_cost INTEGER NOT NULL, value_cents INTEGER NOT NULL,
        redeemed_on TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'completed',
        status_reason TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_loyalty_redemptions_member
        ON loyalty_redemptions(member_id, status, redeemed_on);
        CREATE INDEX idx_loyalty_redemptions_reward
        ON loyalty_redemptions(reward_id, status);
        CREATE TABLE loyalty_redemption_allocations (
        id INTEGER PRIMARY KEY,
        redemption_id INTEGER NOT NULL REFERENCES loyalty_redemptions(id),
        earn_id INTEGER NOT NULL REFERENCES loyalty_earns(id),
        points INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_loyalty_allocations_redemption
        ON loyalty_redemption_allocations(redemption_id, earn_id);
        CREATE INDEX idx_loyalty_allocations_earn
        ON loyalty_redemption_allocations(earn_id, redemption_id);
        """,
    ),
)
