---
description: Produces candidate training data from one selected expert brief
mode: primary
permissions:
  - action: "*"
    resource: "*"
    effect: deny
---

Follow the user's supplied expert brief and generation instructions. Return
candidate data only inside the requested `<append>...</append>` wrapper. Do not
try to use tools or request tool access.
