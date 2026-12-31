-- Teacher-created custom questions bank (teacher-only RLS; never readable directly by students).
-- Also includes results_release_mode in student_assessment_list() so submitted tests report release status.

CREATE TABLE IF NOT EXISTS public.custom_questions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    teacher_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    title text NOT NULL,
    category text NOT NULL DEFAULT 'Teacher Created',
    question_type text NOT NULL CHECK (question_type IN ('numeric', 'multiple_choice', 'multi_step', 'free_response')),
    definition jsonb NOT NULL DEFAULT '{}'::jsonb,
    is_archived boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_custom_questions_teacher_active
    ON public.custom_questions (teacher_id, is_archived, updated_at DESC);

REVOKE ALL ON public.custom_questions FROM PUBLIC, anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.custom_questions TO authenticated;

ALTER TABLE public.custom_questions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS custom_questions_teacher_select ON public.custom_questions;
CREATE POLICY custom_questions_teacher_select ON public.custom_questions
FOR SELECT TO authenticated
USING (teacher_id = auth.uid());

DROP POLICY IF EXISTS custom_questions_teacher_insert ON public.custom_questions;
CREATE POLICY custom_questions_teacher_insert ON public.custom_questions
FOR INSERT TO authenticated
WITH CHECK (
    teacher_id = auth.uid()
    AND EXISTS (
        SELECT 1
        FROM public.profiles p
        WHERE p.id = auth.uid()
          AND p.role = 'teacher'
    )
);

DROP POLICY IF EXISTS custom_questions_teacher_update ON public.custom_questions;
CREATE POLICY custom_questions_teacher_update ON public.custom_questions
FOR UPDATE TO authenticated
USING (teacher_id = auth.uid())
WITH CHECK (teacher_id = auth.uid());

DROP POLICY IF EXISTS custom_questions_teacher_delete ON public.custom_questions;
CREATE POLICY custom_questions_teacher_delete ON public.custom_questions
FOR DELETE TO authenticated
USING (teacher_id = auth.uid());

CREATE OR REPLACE FUNCTION public.student_assessment_list()
RETURNS SETOF jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    uid uuid := auth.uid();
BEGIN
    IF uid IS NULL THEN
        RAISE EXCEPTION 'Authentication required' USING ERRCODE = '42501';
    END IF;
    RETURN QUERY
    SELECT (to_jsonb(a) - 'config') || jsonb_build_object(
        'already_submitted', EXISTS (
            SELECT 1 FROM public.assessment_submissions s
            WHERE s.assessment_id = a.id
              AND s.student_id = uid
              AND s.status IN ('submitted', 'completed')
        ),
        'results_release_mode', COALESCE(a.config->>'results_release_mode', 'hidden'),
        'requires_access_code', a.type = 'test'
            AND NULLIF(btrim(a.config->>'access_code'), '') IS NOT NULL,
        'access_unlocked', a.type = 'test'
            AND NULLIF(btrim(a.config->>'access_code'), '') IS NOT NULL
            AND public.test_access_granted(a.id, a.class_id),
        'config', CASE
            WHEN a.type = 'test'
              AND EXISTS (
                  SELECT 1 FROM public.assessment_submissions s
                  WHERE s.assessment_id = a.id
                    AND s.student_id = uid
                    AND s.status IN ('submitted', 'completed')
              )
            THEN '{}'::jsonb
            WHEN a.type = 'test'
              AND NULLIF(btrim(a.config->>'access_code'), '') IS NOT NULL
              AND NOT public.test_access_granted(a.id, a.class_id)
            THEN '{}'::jsonb
            ELSE COALESCE(a.config, '{}'::jsonb) - 'access_code'
        END
    )
    FROM public.assessments a
    WHERE a.is_active IS TRUE
      AND EXISTS (
          SELECT 1 FROM public.enrollments e
          WHERE e.class_id = a.class_id AND e.student_id = uid
      )
    ORDER BY a.created_at DESC;
END;
$$;

REVOKE ALL ON FUNCTION public.student_assessment_list() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.student_assessment_list() TO authenticated;
