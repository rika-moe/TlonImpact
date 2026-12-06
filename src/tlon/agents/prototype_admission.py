"""Bind prototype admission to the operation vocabulary available on this host."""
from functools import partial

from tlon.agents.program_package import validate_program_sources
from tlon_prototypes import management, staging

write_trusted_prototype = partial(management.write_trusted_prototype, validate=validate_program_sources)
update_prototype = partial(management.update_prototype, validate=validate_program_sources)
write_staging_prototype = partial(staging.write_staging_prototype, validate=validate_program_sources)
approve_prototype = partial(staging.approve_prototype, validate=validate_program_sources)
