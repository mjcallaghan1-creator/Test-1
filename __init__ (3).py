# Alembic configuration for the Exact Capital asset management tool.
# Most settings are intentionally left as defaults; the database URL is
# overridden at runtime by the DATABASE_URL environment variable (see
# alembic/env.py).

[alembic]
script_location = alembic
prepend_sys_path = .
version_path_separator = os

# Local default. Production sets DATABASE_URL to override this.
sqlalchemy.url = postgresql+psycopg://exact:exact@localhost:5432/exact_am

[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARN
handlers = console
qualname =

[logger_sqlalchemy]
level = WARN
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
datefmt = %H:%M:%S
