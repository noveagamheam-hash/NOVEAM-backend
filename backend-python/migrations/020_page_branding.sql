-- Page branding applies to every organization Page type.
ALTER TABLE organization_pages
    ADD COLUMN IF NOT EXISTS photo_file_id INTEGER REFERENCES uploaded_files(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS cover_file_id INTEGER REFERENCES uploaded_files(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_org_pages_photo ON organization_pages(photo_file_id) WHERE photo_file_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_org_pages_cover ON organization_pages(cover_file_id) WHERE cover_file_id IS NOT NULL;
