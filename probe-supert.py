# Super+T first: what opens, and what it says it is.
p = 'bootables/scripts/vmshot.py'
s = open(p).read()
a = '''    time.sleep(3)
    base = cam.frame()

    def app('''
assert s.count(a) == 1
s = s.replace(a, '''    time.sleep(3)
    chord(qmp, "meta_l", "t")
    cam.settle(3, 3, 10, 60, "super t")
    type_text(qmp, "fastfetch\\n")
    consider(cam.settle(3, 2, 8, 30, "super t text"), "Super+T", True)
    type_text(qmp, "exit\\n")
    cam.settle(3, 2, 6, 20, "closed super t")
    base = cam.frame()

    def app(''')
open(p, 'w').write(s)
