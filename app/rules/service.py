from sqlalchemy import select
from sqlalchemy.orm import Session

from app.matching.types import RuleSettings
from app.rules.models import Ruleset


def active_rules(session: Session) -> tuple[int, RuleSettings]:
    ruleset = session.scalars(select(Ruleset).where(Ruleset.status == "ACTIVE")).one()
    return ruleset.id, RuleSettings.from_dict(ruleset.settings)
