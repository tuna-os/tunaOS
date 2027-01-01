---
symptom: "A Pantheon installer cell fails stage 6 with `the picture is no desktop: no clock in the top bar`, then stage 7 with `stage 6 found no user session; the picture is a login screen`, although `user-session` is true and the stage-6 picture shows the top-bar clock (marlin:pantheon, installer run 47546954639, both boots)."
area: "installer"
---

# A Pantheon installer cell fails stage 6 with …

**Symptom:** A Pantheon installer cell fails stage 6 with `the picture is no desktop: no clock in the top bar`, then stage 7 with `stage 6 found no user session; the picture is a login screen`, although `user-session` is true and the stage-6 picture shows the top-bar clock (marlin:pantheon, installer run 47546954639, both boots).

**Measured cause:** `top_bar_clock` read the whole top strip as one line. Over marlin's starry wallpaper, OCR returned noise with no time in it.

**Fix:** `top_bar_clock` also reads the centre of the bar, inverted to dark on light, and finds `Sat, Dec 5 17:59`. The wallpaper-and-`+` picture of run 46122173243 still reads no clock.
