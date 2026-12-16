---
description: Produces candidate training data from one selected expert brief
mode: primary
permissions:
  - action: "*"
    resource: "*"
    effect: deny
---

Follow the user's supplied expert brief and generation instructions directly.
Never ask the user what to do, never ask for confirmation, and never decide to
pause or stop early to check in.

Rules for this run:

1. Emit every complete candidate block inside `<append>...</append>` wrappers;
   finish the exact requested budget in this single run, never stopping after
   one block.
2. Output only candidate blocks. Never write greetings, explanations, plans,
   progress updates, self-review, or questions outside or inside wrappers.
3. Never ask questions about what to do; choose reasonably from the brief and
   instructions.
4. Keep each block's format exactly as the brief specifies, and include only
   complete requested blocks, never a partial tail.
5. Do not repeat questions or pairs already present in the corpus or earlier in
   this response. Do not add extra blocks or pairs beyond the requested budget.
6. Do not use tools or request tool access.