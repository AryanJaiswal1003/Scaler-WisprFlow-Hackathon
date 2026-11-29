# Design research

Direction used in the running application: a civic editorial citizen surface, a voice workspace that stays on the same complaint draft, and a denser officer desk. One token set: navy `#142B3A`, teal `#087F78`, paper `#F7F8F4`, ink `#18252D`. Headlines use Source Serif 4. Body text uses Noto Sans, with Noto Sans Devanagari and Noto Sans Kannada for the Hindi and Kannada interface.

## References used for decisions

- FixMyStreet / mySociety: a civic report should lead with the problem and the next action, and should not look like an official municipal brand.
- GOV.UK-style public-service writing: short labels, one primary action, status in words as well as colour.
- Voice-interface references from public Pinterest search results for recording and assistant layouts: a large control, an explicit listening or simulation state, and a text path beside it. Those pages were not copied, and no Pinterest artwork is in the repository.

## Decisions that came from looking at the running page

- Navigation labels stay on one line and scroll horizontally instead of wrapping “New report”.
- Demo entry actions sit in a row with the primary report action so the capability list is not pushed entirely below them.
- Resolution is a list of separate dimensions. A closed-sounding official sentence stays in its own quotation, next to the assessment.
- Department order is a list on every width. The React Flow canvas is only an additional view from the `md` breakpoint up, and its nodes do not edit the work.
