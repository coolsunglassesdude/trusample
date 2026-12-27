"""Create a project for local testing, without starting the server.

Usage: python -m app.create_dev_project "Plant growth" alice
"""

import argparse

from sqlalchemy.orm import Session

from app.config import Settings
from app.database.connection import create_db_engine
from app.database.models import Project, ProjectMember


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a project for local testing")
    parser.add_argument("name")
    parser.add_argument("user_id")
    args = parser.parse_args()

    with Session(create_db_engine(Settings().database_url)) as session:
        project = Project(name=args.name)
        session.add(project)
        session.flush()
        session.add(ProjectMember(project_id=project.id, user_id=args.user_id))
        session.commit()
        print(project.id)


if __name__ == "__main__":
    main()
