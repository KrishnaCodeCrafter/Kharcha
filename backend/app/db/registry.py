"""Imports every module's ORM models so ``Base.metadata`` is complete.

Alembic's ``env.py`` imports this module. When a module adds models, add its import
here, e.g.::

    from app.modules.accounts import models as accounts_models  # noqa: F401
"""

from app.db.base import Base
from app.modules.auth import models as auth_models  # noqa: F401

__all__ = ["Base"]
