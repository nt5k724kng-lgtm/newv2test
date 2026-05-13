"""
pricing.py — Price calculation engine
Supports custom rules (first match wins) + automatic division-based fallback.
"""

import logging
from typing import Optional

logger = logging.getLogger("rlbot.pricing")

# Ordered list of all RL ranks (index = number of divisions from Bronze 1)
ALL_RANKS = [
    "Bronze 1", "Bronze 2", "Bronze 3",
    "Silver 1", "Silver 2", "Silver 3",
    "Gold 1",   "Gold 2",   "Gold 3",
    "Platinum 1", "Platinum 2", "Platinum 3",
    "Diamond 1",  "Diamond 2",  "Diamond 3",
    "Champion 1", "Champion 2", "Champion 3",
    "Grand Champion 1", "Grand Champion 2", "Grand Champion 3",
    "Supersonic Legend",
]

RANK_INDEX = {r: i for i, r in enumerate(ALL_RANKS)}


def divisions_between(rank_from: str, rank_to: str) -> int:
    """Number of rank divisions between two ranks (always positive)."""
    idx_from = RANK_INDEX.get(rank_from, -1)
    idx_to   = RANK_INDEX.get(rank_to,   -1)
    if idx_from < 0 or idx_to < 0:
        return 0
    return abs(idx_to - idx_from)


def _matches_filter(value: str, pattern: str) -> bool:
    """
    Loose match: empty pattern matches anything,
    otherwise check if pattern is a substring of value (case-insensitive).
    """
    if not pattern:
        return True
    return pattern.lower() in value.lower()


class PriceEngine:
    def __init__(self, config: dict):
        self.config = config

    def calculate(
        self,
        rank_from: str,
        rank_to:   str,
        queue:     str,
        platform:  str,
    ) -> Optional[float]:
        """
        Return the offer price in USD, or None if we cannot/should not price it.
        Custom rules are evaluated first (first match wins).
        Falls back to division-based pricing.
        """
        # 1. Try custom rules
        for rule in self.config.get("custom_rules", []):
            if not rule.get("enabled", True):
                continue
            if (
                _matches_filter(rank_from, rule.get("rank_from", "")) and
                _matches_filter(rank_to,   rule.get("rank_to",   "")) and
                _matches_filter(queue,     rule.get("queue",     "")) and
                _matches_filter(platform,  rule.get("platform",  ""))
            ):
                price = float(rule.get("price", 0))
                logger.debug(
                    f"Custom rule '{rule.get('name')}' matched: ${price:.2f}"
                )
                return price

        # 2. Division-based fallback
        divs = divisions_between(rank_from, rank_to)
        if divs <= 0:
            return None

        base   = float(self.config.get("base_price_per_division", 2.50))
        q_mult = self.config.get("queue_multipliers",   {}).get(queue,    1.0)
        p_mult = self.config.get("platform_multipliers",{}).get(platform, 1.0)

        price = round(base * divs * q_mult * p_mult, 2)
        logger.debug(
            f"Auto-price: {divs} divs × ${base} × {q_mult} × {p_mult} = ${price}"
        )
        return price

    def live_calculate(
        self,
        rank_from: str,
        rank_to:   str,
        queue:     str,
        platform:  str,
    ) -> dict:
        """
        Same as calculate() but returns a detailed breakdown dict
        for the dashboard Live Price Calculator.
        """
        matched_rule = None
        for rule in self.config.get("custom_rules", []):
            if not rule.get("enabled", True):
                continue
            if (
                _matches_filter(rank_from, rule.get("rank_from", "")) and
                _matches_filter(rank_to,   rule.get("rank_to",   "")) and
                _matches_filter(queue,     rule.get("queue",     "")) and
                _matches_filter(platform,  rule.get("platform",  ""))
            ):
                matched_rule = rule
                break

        divs = divisions_between(rank_from, rank_to)

        if matched_rule:
            price = float(matched_rule.get("price", 0))
            return {
                "price":        price,
                "method":       "custom_rule",
                "rule_name":    matched_rule.get("name", ""),
                "divisions":    divs,
                "base_per_div": None,
                "q_multiplier": None,
                "p_multiplier": None,
            }

        if divs <= 0:
            return {"price": None, "method": "error", "reason": "Unknown ranks"}

        base   = float(self.config.get("base_price_per_division", 2.50))
        q_mult = self.config.get("queue_multipliers",   {}).get(queue,    1.0)
        p_mult = self.config.get("platform_multipliers",{}).get(platform, 1.0)
        price  = round(base * divs * q_mult * p_mult, 2)

        return {
            "price":        price,
            "method":       "auto",
            "divisions":    divs,
            "base_per_div": base,
            "q_multiplier": q_mult,
            "p_multiplier": p_mult,
            "rule_name":    None,
        }

    def reload(self, config: dict):
        self.config = config
