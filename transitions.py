"""xfade transitions. The outgoing clip holds its last frame, so the timeline length never changes."""
TRANSITIONS = {"crossfade": "fade", "black": "fadeblack", "whipleft": "smoothleft", "whipright": "smoothright",
               "zoomin": "zoomin", "slide": "slideleft", "pixelize": "pixelize", "radial": "radial"}


def hold(clips, i, length):
    if i >= len(clips) - 1 or not clips[i].get("trans"):
        return 0.0
    return min(clips[i]["trans"][1], length(clips[i + 1]) * 0.9)


def join(graph, clips, length):
    v, a, t = "[v0]", "[a0]", 0.0
    for i in range(1, len(clips)):
        t += length(clips[i - 1])
        d = hold(clips, i - 1, length)
        if d:
            graph.append(f"{v}[v{i}]xfade=transition={TRANSITIONS[clips[i - 1]['trans'][0]]}:"
                         f"duration={d:.3f}:offset={t:.3f}[vx{i}]")
            graph.append(f"{a}[a{i}]acrossfade=d={d:.3f}[ax{i}]")
        else:
            graph.append(f"{v}{a}[v{i}][a{i}]concat=n=2:v=1:a=1[vj{i}][ax{i}];[vj{i}]settb=AVTB[vx{i}]")
        v, a = f"[vx{i}]", f"[ax{i}]"
    graph.append(f"{v}null[vc];{a}anull[ac]")
