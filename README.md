# Stats Mastery Engine

An algorithmic practice and step-by-step verification platform designed for collegiate-level inferential statistics (MTH 245).

## Features
- Dynamic problem generation with randomized seed parameters.
- Contextual statistical tolerance validation (accounting for table lookups vs. calculator precision).
- Dynamic step-by-step derivations rendered via KaTeX.
- Exploring Data & Probability Rules includes five-number summaries and outliers, random-variable transformations and combinations, and two-way-table probabilities.
- Mastery-based retry loops.
- Problem submissions require confirmation whether initiated by a button or Enter; Enter still evaluates expressions in the calculator.
- Unless a teacher sets a per-step limit, mixed calculation/dropdown steps allow three attempts, numeric steps two, and dropdown-only steps one (two when there are at least three dropdowns). During retries, dropdown feedback is neutral while individual numeric answers are marked.
- Class-default regression notation, with optional assignment-block overrides.
- Free practice and assessment blocks offer Standard or Advanced reading difficulty. Advanced prompts include irrelevant background figures and may report sample variances instead of standard deviations; the underlying answers do not change.
- A dockable Stats & Plots tool for one-variable summaries and plots, and two-variable regression and residual plots. Quartiles use the median of each half, excluding the overall median for odd sample sizes.
- Stats & Plots also supports editable variable labels in plot axes, summaries, and regression equations, single and split stem-and-leaf plots, and categorical mosaic plots. Blank contingency-table counts are zero; Clear removes counts while keeping category labels and dimensions. Stem-and-leaf plots preserve the entered decimal precision and use tens as the leaf unit only when all values are multiples of ten.
- The Inference tab provides proportion, mean, slope and chi-square procedures, plus normal, t, binomial and geometric distributions. Two-sample groups and chi-square table categories, rows and columns can be named. Independence uses one cross-classified sample; homogeneity compares response distributions across independent samples. Mean procedures can use summary statistics or entered data: one-sample uses the 1-variable X column, two-sample uses the 2-variable X and Y columns as independent samples, and regression uses paired 2-variable rows. Two-sample and slope tests use a null difference or slope of zero; geometric x counts trials starting at 1. Chi-square tables require all counts and positive expected counts; GOF expected counts must sum to the observed total or expected proportions to 1.
- Drag the divider above the scientific calculator input to adjust its height; large expressions scroll when the available dock space is exhausted.
- Stats & Plots can be maximized or opened at `/stats-tool`. Its data and variable names are saved in the browser's local storage; avoid entering sensitive data on shared devices.
- Calculator, reference tables, and Stats & Plots share dock space; drag a dock's inner edge to resize it. When both sides are occupied, a displaced calculator moves to the bottom and other displaced windows float.
- Teachers can set class tool defaults and override them per assessment. These controls hide tools in the practice interface; they are not a secure exam lockdown and cannot close tabs already opened independently. Independent practice allows all tools.
- Assessment progress auto-saves locally and, once [the assessment drafts migration](supabase/migrations/20261210000000_assessment_drafts.sql) is applied, syncs to the server so students can resume an incomplete Assessment on another device after signing in (and unlocking any PIN). Submitting an Assessment or resetting submissions clears saved drafts.
- Teachers can optionally protect an Assessment with an access code. Enrolled students must unlock it in their signed-in session before its configuration is available or a submission is accepted. Five incorrect attempts lock further attempts for five minutes; changing the code or archiving the Assessment revokes prior unlocks. Codes may still be shared, and practice tools and problem generators are not a secure exam lockdown.
- Teachers can set class mastery and correction defaults. Corrections import the original blocks and regenerate missed steps or full questions in mastery mode; a perfect original is automatically recorded as exempt when the student's tasks are loaded.
- Corrections can count separately, replace the original test score when higher, or recover a chosen percentage of missed points in proportion to the correction score. If several corrections apply, the highest result based on the original score is used. Recovery-only columns do not count separately in averages, and the parent test must be active for its grade to be adjusted.
- Gradebook CSV exports include effective scores. For Canvas, upload a recent Canvas gradebook CSV, confirm the student and assignment matches, and download the result; matched Canvas assignments must already exist and be worth 100 points. Configure recovery-only corrections not to count toward the Canvas final grade; CSV import cannot change that setting. Missing QeDe Ram scores and unmatched Canvas rows and columns retain their uploaded values.
- Mastery uses guided practice followed by unassisted passes, with a second-chance shield, targeted remediation, and optional practice for missed steps. Only unassisted attempts count toward the attempt cap.
- Compute and Apply select problem style independently of scaffolding. Open practice remembers the Guided Blueprints toggle on this device. Teachers can set class defaults and per-block overrides for Assessment Blueprint Guidance (Independent by default, Scaffolded Fading, or Guided Walkthrough), Assessment Check Mode (Whole Question or Step-by-Step), and whether exhausted steps stay Strict or reveal their value to prevent cascading errors. Multi-attempt Assessment steps mark each step Correct or Incorrect without disclosing which sub-entries inside a step are right or wrong, awarding full step credit when solved within the allowed attempts.
- Hypothesis-test conclusion steps offer optional free-response evaluation. The deterministic E/P/I rubric checks the decision and P-value comparison, evidence wording, and context and direction; E earns full step credit, P half, and I none on the first attempt. Conclusions are graded against the student's preceding P-value when available, even if it was incorrect. FRQ checks allow two attempts. Credit badges appear immediately; explanations and exemplars appear when the practice step is resolved or the test is submitted. The keyword-based feedback is guidance, not a substitute for teacher review.
- Inference FRQ grading also uses local TF-IDF and clause checks for paraphrases, negation, and population-parameter misconceptions. The optional spaCy `en_core_web_sm` model improves sentence splitting; when it is not installed, deterministic regex splitting is used. No student response is sent to an external NLP service.
- EDA graph practice separates single and paired boxplots, histograms, dotplots, and stem-and-leaf plots, with focused shape, statistics, and comparison drills. Datasets are procedurally generated per graph type with realistic unimodal mounds, clear skews, gaps, and isolated outliers; histograms use 5-unit bins with frequency axes and bin-based median/range checks. The FRQ uses a deterministic SOCS rubric for shape and unusual features, center, spread, and context; review the feedback alongside the student's paragraph.
- QeDe Ram gives guiding questions without showing answer keys. Replies matching a final numeric answer, including common rounding, are replaced with a hint unless that number was given in the prompt. This check cannot catch every representation or nonnumeric answer. QeDe Ram is unavailable during tests and hint-free or unassisted task phases; like the existing practice tool controls, this interface restriction is not a secure exam lockdown.

## Database setup
Apply [the class notation migration](supabase/migrations/20261111000000_class_default_notation.sql) to the Supabase database before deploying this version. It adds the `classes.default_notation` column used by the teacher dashboard and student assignments.
Also apply [the class tool policy migration](supabase/migrations/20261112000000_class_tool_policy.sql) before deploying the tool permission controls.
Apply [the assessment details migration](supabase/migrations/20261113000000_assessment_editing_and_details.sql) for personalized corrections and submission breakdowns.
Apply [the correction exemption migration](supabase/migrations/20261115000000_correction_auto_exempt.sql) after the earlier migrations. It records missed-step arrays and securely creates automatic exemption submissions.
Apply [the test access code migration](supabase/migrations/20261204000000_test_access_codes.sql) before deploying PIN protection. It requires Supabase Auth session IDs and row-level security; verify that no custom views or security-definer functions expose protected assessment configurations.
Apply [the assessment drafts migration](supabase/migrations/20261210000000_assessment_drafts.sql) after the test access code migration to enable server-side Assessment auto-save and cross-device resume with row-level security.

## Sign-in setup
Enable the email/password provider in Supabase Auth to use email sign-in and account creation. If email confirmation is enabled, users must follow the confirmation link before signing in. Configure the Supabase site URL and allowed redirect URLs for the login portal on each deployment origin so password-reset links return there. Configure Supabase's password policy to enforce the same eight-character and character-class requirements server-side.

## Local Setup
1. Create and activate a virtual environment:
   python -m venv venv
   .\venv\Scripts\Activate.ps1
2. Install dependencies:
   pip install -r requirements.txt
3. Run the development server:
   uvicorn main:app --reload

QeDe Ram works locally without an API key. Optionally set `GEMINI_API_KEY` or `OPENAI_API_KEY` to use that provider (Gemini takes precedence); `GEMINI_MODEL` and `OPENAI_MODEL` can override the default models. Provider use may incur charges and sends the scenario, current inputs, chat history and message to that provider, but not the problem's answer keys or solution. Avoid entering sensitive information. AI-generated hints can be imperfect and are not a substitute for teacher review.
