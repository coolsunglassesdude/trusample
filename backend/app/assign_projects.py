"""Give the projects of a development user to an account, for example after switching from
``dev_header`` to ``accounts``.

Usage: python -m app.assign_projects alice name@example.org
"""

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.service import lock_account
from app.config import Settings
from app.database.connection import create_db_engine
from app.database.models import Account, ProjectMember


def assign_projects(session: Session, user_id: str, email: str) -> int:
    """Without committing. Return the number of projects."""
    account = session.scalar(select(Account).where(Account.email == email.lower()))
    if account is None:
        raise SystemExit("No confirmed account has this address.")
    if not lock_account(session, account.id):  # deleted just now
        raise SystemExit("No confirmed account has this address.")
    new_id = str(account.id)
    if user_id == new_id:
        raise SystemExit("These are the account's own projects.")
    members = session.scalars(
        select(ProjectMember).where(ProjectMember.user_id == user_id)
    ).all()
    for member in members:
        if session.get(ProjectMember, (member.project_id, new_id)) is None:
            session.add(ProjectMember(project_id=member.project_id, user_id=new_id))
        session.delete(member)
    return len(members)


def main() -> None:
    parser = argparse.ArgumentParser(description="Give projects to an account")
    parser.add_argument("user_id")
    parser.add_argument("email")
    args = parser.parse_args()

    with Session(create_db_engine(Settings().database_url)) as session:
        count = assign_projects(session, args.user_id, args.email)
        session.commit()
        print(f"Projects assigned: {count}")


if __name__ == "__main__":
    main()
