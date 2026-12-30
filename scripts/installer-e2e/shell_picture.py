"""Compatibility alias: the pixel checks that lived here are in guest_checks.py.

They moved when run_e2e.py was split (tunaOS#5052). `import shell_picture`
still works and returns the same objects, private helpers included.
"""

import guest_checks

globals().update({k: v for k, v in vars(guest_checks).items() if not k.startswith("__")})
