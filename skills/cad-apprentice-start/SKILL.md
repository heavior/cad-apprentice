---
name: cad-apprentice-start
description: Get started with cad-apprentice, for designing 3D-printable parts with an agent in OpenSCAD or Autodesk Fusion (Fusion 360). It runs the setup check, shows how a design goes and asks what to build, with a guided example. Use right after installing, or when the person says get started, asks how to use the kit or wants an example. To only set up or check the kit, use the cad-apprentice-setup skill; to design a part, the cad-apprentice skill.
---

# Get started with cad-apprentice

No need to list the kit's skills.

1. **Check.** If you can run commands, say "First I'll check that your computer has what the kit
   needs." Then follow the cad-apprentice-setup skill, and come back here at its end.
   - **No shell:** say in one line that the kit needs an agent that can run commands. Show step 2
     and ask nothing.
   - **Fusion needs a restart:** end the turn with only that ask. Next turn, check again, go on.
   - **Stop only if no program they picked can run:** its check fails, or they said no to a
     required fix (Fusion runs on a Mac only). Say what's missing and that they can say get
     started again once it's there.
   - **An optional fix:** don't ask now. Name it in one line, say they can ask for it any time,
     and go on. Ask once about the rest.
2. **How a design goes.** Show this on every run:

   > I'm here to design 3D parts for you.
   >
   > 1. **Describe the part,** in words or with a photo of a paper sketch.
   > 2. **I ask a few questions** to get the idea right.
   > 3. **I design it and show it in the viewer.** There you can spin it, tune its sizes live and
   >    leave me notes on it.
   > 4. **When you're happy, I test the design** thoroughly and make a project for your 3D printer.
   > 5. **I keep that project up to date** as we change the design.

3. **What to build.** If the request names a part, go to step 4. Else ask this and end the turn:

   > What do you want to build? For example, a hook for your headphones, a box for SD cards or a
   > stand for your phone.
   >
   > Or try this example, and I'll take you through each step: *"Design a small clip that pushes
   > onto the edge of my desk and holds a charger cable, so it stops sliding to the floor. A
   > friction fit on the desk, and a hook the cable snaps into. I'll give you the desk's and the
   > cable's thickness."* Say *yes* to start it.

4. **Design** with the cad-apprentice skill (or cad-apprentice-openscad). A yes, or the example
   in their own message, starts the guided example.

## The guided example

Ask for the desk's and the cable's thickness in one question. With `both`, also ask which program,
unless only one can run. Then design from: "Design me a
C-shaped clip that pushes onto the edge of a <desk> mm desk with a friction fit and holds one
<cable> mm cable in an open hook whose mouth is a little narrower than the cable, so the cable
snaps in. Printed flat on its side with no supports. Show me your understanding first."

As each step starts, say its line:
- **Your understanding:** "This is the picture of how I understand it. Correct anything I got wrong."
- **The first build (cad-apprentice-viewer skill):** "This is the viewer. Turn the part, tune its
  sizes, measure it or draw on it to tell me what to change."
- **The first change:** "Each change is saved as a version."

The walkthrough ends at the first change.
