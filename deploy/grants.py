"""Run as provisioning role after migrations. Application role cannot own tables."""
import os,psycopg
from psycopg import sql
with psycopg.connect('') as db:
    if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='fin_app'").fetchone():
        db.execute(sql.SQL("CREATE ROLE fin_app LOGIN PASSWORD {}").format(sql.Literal(os.environ['APP_PASSWORD'])))
    db.execute('REVOKE CREATE ON SCHEMA public FROM PUBLIC')
    db.execute('GRANT USAGE ON SCHEMA public TO fin_app')
    db.execute('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO fin_app')
    db.execute('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO fin_app')
    db.execute('REVOKE DELETE, UPDATE ON control_event,control_audit,control_appeal,control_receipt FROM fin_app')
    db.execute('REVOKE ALL ON django_migrations, auth_permission, auth_group, auth_group_permissions,auth_user_groups,auth_user_user_permissions FROM fin_app')
