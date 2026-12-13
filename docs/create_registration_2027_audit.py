from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


OUT = "/run/media/vaxon/axon-data/repos/axon-nvme/repos/axon-watch/docs/registration-2027-flow-audit.docx"


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=100, start=120, bottom=100, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for m, v in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{m}"))
        if node is None:
            node = OxmlElement(f"w:{m}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(v))
        node.set(qn("w:type"), "dxa")


def set_table_borders(table, color="D9D9D9", size="6"):
    tbl = table._tbl
    tbl_pr = tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = f"w:{edge}"
        element = borders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), size)
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_cell_text(cell, text, bold=False, color="000000", size=9.5):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.08
    run = p.add_run(str(text))
    run.bold = bold
    run.font.name = "Aptos"
    run._element.rPr.rFonts.set(qn("w:ascii"), "Aptos")
    run._element.rPr.rFonts.set(qn("w:hAnsi"), "Aptos")
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    set_cell_margins(cell)


def add_table(doc, headers, rows, widths=None, font_size=9.2):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    set_table_borders(table)
    hdr = table.rows[0]
    set_repeat_table_header(hdr)
    for i, header in enumerate(headers):
        set_cell_text(hdr.cells[i], header, bold=True, color="FFFFFF", size=font_size)
        set_cell_shading(hdr.cells[i], "1F4E79")
        if widths:
            hdr.cells[i].width = Inches(widths[i])
    for row_index, row in enumerate(rows):
        cells = table.add_row().cells
        for i, value in enumerate(row):
            set_cell_text(cells[i], value, size=font_size)
            if row_index % 2 == 1:
                set_cell_shading(cells[i], "F5F8FB")
            if widths:
                cells[i].width = Inches(widths[i])
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return table


def add_bullet(doc, text, level=0):
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.12
    p.add_run(text)
    return p


def add_number(doc, text):
    p = doc.add_paragraph(style="List Number")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.12
    p.add_run(text)
    return p


def add_body(doc, text, bold_lead=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(7)
    p.paragraph_format.line_spacing = 1.14
    if bold_lead and text.startswith(bold_lead):
        r = p.add_run(bold_lead)
        r.bold = True
        p.add_run(text[len(bold_lead):])
    else:
        p.add_run(text)
    return p


def add_heading(doc, text, level=1):
    p = doc.add_heading(text, level=level)
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(14 if level == 1 else 9)
    p.paragraph_format.space_after = Pt(5)
    for run in p.runs:
        run.font.name = "Aptos Display"
        run._element.rPr.rFonts.set(qn("w:ascii"), "Aptos Display")
        run._element.rPr.rFonts.set(qn("w:hAnsi"), "Aptos Display")
        run.font.color.rgb = RGBColor(0, 0, 0)
    return p


def add_label_value(doc, label, value):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run(label + ": ")
    r.bold = True
    p.add_run(value)
    return p


def configure_document(doc):
    section = doc.sections[0]
    section.top_margin = Inches(0.7)
    section.bottom_margin = Inches(0.65)
    section.left_margin = Inches(0.7)
    section.right_margin = Inches(0.7)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Aptos"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Aptos")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Aptos")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(0, 0, 0)

    for name, size in (("Title", 25), ("Heading 1", 16), ("Heading 2", 12.5), ("Heading 3", 11)):
        style = styles[name]
        style.font.name = "Aptos Display"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Aptos Display")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Aptos Display")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0, 0, 0)

    footer = section.footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fp.paragraph_format.space_before = Pt(4)
    fr = fp.add_run("Young Eagles 2027 Registration Flow Audit | 16 September 2026")
    fr.font.name = "Aptos"
    fr.font.size = Pt(8)
    fr.font.color.rgb = RGBColor(100, 100, 100)


def build():
    doc = Document()
    configure_document(doc)

    title = doc.add_paragraph(style="Title")
    title.paragraph_format.space_after = Pt(7)
    title.add_run("Young Eagles 2027 Registration Flow Audit")

    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(16)
    subtitle.add_run("Product, operations and implementation handoff").italic = True

    add_body(doc, "This document explains the proposed 2027 registration preview, compares it with the current Young Eagles registration experience, and defines what should be preserved, redesigned, corrected, and deferred. The main conclusion is that the 2027 work is a staged parent-experience redesign wrapped around the existing admissions, payment, placement, contract, and onboarding business process. It is not a change to the underlying commercial model without Founder approval.")

    add_label_value(doc, "Prepared for", "Founder and CEO")
    add_label_value(doc, "Review date", "16 September 2026")
    add_label_value(doc, "Scope", "Young Eagles public registration, EduSitePro registration services, payment and approval handoff, and the 2027 visual preview")
    add_label_value(doc, "Decision owner", "Founder and CEO")

    add_heading(doc, "Executive conclusion", 1)
    add_body(doc, "The current page is doing five jobs at once: marketing and promotion, fee presentation, a long data-collection form, terms and consent capture, and post-submission payment instructions. The result is a visually distinctive but operationally fragile experience. The proposed preview separates those jobs into a guided journey while keeping the business facts that still matter: guardian identity, child identity, age and placement information, care and emergency information, consents, payment, staff review, and onboarding.")
    add_body(doc, "The intended change is therefore two-layered. The first layer is presentation and flow: clearer hierarchy, smaller steps, mobile-friendly completion, and an explicit review state. The second layer is contract correction: year, fee, campaign, payment reference, academic-year, approval, tenancy, and security rules must become authoritative and consistent. The second layer is mandatory before treating the visual design as a production-ready registration flow.")

    add_heading(doc, "Audit scope and evidence", 1)
    add_body(doc, "The audit inspected the current EduSitePro route and registration component, the current submission and approval services, the relevant payment and campaign schema, the existing Young Eagles terms page, and the supplied screenshots of the live public experience. The repository is a Next.js and Supabase application. The Young Eagles operations repository was not treated as the public website source because its own README describes it as an internal operations dashboard and places the public website out of scope.")
    add_table(doc, ["Evidence source", "What it establishes"], [
        ("Supplied screenshot of edusitepro.edudashpro.org.za/registration/young-eagles", "The current parent-facing page shows a 2026(FEB) promotion, R400 to R200 fee display, a 3-spots-remaining badge, monthly fees of R850, R720 and R680, and a long scroll-based form."),
        ("edusitepro/src/app/registration/young-eagles/page.tsx:6-38", "The Young Eagles-specific route hardcodes YE-2026, an open registration state, and 2026 registration copy."),
        ("edusitepro/src/components/registration/PublicRegistrationForm.tsx:110-2136", "The current form is a 2,136-line component combining campaign display, fee display, form fields, consents, payment instructions, confirmation and app promotion."),
        ("edusitepro/src/lib/submit-public-registration.ts:3-196", "The current working-tree submission service calculates a base fee and payment reference, checks duplicates, resolves a campaign, and inserts a pending registration."),
        ("edusitepro/src/app/api/registrations/approve/route.ts:24-222", "Approval requires an authenticated session and payment verification, then creates parent and student records; the student academic year is hardcoded to 2026."),
        ("edusitepro/src/app/api/registrations/verify-payment/route.ts:5-49 and registrations/route.ts:22-64", "Payment verification checks for a session but no staff role or organisation scope is visible in the route; the list endpoint uses a service-role client with no visible authentication gate."),
        ("edusitepro/supabase/migrations/20251116_add_marketing_and_payments.sql:210-366", "The schema supports academic year, campaigns, fee structures, discounts and payment tracking, but the migration seeds 2026-specific values."),
        ("edusitepro/public/terms-young-eagles.html:117-166", "The existing enrolment agreement covers fee liability, payment cycles, annual discount, bank details, payment reference, and late-payment rules; it was last updated in December 2025."),
        ("docs/visualizations/registration-2027-preview.html:599-741", "The preview shows a four-stage parent flow and a post-submission status state. It is an exploratory visual and has not changed production code."),
    ], widths=[3.0, 3.9], font_size=8.7)

    add_heading(doc, "What the preview means", 1)
    add_body(doc, "The HTML preview is a design reference for the parent-facing journey. It does not currently implement the real form, payment, campaign, document, contract, or approval rules. Its purpose is to make the sequence visible before those rules are changed in code.")
    add_table(doc, ["Preview element", "Meaning in the proposed flow", "Production implication"], [
        ("2027 admissions header", "The family can tell immediately which intake they are applying for.", "The academic year must be resolved from an authoritative campaign or intake configuration, not page text."),
        ("Family details", "Start with the minimum guardian and contact information needed to create an application.", "Existing guardian fields remain; optional family fields can be deferred or made conditional."),
        ("Child details", "Collect identity, date of birth, health, care and placement information after the family context is established.", "Existing student, health, emergency and class-assignment fields are preserved, but moved into a later step."),
        ("Documents and consent", "Make document expectations and permissions explicit instead of mixing them into the first screen.", "The business rule must decide which documents are uploaded during application, after conditional placement, or after approval."),
        ("Review and submit", "Give the family one place to confirm the application, fee, discount, terms and payment instruction.", "The server must calculate the final amount and persist the same payment reference shown to the parent."),
        ("After submission", "Show an authoritative reference and the remaining operational stages.", "The reference, payment status, placement status, contract status and onboarding status need a durable state model."),
    ], widths=[1.6, 2.7, 2.6], font_size=8.7)

    add_heading(doc, "Current experience compared with the 2027 proposal", 1)
    add_table(doc, ["Current experience", "Proposed 2027 treatment", "Keep or change"], [
        ("Purple and orange promotion banner with 2026(FEB), R400 to R200, and a scarcity badge.", "A campaign section driven by approved campaign data, shown only when active and truthful.", "Keep the commercial capability; change the source and presentation."),
        ("Young Eagles profile, logo, registration-open status and welcome copy.", "A simpler identity header plus a concise admissions summary.", "Keep brand identity; update year and content source."),
        ("Monthly fee cards for the three age bands.", "A fee summary that distinguishes the one-time application or registration fee from monthly tuition.", "Keep the fee structure; move it into the review and summary surfaces."),
        ("Single long page with guardian, student, medical, emergency, parental, registration and consent sections.", "Four guided stages with progress and a final review.", "Change presentation and field order; preserve required business data."),
        ("Documents are described as unavailable during registration and required through the EduDash Pro app after approval.", "The flow clearly declares when each document is needed.", "Resolve the operational policy before implementation; do not let the UI contradict it."),
        ("Confirmation shows payment details and promotes app access.", "Confirmation shows the application reference, payment state, placement state and onboarding next step.", "Keep payment and onboarding; make the sequence explicit and state-backed."),
    ], widths=[2.35, 2.65, 1.9], font_size=8.7)

    add_heading(doc, "Flow map", 1)
    add_table(doc, ["From", "Trigger", "To", "Role or state", "Evidence", "Status"], [
        ("Young Eagles website", "Start Registration", "/registration/young-eagles", "Public family", "Supplied screenshot; page route", "verified"),
        ("Registration route", "Render page", "PublicRegistrationForm", "Public family", "young-eagles/page.tsx:19-38", "verified"),
        ("Registration form", "Submit", "/api/registrations/submit", "Valid form and terms accepted", "PublicRegistrationForm.tsx:480-630; submit route:6-18", "untested in production"),
        ("Submission service", "Insert pending application", "registration_requests", "Server-side service role", "submit-public-registration.ts:120-183", "verified in code; contract risk"),
        ("Submission result", "Send confirmation", "Confirmation email and payment instructions", "Parent email available", "send-confirmation route:10-99; current form:641-780", "partially verified"),
        ("Parent", "Upload or communicate payment proof", "Payment review", "Pending application", "Existing UI and payment routes; production behavior not connected", "blocked"),
        ("Finance or authorised staff", "Verify payment", "registration_requests.payment_verified", "Authenticated staff session required", "verify-payment/route.ts:5-44", "high-risk / role scope unverified"),
        ("Admissions staff", "Approve or reject", "Parent and student onboarding", "Payment verified", "approve/route.ts:64-77 and 79-222", "high-risk / tenant scope unverified"),
        ("Approval", "Create student and app access", "EduDash Pro onboarding", "Approved registration", "approve/route.ts:79-229", "2027 blocked by hardcoded year"),
    ], widths=[1.05, 1.15, 1.45, 1.35, 2.15, 0.85], font_size=7.9)

    add_heading(doc, "Findings ranked by severity", 1)
    add_table(doc, ["Severity", "Area", "Evidence", "Impact", "Fix boundary"], [
        ("Critical", "Registration data access", "registrations/route.ts:22-64 uses getServiceRoleClient for GET and exposes registration rows; no authentication or organisation scope is visible in this route.", "A list endpoint could expose guardian and child data to an unauthorised caller.", "Add explicit server-side authentication, role and organisation scope; review RLS and service-role use before changing UI."),
        ("Critical", "Payment and approval authorisation", "verify-payment/route.ts:5-44 and approve/route.ts:24-55 check for a session but do not visibly check staff role or tenant membership.", "A signed-in user could potentially affect payment or enrolment state outside their authority.", "Tier 1 security and tenant architecture review, then bounded route changes and security verification."),
        ("High", "Submission contract", "submit-public-registration.ts:153-177 creates paymentReference but the inserted payload does not include it, and academic_year is not included.", "Payment follow-up and 2027 classification can fail or become ambiguous.", "Define the registration submission contract and persist the authoritative reference and academic year."),
        ("High", "Hardcoded 2026 public route", "young-eagles/page.tsx:20-34 uses YE-2026 and 2026 copy; PublicRegistrationForm.tsx:67, 143, 651, 801 and 963-966 repeats 2026 values.", "Families can submit against an obsolete intake and campaign.", "Resolve year, school code and campaign from server-side intake configuration."),
        ("High", "Promotion and capacity claims", "PublicRegistrationForm.tsx:889-900 and 1923-1936 show 50% off, first 50 families and remaining spots.", "Discount quota can be confused with classroom capacity; inaccurate scarcity claims damage trust.", "Display only approved campaign facts; separate commercial redemption count from placement capacity."),
        ("High", "Single-file flow hotspot", "PublicRegistrationForm.tsx is 2,136 lines and combines marketing, data entry, payment, consent, confirmation and app promotion.", "Safe 2027 changes have a large regression surface.", "Extract presentation sections and flow state before changing the high-risk submission contract."),
        ("Medium", "Age and intake logic", "PublicRegistrationForm.tsx:429-449 calculates class assignment from the current date; route defaults and seed data are 2026-specific.", "The same child can be assigned differently depending on when the application is opened.", "Define age-cutoff and 2027 intake rules, then centralise calculation and tests."),
        ("Medium", "Document timing conflict", "PublicRegistrationForm.tsx:1227-1245 says documents are not uploaded during registration, while the preview lists them as part of the staged journey.", "Families and staff may follow different expectations.", "Decide the operational document gate and reflect it consistently across UI, email and SOP."),
        ("Medium", "Contract version drift", "public/terms-young-eagles.html:117-166 is dated December 2025 and contains fee, reference and liability rules that are not visibly versioned in the form.", "A family may accept terms that do not match the 2027 fee or payment process.", "Create a versioned 2027 agreement and record accepted version with the registration."),
    ], widths=[0.72, 1.25, 2.45, 1.8, 1.25], font_size=7.7)

    add_heading(doc, "What stays and what changes", 1)
    add_heading(doc, "Business logic to preserve", 2)
    for item in [
        "The Young Eagles tenant and family-to-child relationship.",
        "Guardian contact, child identity, date of birth, health, emergency, care and placement information where the school requires it.",
        "Class assignment based on the child’s age and the school’s placement rules, subject to staff confirmation.",
        "Campaign validation, discount calculation, redemption limits and payment tracking, provided those values come from approved configuration.",
        "Application acknowledgement, privacy notice, enrolment terms, photo or video consent, marketing consent and accuracy confirmation as separate decisions.",
        "Payment proof review, admissions review, conditional offer or waitlist decision, contract completion and EduDash Pro onboarding.",
    ]:
        add_bullet(doc, item)
    add_heading(doc, "Presentation and flow to change", 2)
    for item in [
        "Replace the single long scroll with the four stages shown in the preview.",
        "Move campaign, fee and intake information into a concise summary and final review instead of repeating it in multiple promotional blocks.",
        "Use the current Young Eagles visual identity as the starting point, but reduce competing gradients, badges and urgency elements so the primary action is clear.",
        "Make the year, standard fee, discount, payment reference, document timing and next step visible before final submission.",
        "Give the family an authoritative reference and an understandable status sequence after submission.",
        "Use responsive mobile layout and preserve keyboard, focus, validation and error recovery behavior.",
    ]:
        add_bullet(doc, item)

    add_heading(doc, "Recommended 2027 operating process", 1)
    add_table(doc, ["Stage", "Family experience", "Staff responsibility", "Required system outcome"], [
        ("Enquiry", "Reads programme, age range, approved fees and availability wording.", "Admissions maintains approved public content.", "No unsupported capacity or promotional claim is shown."),
        ("Application", "Completes guardian, child, start period, basic needs and application acknowledgement.", "Admissions receives a complete, deduplicated application.", "A registration record, academic year and authoritative reference are created."),
        ("Payment", "Sees the final approved amount and one payment reference; submits proof through the defined channel.", "Finance verifies or queries the payment.", "Payment state, amount, reference and proof are linked to the application."),
        ("Placement", "Receives an offer, waitlist or decline with a clear next step.", "Admissions checks age group, capacity, sibling priority and support needs.", "Placement decision and reason are recorded."),
        ("Enrolment pack", "Signs the 2027 agreement and completes required documents and consents.", "Admissions checks version, completeness and exceptions.", "Contract version, consent decisions and document status are recorded."),
        ("Onboarding", "Receives welcome information and EduDash Pro access after the defined gates pass.", "Admin provisions parent and child access.", "Parent, student and guardian links are created for the correct organisation and academic year."),
    ], widths=[1.0, 2.15, 2.0, 2.0], font_size=8.3)
    add_body(doc, "Operational recommendation: the legally binding enrolment agreement should be presented after an offer or conditional placement, rather than being hidden inside the initial enquiry form. The first submission should carry an application acknowledgement, privacy notice and permission to contact the family. This is an operating recommendation for Founder and legal review, not legal advice.")

    add_heading(doc, "2027 commercial and contract decisions required", 1)
    for item in [
        "Confirm the 2027 application or registration fee, whether it is refundable, and whether payment is required before placement review or after a conditional offer.",
        "Confirm monthly tuition by age group, annual-payment discount, aftercare, late charges, sibling discounts, withdrawal and cancellation rules.",
        "Confirm the legal contracting entity and account name. Current surfaces use more than one Young Eagles naming pattern, so the displayed entity and bank account must be reconciled.",
        "Confirm one payment-reference convention. The existing terms page says the child’s name and surname, while current code generates a REG-year-timestamp reference. One authoritative reference must be used across the page, email, proof upload and reconciliation.",
        "Confirm the mandatory-document sequence: application, conditional placement, first attendance and post-approval onboarding.",
        "Separate photo or video permission from marketing communication consent and from the core enrolment agreement.",
        "Have the 2027 agreement reviewed for fee liability, surety, credit reporting, late payment, medical treatment, privacy and media permissions before publication.",
    ]:
        add_bullet(doc, item)

    add_heading(doc, "Implementation handoff", 1)
    add_heading(doc, "Task 1 Resolve architecture and authorisation boundaries", 2)
    add_label_value(doc, "Goal", "Ensure every registration, payment and approval action is authenticated, role-authorised and scoped to the authoritative organisation.")
    add_label_value(doc, "Evidence", "registrations/route.ts:22-64; verify-payment/route.ts:5-44; approve/route.ts:24-55; root repository tenant-boundary instructions.")
    add_label_value(doc, "Files likely touched", "The three routes above, auth helpers, relevant Supabase policies or RPCs, and tests. Exact schema changes require an accepted Tier 1 architecture specification before implementation.")
    add_label_value(doc, "Acceptance criteria", "Unauthorised users cannot list registrations, verify payments or approve applications; authorised staff can act only within their organisation; service-role operations are narrow, justified and auditable.")
    add_label_value(doc, "Verification", "Targeted route tests, tenant-boundary tests, RLS or RPC checks where applicable, and security review of the final diff.")
    add_label_value(doc, "Non-goals", "No visual redesign, pricing change or new public copy in this task.")

    add_heading(doc, "Task 2 Define and enforce the 2027 registration contract", 2)
    add_label_value(doc, "Goal", "Persist one authoritative academic year, campaign decision, fee amount, discount amount, payment reference and submission status from the first request through onboarding.")
    add_label_value(doc, "Evidence", "submit-public-registration.ts:147-195; registrations/route.ts:84-107; approve/route.ts:135-151; sync-registration-to-edudash/index.ts:92-106.")
    add_label_value(doc, "Files likely touched", "Submission service and route, confirmation email route/template, payment-upload or reconciliation paths, approval route, sync function, and tests. Schema work must follow the accepted architecture specification.")
    add_label_value(doc, "Acceptance criteria", "The reference shown to the family is the reference stored on the registration and used by email and payment follow-up; academic year is 2027 for 2027 intake; final fee and discount are server-calculated; duplicate handling is deterministic; sync preserves the same academic year and payment state.")
    add_label_value(doc, "Verification", "Unit tests for campaign windows and redemption limits; submission integration tests; confirmation email assertions; sync mapping test; duplicate submission test.")
    add_label_value(doc, "Non-goals", "No new payment provider and no automatic approval without Founder approval.")

    add_heading(doc, "Task 3 Extract the form into staged UI modules", 2)
    add_label_value(doc, "Goal", "Deliver the four-stage experience represented in the preview while preserving all required operational fields and accessible recovery states.")
    add_label_value(doc, "Evidence", "PublicRegistrationForm.tsx:110-2136; preview HTML:624-689; current screenshot.")
    add_label_value(doc, "Files likely touched", "PublicRegistrationForm.tsx, new staged registration components, validation helpers, preview or route wrapper, and UI tests.")
    add_label_value(doc, "Acceptance criteria", "A family can complete each stage on mobile and desktop; progress is clear; invalid fields retain values and show recovery; the final review exposes year, fee, discount, reference and terms; no required current field is silently dropped; document timing matches the approved SOP.")
    add_label_value(doc, "Verification", "Typecheck, focused component tests, mobile and desktop manual pass, keyboard and focus pass, submit failure and retry pass, and production-like build.")
    add_label_value(doc, "Non-goals", "Do not invent new fees, discounts, capacity, contract clauses or document requirements in the UI.")

    add_heading(doc, "Task 4 Reconcile content and campaign presentation", 2)
    add_label_value(doc, "Goal", "Make the public page truthful and consistent for 2027 without losing the current Young Eagles identity or commercial capability.")
    add_label_value(doc, "Evidence", "PublicRegistrationForm.tsx:143, 801, 889-900, 1923-1936; OrganizationLandingPage.tsx:302-338; Young Eagles website screenshot showing open 2026 intake.")
    add_label_value(doc, "Files likely touched", "Young Eagles registration route, public registration form, organisation landing page, campaign display components, admin settings copy, terms and email templates.")
    add_label_value(doc, "Acceptance criteria", "No 2026 text remains on the 2027 path; campaign facts come from approved active data; discount redemption count is not described as classroom capacity; fee and monthly tuition are clearly separated; contract link and entity name match the approved pack.")
    add_label_value(doc, "Verification", "Search for stale-year strings, content review against the Founder-approved commercial sheet, screenshot review at desktop and mobile widths, and build/lint checks for touched files.")
    add_label_value(doc, "Non-goals", "No broad redesign of the public Young Eagles marketing site in the registration implementation task.")

    add_heading(doc, "Decision register", 1)
    add_table(doc, ["Decision", "Owner", "Status", "Evidence or rationale", "Next review"], [
        ("Use the staged four-step parent flow as the 2027 design direction.", "Founder", "Proposed", "Preview and flow audit; preserves existing business data while reducing completion friction.", "Founder review before UI implementation"),
        ("Keep existing commercial capabilities but make fees and campaigns authoritative and year-specific.", "Founder and Finance", "Required", "Current page has 2026 hardcoding and live campaign logic; 2027 values not connected.", "Before contract and pricing work"),
        ("Use a distinct application acknowledgement before a later enrolment agreement.", "Founder and legal adviser", "Recommended", "Separates enquiry from binding enrolment and makes document timing clearer.", "Before public launch"),
        ("Complete security and tenant-boundary architecture before changing payment or approval flows.", "Technology and Trust leads", "Required", "Sensitive child, guardian, payment and onboarding operations are involved.", "Before implementation"),
        ("Do not publish fixed scarcity claims without reconciled capacity data.", "Founder and Admissions", "Recommended", "Discount redemptions are not the same as placement capacity.", "Before campaign publication"),
    ], widths=[2.05, 1.05, 0.9, 2.45, 1.1], font_size=8.4)

    add_heading(doc, "Verification plan", 1)
    add_table(doc, ["Gate", "Check", "Pass condition"], [
        ("Static contract audit", "Search touched registration and marketing paths for 2026, hardcoded promo codes, hardcoded fees and stale school codes.", "No stale 2026 values on the 2027 path except intentional historical migration or test fixtures."),
        ("Type and unit checks", "Run npm run typecheck and focused tests for pricing, campaigns, submission, duplicate handling and approval mapping.", "All focused checks pass; failures are investigated rather than waived."),
        ("Security review", "Review list, payment verification, approval, service-role and tenant-scope behavior.", "Unauthorised and cross-tenant access tests fail closed; security reviewer signs off."),
        ("Parent journey", "Complete application on a narrow mobile viewport and a desktop viewport, including invalid input, retry and confirmation.", "The family can recover from errors and sees the same fee, year and reference throughout."),
        ("Staff journey", "Review payment, placement, contract and approval states for a Young Eagles staff user.", "Each state transition is role-gated, organisation-scoped and auditable."),
        ("Release gate", "Build the EduSitePro application and inspect the deployed preview before publication.", "No build errors, no stale public content, no unapproved commercial claims, and rollback path documented."),
    ], widths=[1.25, 3.5, 2.8], font_size=8.5)

    add_heading(doc, "Non-goals and constraints", 1)
    for item in [
        "This audit does not change production code, database schema, contracts, fees, campaigns or public copy.",
        "The HTML preview is not a production-ready form and must not be connected directly to live submission behavior.",
        "The current working tree contains uncommitted EduSitePro changes. Those changes must be preserved and reconciled deliberately before implementation.",
        "The public Young Eagles website source has not been established as the internal operations repository; the internal operations repository remains out of scope for public website edits.",
        "Legal, financial and capacity decisions remain with the Founder and the appropriate advisers; this document identifies decisions and technical consequences but does not approve them.",
    ]:
        add_bullet(doc, item)

    add_heading(doc, "Source coverage and confidence", 1)
    add_body(doc, "Confidence is high for the inspected source code and supplied screenshots, medium for deployed behavior, and low for unconnected commercial and legal decisions. The production database state, current RLS policies, actual 2027 tariffs, approved campaign rules, legal approval, reconciled placement capacity and the exact deployment state of the working-tree submission changes were not connected during this review. Those gaps are explicit prerequisites, not assumptions.")
    add_table(doc, ["Source or input", "Coverage", "Confidence"], [
        ("EduSitePro source and route code", "Read-only inspection of registration route, form, submission, confirmation, approval, payment verification, settings, migrations and sync mapping.", "High"),
        ("Supplied screenshots and public surfaces", "Current registration page and Young Eagles public homepage appearance and wording.", "Medium to high"),
        ("Production database and RLS", "Not connected; route and policy behavior require a controlled environment check.", "Unavailable"),
        ("2027 commercial decisions", "Fees, discount, capacity, payment deadlines and refund rules not supplied as approved decisions.", "Unavailable"),
        ("Legal review", "Existing terms inspected; 2027 agreement approval not connected.", "Unavailable"),
    ], widths=[2.0, 4.2, 1.2], font_size=8.7)

    add_body(doc, "Review gate: after implementation and focused verification, run regression review. Use security review if the diff touches authentication, tenant isolation, payments, secrets, privileged APIs or student data. Report findings or state why review was unavailable.")

    doc.core_properties.title = "Young Eagles 2027 Registration Flow Audit"
    doc.core_properties.subject = "Product, operations and implementation handoff"
    doc.core_properties.author = "EduDash Pro"
    doc.core_properties.keywords = "Young Eagles, 2027 registration, flow audit, EduSitePro"
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build()
