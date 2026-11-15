"""Optional registration identity, stored independently of existing profiles."""
from pathlib import Path
from fastapi import HTTPException

FIELDS = ('professional_category_id', 'professional_subcategory_id', 'cinema_industry_id')
MIGRATION = Path(__file__).with_name('migrations') / '018_professional_identity.sql'


def initialize_professional_identity(db):
    with db() as conn:
        conn.execute(MIGRATION.read_text(encoding='utf-8'))


def validate_identity(conn, payload):
    values = {name: getattr(payload, name) for name in FIELDS}
    category_id, subcategory_id, industry_id = (values[name] for name in FIELDS)
    if (subcategory_id is not None or industry_id is not None) and category_id is None:
        raise HTTPException(422, 'Select a professional category first.')
    if category_id is None:
        return values
    category = conn.execute(
        'SELECT id,name FROM professional_categories WHERE id=%s AND is_active=TRUE FOR SHARE',
        (category_id,),
    ).fetchone()
    if not category:
        raise HTTPException(422, 'Professional category is unavailable.')
    if subcategory_id is not None and not conn.execute(
        'SELECT id FROM professional_subcategories WHERE id=%s AND category_id=%s AND is_active=TRUE FOR SHARE',
        (subcategory_id, category_id),
    ).fetchone():
        raise HTTPException(422, 'Professional subcategory does not belong to this category or is unavailable.')
    if industry_id is not None:
        if category['name'].strip().casefold() != 'cinema & television':
            raise HTTPException(422, 'Cinema industry requires the Cinema & Television category.')
        if not conn.execute(
            'SELECT id FROM cinema_industries WHERE id=%s AND is_active=TRUE FOR SHARE', (industry_id,),
        ).fetchone():
            raise HTTPException(422, 'Cinema industry is unavailable.')
    return values


def save_identity(conn, user_id, values):
    if not any(value is not None for value in values.values()):
        return
    conn.execute(
        '''INSERT INTO user_professional_identity
           (user_id,professional_category_id,professional_subcategory_id,cinema_industry_id)
           VALUES(%s,%s,%s,%s)''',
        (user_id, *(values[name] for name in FIELDS)),
    )


def read_identity(conn, user_id):
    row = conn.execute(
        '''SELECT professional_category_id,professional_subcategory_id,cinema_industry_id
           FROM user_professional_identity WHERE user_id=%s''', (user_id,),
    ).fetchone()
    return dict(row) if row else dict.fromkeys(FIELDS)
