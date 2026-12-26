import json
from fastapi import APIRouter, Depends, UploadFile, File, Form
from sqlalchemy.orm import Session
from typing import Optional
from app.database import get_db
from app.models.sop import SOPRule, SOPTemplate
from app.models.user import User
from app.schemas.sop import SOPRuleItem, SOPUpdateRequest
from app.api.deps import get_current_user, get_admin_user
from app.services.sop_service import extract_sop_from_document, extract_sop_from_video
from app.gateway.router import AIGateway

router = APIRouter()


# ═══ Active Rules (current project config) ═══

@router.get("/")
async def get_sop_rules(db: Session = Depends(get_db)):
    rules = db.query(SOPRule).all()
    return [
        SOPRuleItem(id=r.id, category=r.category, rule_key=r.rule_key,
                    rule_value=r.rule_value, enforcement=r.enforcement, description=r.description)
        for r in rules
    ]


@router.put("/")
async def update_sop_rules(req: SOPUpdateRequest, db: Session = Depends(get_db)):
    db.query(SOPRule).delete()
    for item in req.rules:
        rule = SOPRule(category=item.category, rule_key=item.rule_key,
                       rule_value=item.rule_value, enforcement=item.enforcement,
                       description=item.description)
        db.add(rule)
    db.commit()
    return {"message": "updated", "count": len(req.rules)}


# ═══ SOP Extraction + Template Creation ═══

@router.post("/extract")
async def extract_sop_from_upload(
    template_name: Optional[str] = Form(None),
    file: UploadFile = File(None),
    text: Optional[str] = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload SOP document → AI extracts rules → saves as reusable template."""
    if file:
        content = await file.read()
        try:
            document_text = content.decode("utf-8")
        except UnicodeDecodeError:
            document_text = content.decode("gbk", errors="replace")
        doc_name = template_name or file.filename or "未命名SOP"
    elif text:
        document_text = text
        doc_name = template_name or "手动粘贴SOP"
    else:
        return {"error": "请上传文件或粘贴文本"}

    if len(document_text) < 20:
        return {"error": "文档太短，请提供更多内容"}

    gateway = AIGateway()
    try:
        result = await extract_sop_from_document(document_text, gateway)
    except Exception:
        result = {
            "summary": "AI提取失败，使用默认规则",
            "rules": {
                "clip": [{"rule_key": "max_scene_duration", "rule_value": "5"}],
                "subtitle": [{"rule_key": "font", "rule_value": "PingFang SC Bold"}],
                "audio": [{"rule_key": "bgm_style", "rule_value": "upbeat"}],
                "output": [{"rule_key": "resolution", "rule_value": "1080x1920"}],
            },
        }

    # Save as reusable template in knowledge base
    detected_category = _detect_category(result.get("summary", ""))
    template = SOPTemplate(
        name=doc_name,
        category=detected_category,
        summary=result.get("summary", ""),
        rules_json=json.dumps(result.get("rules", {}), ensure_ascii=False),
        source_document_name=file.filename if file else "pasted",
    )
    db.add(template)
    db.commit()
    db.refresh(template)

    # Also set as currently active rules
    db.query(SOPRule).delete()
    for category, rule_list in result.get("rules", {}).items():
        for r in rule_list:
            rule = SOPRule(
                category=category, rule_key=r.get("rule_key", ""),
                rule_value=str(r.get("rule_value", "")),
                enforcement="flexible", description=r.get("description", ""),
            )
            db.add(rule)
    db.commit()

    return {
        "template_id": template.id,
        "name": template.name,
        "category": template.category,
        "summary": result.get("summary", ""),
        "rules": result.get("rules", {}),
        "raw_text_length": len(document_text),
    }


def _detect_category(summary: str) -> str:
    s = summary.lower()
    if any(w in s for w in ["food", "美食", "餐饮"]): return "美食"
    if any(w in s for w in ["fashion", "clothing", "服装", "服饰"]): return "服饰"
    if any(w in s for w in ["tech", "3c", "数码", "电子"]): return "3C数码"
    if any(w in s for w in ["education", "教育", "课程"]): return "教育"
    if any(w in s for w in ["beauty", "美妆", "护肤"]): return "美妆"
    if any(w in s for w in ["promo", "宣传", "品牌", "公司", "企业"]): return "公司宣传"
    return "通用"


# ═══ Video Reference Extraction ═══

@router.post("/extract-from-video")
async def extract_sop_from_video_upload(
    template_name: str = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload a finished reference video → AI analyzes → saves as reusable production recipe template.

    Extracts: shot structure, editing rhythm, subtitle style (OCR), audio profile, output format.
    All analysis runs locally; only the final synthesis uses the cloud LLM.
    """
    import os as _os
    import uuid

    # Validate input
    if not file.filename:
        return {"error": "请上传参考视频文件"}

    allowed = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
    ext = _os.path.splitext(file.filename)[1].lower()
    if ext not in allowed:
        return {"error": f"不支持的视频格式: {ext}，支持: {', '.join(allowed)}"}

    # Save uploaded reference video (same base as material uploads)
    upload_dir = _os.environ.get("UPLOAD_DIR", "data/uploads")
    ref_dir = _os.path.join(upload_dir, "reference_videos")
    _os.makedirs(ref_dir, exist_ok=True)
    video_id = uuid.uuid4().hex[:12]
    save_name = f"{video_id}{ext}"
    save_path = _os.path.abspath(_os.path.join(ref_dir, save_name))

    content = await file.read()
    with open(save_path, "wb") as f:
        f.write(content)

    try:
        gateway = AIGateway()
        result = await extract_sop_from_video(save_path, gateway)
    except Exception as e:
        return {"error": f"视频分析失败: {str(e)}", "video_path": save_path}

    # Save as reusable template
    category = result.get("category") or _detect_category(result.get("summary", ""))
    template = SOPTemplate(
        name=template_name,
        category=category,
        summary=result.get("summary", ""),
        rules_json=json.dumps(result.get("rules", {}), ensure_ascii=False),
        source_type="reference_video",
        source_document_name=file.filename,
        reference_video_path=save_path,
    )
    db.add(template)
    db.commit()
    db.refresh(template)

    # Also set as currently active rules (like document SOP extraction does)
    db.query(SOPRule).delete()
    for category_key, rule_list in result.get("rules", {}).items():
        for r in rule_list:
            rule = SOPRule(
                category=category_key, rule_key=r.get("rule_key", ""),
                rule_value=str(r.get("rule_value", "")),
                enforcement="flexible", description=r.get("description", ""),
            )
            db.add(rule)
    db.commit()

    raw = result.get("_raw_analysis", {})

    return {
        "template_id": template.id,
        "name": template.name,
        "category": template.category,
        "source_type": "reference_video",
        "summary": result.get("summary", ""),
        "rules": result.get("rules", {}),
        "analysis_details": {
            "technical": raw.get("technical", {}),
            "editing": raw.get("editing", {}),
            "subtitle": {
                "detected": raw.get("subtitle_analysis", {}).get("detected", False),
                "method": raw.get("subtitle_analysis", {}).get("method", "unknown"),
                "confidence": raw.get("subtitle_analysis", {}).get("confidence", 0),
                "position": raw.get("subtitle_analysis", {}).get("position", "unknown"),
                "estimated_font_size": raw.get("subtitle_analysis", {}).get("font_size_estimate", 0),
                "primary_color": raw.get("subtitle_analysis", {}).get("primary_color", "#FFFFFF"),
            },
        },
    }


# ═══ SOP Template Library (knowledge base) ═══

@router.get("/templates")
async def list_templates(db: Session = Depends(get_db)):
    templates = db.query(SOPTemplate).order_by(SOPTemplate.created_at.desc()).all()
    return [{
        "id": t.id, "name": t.name, "category": t.category,
        "summary": t.summary, "source": t.source_document_name,
        "source_type": t.source_type or "document",
        "usage_count": t.usage_count, "created_at": t.created_at.isoformat() if t.created_at else None,
    } for t in templates]


@router.get("/templates/{template_id}")
async def get_template(template_id: int, db: Session = Depends(get_db)):
    t = db.query(SOPTemplate).filter(SOPTemplate.id == template_id).first()
    if not t:
        return {"error": "Template not found"}
    return {
        "id": t.id, "name": t.name, "category": t.category,
        "summary": t.summary, "source": t.source_document_name,
        "source_type": t.source_type or "document",
        "reference_video_path": t.reference_video_path,
        "rules": json.loads(t.rules_json), "usage_count": t.usage_count,
    }


@router.post("/templates/{template_id}/apply")
async def apply_template(template_id: int, db: Session = Depends(get_db)):
    """Apply a saved SOP template as the currently active rules."""
    t = db.query(SOPTemplate).filter(SOPTemplate.id == template_id).first()
    if not t:
        return {"error": "Template not found"}

    rules = json.loads(t.rules_json)
    db.query(SOPRule).delete()
    for category, rule_list in rules.items():
        for r in rule_list:
            rule = SOPRule(
                category=category, rule_key=r.get("rule_key", ""),
                rule_value=str(r.get("rule_value", "")),
                enforcement="flexible", description=r.get("description", ""),
            )
            db.add(rule)

    t.usage_count = (t.usage_count or 0) + 1
    db.commit()
    return {"message": "Template applied", "name": t.name, "rules": len(rules)}


@router.delete("/templates/{template_id}")
async def delete_template(template_id: int, current_user: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    t = db.query(SOPTemplate).filter(SOPTemplate.id == template_id).first()
    if t:
        db.delete(t)
        db.commit()
    return {"message": "deleted"}


# ═══ Summary ═══

@router.get("/summary")
async def get_sop_summary(db: Session = Depends(get_db)):
    rules = db.query(SOPRule).all()
    templates = db.query(SOPTemplate).count()
    categories = {}
    for r in rules:
        if r.category not in categories:
            categories[r.category] = []
        categories[r.category].append({"key": r.rule_key, "value": r.rule_value, "desc": r.description})
    return {"categories": categories, "total_rules": len(rules), "saved_templates": templates}
