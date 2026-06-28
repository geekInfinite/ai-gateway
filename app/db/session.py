"""SQLAlchemy session management.

这个模块只处理数据库连接和 session 生命周期。
业务代码不应该直接拼接数据库 URL 或自己创建 engine，否则后续切换 PostgreSQL
时会很难统一调整。
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    """确保 SQLite 数据文件所在目录存在。

    SQLite 会自动创建数据库文件，但不会自动创建父目录。
    例如 sqlite:///./data/ai_agent.db 如果 data/ 不存在，连接时会失败。
    """

    if not database_url.startswith("sqlite:///"):
        return

    raw_path = database_url.removeprefix("sqlite:///")
    if raw_path in {":memory:", ""}:
        return

    Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


settings = get_settings()
_ensure_sqlite_parent_dir(settings.database_url)

# SQLite 在 FastAPI 同步请求中可能跨线程使用连接，因此需要关闭同线程检查。
# PostgreSQL 等服务端数据库不需要这个 connect_args。
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db() -> None:
    """创建数据库表。

    学习阶段先使用 SQLAlchemy metadata.create_all，便于快速启动。
    生产项目通常会引入 Alembic 管理数据库迁移脚本。
    """

    from app.db.models import Base

    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency：为一次请求提供一个数据库 session。"""

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """service 层使用的事务上下文。

    成功时自动 commit；出现异常时 rollback，避免半条消息或半条审计记录落库。
    """

    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
