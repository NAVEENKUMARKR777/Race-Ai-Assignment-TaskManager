#!/bin/bash
# Grants the app user privileges on any database (including the
# test_<name> database Django creates for `manage.py test`).
# Local/dev convenience only — do not reuse this grant in production.
set -e

mysql -uroot -p"${MYSQL_ROOT_PASSWORD}" -e \
  "GRANT ALL PRIVILEGES ON *.* TO '${MYSQL_USER}'@'%'; FLUSH PRIVILEGES;"
