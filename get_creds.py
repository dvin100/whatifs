"""Emit PGHOST/PGPASSWORD/PGUSER for shell eval."""
import sys
from databricks.sdk import WorkspaceClient

PROJECT = "whatif-scenarios"
ENDPOINT = f"projects/{PROJECT}/branches/production/endpoints/primary"

w = WorkspaceClient(profile="FEVM-DEMO")
ep = w.postgres.get_endpoint(name=ENDPOINT)
host = ep.status.hosts.host
user = w.current_user.me().user_name
cred = w.postgres.generate_database_credential(endpoint=ENDPOINT)

print(f"export PGHOST='{host}'")
print(f"export PGUSER='{user}'")
print(f"export PGPASSWORD='{cred.token}'")
print("export PGDATABASE=databricks_postgres")
print("export PGSSLMODE=require")
