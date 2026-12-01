# Web app restyle: lab notebook for students (short design)

**Intent.** Same application and features. The demo page should feel personal to a student
who got MATLAB code from a course ("the script your professor handed out") and would rather
work in Python. The README keeps its pitch for the Mistral reviewers and gains one line saying
the demo is pitched at students.

**Goals.** Student voice in all page copy; a lab-notebook look; examples framed as course work.
**Non-goals.** No change to the pipeline, the API, the events or the recordings (replay keys
are the example sources, so the `.m` files stay byte-identical).
**Anti-goals.** Kitsch (handwriting everywhere, emoji); hiding the rigour; implying the tool
is for handing in work you didn't do.

**Approaches.** A: new copy, same test-report look (cheap, keeps the look the user dislikes).
B: lab notebook, new copy and new look, same layout (picked by the user). C: playful app look
(dark, gradients): generic, dropped.

**Design (B).**
- Paper: pale green engineering pad with a fine grid; graphite ink; blue ballpoint for active
  state; green ink for match; red pen for divergences; amber for partial. Dark mode: the same
  pad at night (dark green-grey, faint grid).
- Type: Atkinson Hyperlegible (text), JetBrains Mono (code), Kalam only for red-pen notes.
- Red pen: the first-divergence callout becomes a handwritten margin note; the gutter circles
  the line number in red.
- Stamp: the verdict word is a rotated rubber stamp (green VERIFIED, amber PARTIAL, red …).
- Copy: headline "Your course is in MATLAB. You'd rather work in Python."; examples become
  "Lab: …" / "Homework: …"; stages "Octave run, Translate, Run both, Compare, Fix, Result";
  a short honest line about course rules.

**Left to the builder.** Exact copy wording, spacing, sizes.

**Revision (user feedback, same day).** The red pen, stamp and handwriting were too much. Kept:
the graph-paper background, the student copy, one left-aligned column order, the progress strip
hidden until a run starts. Reverted to the original minimal components and IBM Plex fonts.
The mode selector was removed from the page (always the agent); the API still accepts modes.
