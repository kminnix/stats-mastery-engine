CREATE TABLE IF NOT EXISTS public.assessment_drafts (
    assessment_id uuid NOT NULL REFERENCES public.assessments(id) ON DELETE CASCADE,
    student_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    reset_version text,
    state jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (assessment_id, student_id)
);

CREATE INDEX IF NOT EXISTS idx_assessment_drafts_student_updated
    ON public.assessment_drafts (student_id, updated_at DESC);

REVOKE ALL ON public.assessment_drafts FROM PUBLIC, anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.assessment_drafts TO authenticated;

ALTER TABLE public.assessment_drafts ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS assessment_drafts_student_select ON public.assessment_drafts;
CREATE POLICY assessment_drafts_student_select ON public.assessment_drafts
FOR SELECT TO authenticated
USING (
    student_id = auth.uid()
    AND EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.enrollments e ON e.class_id = a.class_id
        WHERE a.id = assessment_id
          AND a.is_active IS TRUE
          AND e.student_id = auth.uid()
    )
);

DROP POLICY IF EXISTS assessment_drafts_student_insert ON public.assessment_drafts;
CREATE POLICY assessment_drafts_student_insert ON public.assessment_drafts
FOR INSERT TO authenticated
WITH CHECK (
    student_id = auth.uid()
    AND EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.enrollments e ON e.class_id = a.class_id
        WHERE a.id = assessment_id
          AND a.is_active IS TRUE
          AND e.student_id = auth.uid()
    )
);

DROP POLICY IF EXISTS assessment_drafts_student_update ON public.assessment_drafts;
CREATE POLICY assessment_drafts_student_update ON public.assessment_drafts
FOR UPDATE TO authenticated
USING (
    student_id = auth.uid()
    AND EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.enrollments e ON e.class_id = a.class_id
        WHERE a.id = assessment_id
          AND a.is_active IS TRUE
          AND e.student_id = auth.uid()
    )
)
WITH CHECK (
    student_id = auth.uid()
    AND EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.enrollments e ON e.class_id = a.class_id
        WHERE a.id = assessment_id
          AND a.is_active IS TRUE
          AND e.student_id = auth.uid()
    )
);

DROP POLICY IF EXISTS assessment_drafts_student_delete ON public.assessment_drafts;
CREATE POLICY assessment_drafts_student_delete ON public.assessment_drafts
FOR DELETE TO authenticated
USING (
    student_id = auth.uid()
);

DROP POLICY IF EXISTS assessment_drafts_teacher_delete ON public.assessment_drafts;
CREATE POLICY assessment_drafts_teacher_delete ON public.assessment_drafts
FOR DELETE TO authenticated
USING (
    EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.classes c ON c.id = a.class_id
        WHERE a.id = assessment_id
          AND c.teacher_id = auth.uid()
    )
);
