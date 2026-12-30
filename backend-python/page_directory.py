"""Parameterized directory queries, shared by the authenticated Pages route."""

PAGE_GROUPS = {
    "Company": ["Company", "Startup"],
    "Clinic": ["Clinic", "Hospital", "Doctor / Professional Practice", "Wellness Centre"],
    "Institute": ["Institute", "School", "College", "University", "Training Centre"],
    "Studio": ["Studio / Creator"],
    "Gym": ["Gym / Fitness Centre", "Yoga Studio", "Pilates Studio", "Martial Arts Academy", "Boxing / MMA Gym", "Sports Centre / Club", "Swimming Centre", "Meditation Centre", "Senior Fitness Centre"]
}


def directory_query(viewer_id, mine=False, page_type=None, q="", limit=300, offset=0, page_group=None, managed=False):
    if not 1 <= limit <= 300 or not 0 <= offset <= 100000:
        raise ValueError("Invalid directory pagination")
    sql = "SELECT * FROM organization_pages WHERE 1=1"
    args = []
    if mine:
        sql += " AND owner_user_id=%s"
        args.append(viewer_id)
    if managed:
        sql += " AND (owner_user_id=%s OR EXISTS (SELECT 1 FROM organization_page_members m WHERE m.page_id=organization_pages.id AND m.user_id=%s AND m.role IN ('Admin','Editor')))"
        args.extend([viewer_id, viewer_id])
    if page_type and page_type != "All":
        sql += " AND page_type=%s"
        args.append(page_type)
    if page_group and page_group != "All":
        if page_group == "Other":
            types = [item for values in PAGE_GROUPS.values() for item in values]
            sql += " AND page_type NOT IN (" + ",".join(["%s"] * len(types)) + ")"
        else:
            if page_group not in PAGE_GROUPS:
                raise ValueError("Unknown page group")
            types = PAGE_GROUPS[page_group]
            sql += " AND page_type IN (" + ",".join(["%s"] * len(types)) + ")"
        args.extend(types)
    if q.strip():
        sql += " AND (name ILIKE %s OR category ILIKE %s OR about ILIKE %s OR location ILIKE %s)"
        # Treat user input as a literal substring, including SQL LIKE wildcards.
        term = "%" + q.strip()[:200].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        args.extend([term] * 4)
    sql += " ORDER BY id DESC LIMIT %s OFFSET %s"
    args.extend([limit + 1, offset])
    return sql, args
