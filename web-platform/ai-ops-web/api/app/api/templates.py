from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.template import Template

router = APIRouter()


@router.get("/")
async def list_templates(db: Session = Depends(get_db)):
    templates = db.query(Template).all()
    return [
        {
            "id": t.id,
            "name": t.name,
            "description": t.description,
            "category": t.category,
            "thumbnail_url": t.thumbnail_url,
            "is_custom": t.is_custom,
        }
        for t in templates
    ]
