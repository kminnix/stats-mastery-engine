-- Allow teachers to inspect and manage (reset question / grant extra attempt)
-- in-progress student assessment drafts for assessments in their own classes,
-- and prevent students from deleting an active unsubmitted draft to fish for
-- new locked questions.

DROP POLICY IF EXISTS assessment_drafts_teacher_select ON public.assessment_drafts;
CREATE POLICY assessment_drafts_teacher_select ON public.assessment_drafts
FOR SELECT TO authenticated
USING (
    EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.classes c ON c.id = a.class_id
        WHERE a.id = assessment_id
          AND c.teacher_id = auth.uid()
    )
);

DROP POLICY IF EXISTS assessment_drafts_teacher_update ON public.assessment_drafts;
CREATE POLICY assessment_drafts_teacher_update ON public.assessment_drafts
FOR UPDATE TO authenticated
USING (
    EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.classes c ON c.id = a.class_id
        WHERE a.id = assessment_id
          AND c.teacher_id = auth.uid()
    )
)
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.classes c ON c.id = a.class_id
        WHERE a.id = assessment_id
          AND c.teacher_id = auth.uid()
    )
);

DROP POLICY IF EXISTS assessment_drafts_student_delete ON public.assessment_drafts;
CREATE POLICY assessment_drafts_student_delete ON public.assessment_drafts
FOR DELETE TO authenticated
USING (
    student_id = auth.uid()
    AND EXISTS (
        SELECT 1
        FROM public.assessment_submissions s
        WHERE s.assessment_id = assessment_drafts.assessment_id
          AND s.student_id = auth.uid()
    )
);
