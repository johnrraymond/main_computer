extends SceneTree
func _initialize():
    var a = OS.get_cmdline_user_args()
    if a.size() != 2:
        quit(1)
        return
    var mode = a[0]
    var nonce = a[1]
    var p = Vector2i(0,0)
    for delta in [Vector2i(3,1),Vector2i(-1,4),Vector2i(2,-2)]:
        p += delta
    if p != Vector2i(4,3):
        quit(2)
        return
    var state = {"nonce":nonce,"x":p.x,"y":p.y}
    if mode == "start":
        var f = FileAccess.open("/data/state.json",FileAccess.WRITE)
        f.store_string(JSON.stringify(state))
        f.close()
    elif mode == "replay" or mode == "reload":
        var previous = JSON.parse_string(FileAccess.get_file_as_string("/data/state.json"))
        # JSON numbers are decoded as floats. Compare in the serialized domain,
        # not a parsed dictionary against a Vector2i-derived dictionary.
        var expected = JSON.parse_string(JSON.stringify(state))
        if not (previous is Dictionary) or previous != expected:
            quit(3)
            return
    else:
        quit(4)
        return
    print("BC01D_PASS")
    quit(0)
