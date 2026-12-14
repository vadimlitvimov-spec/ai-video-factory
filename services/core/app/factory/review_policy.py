"""One set of source-preservation and composition rules for all visual roles."""

VISUAL_POLICY = '''Shared visual acceptance rules (apply during planning, cropping, repair and final review):
S (50/50) is the main presentation; V (clean B-roll) and A (avatar only) are brief meaningful accents, followed by a return to S. Shares are unequal: no equal quota, fixed percentage, timer or repeating cycle. Preserve complete actions and visible results. A sustained S explanation with changing useful footage is valid; do not demand mode changes merely because S lasts longer.
Keep the complete useful UI/card readable in S whenever the supported geometry and permitted uniform fitting allow it. A whole interface or tall card does not by itself justify a long V block. Use V briefly to emphasize a result or necessary detail; use A briefly for emphasis/transition without hiding a useful action. If S truly cannot preserve readability and the whole useful picture within the existing geometry, identify that concrete constraint and keep V only for the necessary action/result, returning to S when feasible. Never crop useful content or make it unreadable to force S.
The owner approved framed_white with frame no.10 (double contour) and background no.8 (sunlight blinds). Prefer this design for useful screen-based S/V inserts whenever the whole picture fits the existing size/readability limits. The compatible mode name remains framed_white. The renderer supplies a near-black outer line, thin gray inner line, white spacer/mat, soft shadow and a warm ivory external background with static soft sunlight-blinds bands, also behind the head. No image generation or paid design call is needed.
Only the OUTER frame has rounded corners. Preserve all four source corners inside the rectangular picture; slight uniform fitting remains subject to the existing numerical limits, never stretching or cutting useful content. The approved frame, shadow, ivory field and static light bands are intentional design, not seams, ghost activity or an empty-background defect. Reject donor-host/subtitle leaks, damaged content, unreadability, missing/damaged frame or incorrect source timing. Keep normal caption contrast and actual-pixel checks. native_canvas/source_texture remain valid for useful native surroundings or motion without UI loss. Ordinary unframed scenes keep their existing seam rules.
Foreign promotional CTA means the donor author's appeal to the viewer (subscribe, follow, buy through their link), not functional UI inside the demonstrated product. Preserve interface buttons, navigation, pricing/product cards, logos and document text, including "Generate now" and "See it in action" when they are part of the demonstrated page. Do not mask a product control as speech or advertising merely because its wording is imperative. Remove actual donor speech subtitles and separate author promotional overlays without damaging the product.
For V, preserve the complete useful source picture, its readable scale and source context. A high card that cannot fit above y=870 in S within the supported fitting limits may need a brief V accent; a native moving canvas is a preservation option, not a reason for a long V passage. Empty background alone is not a defect in these cases. Inspect readability, source preservation and actual seams, not an invented requirement to fill every pixel.
For a short non-native V picture with empty source margins, distribute free space above/below within the caption-safe region ending at y=1380. The feasible centered y is min((1920-height)//2, 1380-height). Prefer balancing or a feasible S layout when it preserves clean margins. If useful content already touches the source's top edge, an explicitly edge-anchored V at y=0 preserves that source boundary; do not demand centering that introduces a new seam through useful content. This exception does not waive the bottom/background join or permit removing content. Do not demand S if the complete source picture cannot remain readable within the supported uniform-fitting limits. Geometry is evidence, not proof of clean pixels; reject actual damaged cards, unreadable content, host remnants and visible picture/background seams in every layout.
Judge at the intended viewing scale. A removed overlay's faint, non-legible residual shadow is not retained advertising or speech and is not a blocking defect by itself. Do not repeatedly revise an otherwise readable, clean composition to eliminate imperceptible traces. Reject recognizable foreign overlay words, visible distracting remnants, product damage, lost actions and measurable bad joins. Distinguish source-native clipping/occlusion from newly lost useful content: do not demand reconstruction of pixels never visible in the donor. Incidental peripheral UI labels are not equal to a demonstrated action or a readable fact asserted by the script; preserve them where feasible without sacrificing the useful picture. Record minor limitations instead of turning them into production stops.
For source_texture, the extended clean sample follows the same-time donor palette. A smooth source-authentic dimming transition is allowed; require a featureless sample throughout, preserved product pixels and clean actual joins. Reject copied text/host, invented motion and flicker absent from the source.
For a stable donor speech region away from product content, one continuous soft caption mask across the shot is allowed. Separate word-change times are unnecessary when the same safe rectangle covers them all. Split masks when their position or overlap with protected content changes; inspect the supplied boundary and active samples. Never infer all-frame coverage from sparse samples.
'''


def composition_facts(src):
    shots = src.get('direction', {}).get('shots', [])
    facts = []
    for clip in src.get('clips', []):
        i = clip['shot_index']
        if i >= len(shots):
            continue
        scene = clip['crop'].get('scene')
        if not scene:
            continue
        rect = scene['picture_xywh']; height = rect[3]
        facts.append({'shot_index':i, 'mode':shots[i]['mode'], 'picture_xywh':rect,
            'background_mode':scene['background_mode'], 'fits_split_at_this_scale':height <= 870,
            'feasible_center_y':min((1920-height)//2, 1380-height),
            'scope':'Geometry only; inspect actual pixels and source context independently.'})
    return facts


def pronunciation_map(script, overrides=None):
    """Use the same preparation metadata before voice and during alignment."""
    from .media_align import pronunciation_aliases
    rows = script.get('pronunciations', [])
    aliases = {r['word']:r['phonetic'] for r in rows}
    if len(aliases) != len(rows):
        raise ValueError('Duplicate script pronunciation')
    aliases.update(overrides or {})
    pronunciation_aliases(aliases)
    return aliases
