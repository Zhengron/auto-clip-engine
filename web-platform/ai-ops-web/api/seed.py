"""Seed the database with a default admin user for testing."""
import os
import sys
sys.path.insert(0, '.')

from app.database import engine, SessionLocal, Base
from app.models.user import User
from app.utils.security import hash_password

# 确保数据库目录存在（SQLite 不会自动创建父目录）
db_path = "app/data/db/douyin.db"
os.makedirs(os.path.dirname(db_path), exist_ok=True)

Base.metadata.create_all(bind=engine)

db = SessionLocal()

# Check if admin already exists
existing = db.query(User).filter(User.username == "admin").first()
if existing:
    print("Admin user already exists. Skipping seed.")
else:
    admin = User(
        username="admin",
        password_hash=hash_password("admin123"),
        role="admin",
        is_active=True,
    )
    db.add(admin)

    editor = User(
        username="editor",
        password_hash=hash_password("editor123"),
        role="editor",
        is_active=True,
    )
    db.add(editor)

    db.commit()
    print("Seed complete. Test accounts created:")
    print("  admin  / admin123  (admin role)")
    print("  editor / editor123 (editor role)")

db.close()
