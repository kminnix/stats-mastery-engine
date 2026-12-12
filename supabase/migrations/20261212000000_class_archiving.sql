-- Add non-destructive course archiving support to classes so teachers can archive
-- finished sections out of their working list and unarchive or review them later.

ALTER TABLE public.classes
    ADD COLUMN IF NOT EXISTS is_archived BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE public.classes
    ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ NULL;

CREATE INDEX IF NOT EXISTS idx_classes_teacher_archived
    ON public.classes (teacher_id, is_archived);
