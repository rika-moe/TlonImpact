"""Bind prototype admission to the operation vocabulary available on this host."""
from functools import partial

from tlon_members.instantiate import instantiate as instantiate_member
from tlon_prototypes import management, staging
from tlon_server.runtime.program_package import validate_program_sources

write_trusted_prototype = partial(management.write_trusted_prototype, validate=validate_program_sources)
update_prototype = partial(management.update_prototype, validate=validate_program_sources)
write_staging_prototype = partial(staging.write_staging_prototype, validate=validate_program_sources)
approve_prototype = partial(staging.approve_prototype, validate=validate_program_sources)

instantiate = partial(instantiate_member, validate=validate_program_sources)
