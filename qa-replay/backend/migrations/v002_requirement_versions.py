"""002: additive version/link/impact/plan tables; never infer old run/plan versions.

The caller creates the registered ORM tables in the migration transaction first.
"""
def upgrade(connection):
    from ..versioning import migrate_versions
    migrate_versions(connection)
