from sqlalchemy import text
from sqlalchemy.orm import Session

from .schemas import FacilityDirectoryEntry, LibraryArticle


def list_facilities(db: Session, district: str | None) -> list[FacilityDirectoryEntry]:
    db.execute(text("SET LOCAL ROLE aurore_directory"))
    query = text("""
        SELECT facility_id, name, facility_type, division, district, area_name,
               address, phone, email, website, operational_status, status_note,
               status_updated_at, is_demo, confirm_before_travel,
               coalesce(services, ARRAY[]::text[]) AS services,
               coalesce(services_bn, ARRAY[]::text[]) AS services_bn
          FROM aurore.facility_directory
         WHERE CAST(:district AS text) IS NULL OR district = :district
         ORDER BY name, facility_id
    """)
    return [FacilityDirectoryEntry.model_validate(row) for row in db.execute(query, {"district": district}).mappings()]


def list_articles(db: Session, language: str, search: str | None) -> list[LibraryArticle]:
    db.execute(text("SET LOCAL ROLE aurore_directory"))
    query = text("""
        SELECT slug, article_version_id, published_at, language, title, body, sources
          FROM aurore.published_library
         WHERE language = CAST(:language AS aurore.language_code)
           AND (CAST(:search AS text) IS NULL OR search_vector @@ plainto_tsquery('simple', :search))
         ORDER BY published_at DESC, slug
         LIMIT 50
    """)
    parameters = {"language": language, "search": (search or "").strip() or None}
    return [LibraryArticle.model_validate(row) for row in db.execute(query, parameters).mappings()]
