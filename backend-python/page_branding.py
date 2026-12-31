"""Validate Page branding references before saving an organization Page."""

def page_branding_values(conn, payload, viewer_id, existing=None):
    # Import lazily so this module's reference policy can be tested in isolation.
    from fastapi import HTTPException
    previous = dict(existing or {})
    result = []
    for field, category in [("photo_file_id", "page_profile_photo"), ("cover_file_id", "page_cover_photo")]:
        old = previous.get(field)
        value = getattr(payload, field) if field in payload.model_fields_set else old
        if value is not None and value != old:
            if not conn.execute(
                "SELECT 1 FROM uploaded_files WHERE id=%s AND owner_user_id=%s AND category=%s",
                (value, viewer_id, category),
            ).fetchone():
                raise HTTPException(400, "Invalid Page image. Upload this image using your account first.")
        result.append(value)
    return tuple(result)
