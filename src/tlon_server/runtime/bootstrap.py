from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_members.skills import seed_skills
from tlon_prototypes.catalog import seed_prototypes
from tlon_server.runtime.initial_society.seed import seed_initial_society

logger = get_logger(__name__)


def bootstrap_society(tlon_paths: TlonPaths) -> None:
    seeded = seed_prototypes(tlon_paths)
    seeded_skills = seed_skills(tlon_paths)
    members = seed_initial_society(tlon_paths)
    logger.info("society_bootstrapped", prototypes=seeded, skills=seeded_skills, members=members)
